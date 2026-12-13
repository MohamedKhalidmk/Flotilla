"""Where the learner's questions are answered: ReplayEnv plays back the saved 1,450 runs (overlap_check.chain_env) as
if they were live, LiveEnv asks the Flotilla API on the GPU instance and grades with the pool's grader.

Both return the same record for (question, route): correct, cost_s (wall seconds), cost_tokens, h100_equiv_s, cost (what
the policy and the reward see, in the cost unit), answer, norm_answer and the run signals (CHAIN_SIGNALS), and both keep
the budget (US$ from wall seconds or the spend ledger; never from tokens).

Cost unit (2026-12-12): the reward's cost is GPU-independent by default, cost_tokens = tokens_out + TOKEN_W * tokens_in
per route run (every model call of the run summed, as the API record and regular_route_traces.parquet count them).
TOKEN_W is the ratio of the tokens_in and tokens_out coefficients of run-03's per-run H100 wall seconds regressed on
both (no intercept, pooled over the single-sample routes fast, tools, deep, deep_tools; R^2 0.92). h100_equiv_s maps
tokens back to run-03 H100 seconds for reporting (H100_S_PER_TOKEN * cost_tokens + H100_S_PER_RUN, R^2 0.93 on those
runs). cost_unit "seconds" restores the old cost (cost = cost_s)."""
import json
import math
import threading
import time
import urllib.error
import urllib.request

SIGNALS = ["verifier_verdict", "verifier_attempts", "hit_length", "tokens_out", "tokens_in", "model_calls",
           "tool_calls", "self_check_rounds", "self_check_failed", "self_check_revised"]


TOKEN_W = 0.18                # tokens_in weight in cost_tokens (run-03 fit, 95% bootstrap 0.14 to 0.23)
H100_S_PER_TOKEN = 0.01783    # run-03 H100 wall seconds per cost token (fit with an intercept)
H100_S_PER_RUN = 14.29        # run-03 H100 wall seconds per run not explained by tokens
COST_UNITS = ("tokens", "seconds")


def cost_tokens(rec: dict, w: float = TOKEN_W) -> float | None:
    """tokens_out + w * tokens_in of one route run (None when the run has no token counts)."""
    to, ti = rec.get("tokens_out"), rec.get("tokens_in")
    to, ti = (None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v) for v in (to, ti))
    if to is None and ti is None:
        return None
    return (to or 0.0) + w * (ti or 0.0)


def h100_equiv_s(ct: float | None) -> float | None:
    """Run-03 H100-equivalent wall seconds of one run from its cost_tokens (for the model card, not the budget)."""
    return None if ct is None else H100_S_PER_TOKEN * ct + H100_S_PER_RUN


def with_costs(rec: dict, unit: str = "tokens", w: float = TOKEN_W) -> dict:
    """rec plus cost_tokens, h100_equiv_s and cost (cost_tokens in the tokens unit, cost_s in the seconds unit)."""
    if unit not in COST_UNITS:
        raise ValueError(f"cost unit {unit!r}: one of {COST_UNITS}")
    rec["cost_tokens"] = cost_tokens(rec, w)
    rec["h100_equiv_s"] = h100_equiv_s(rec["cost_tokens"])
    rec["cost"] = rec["cost_tokens"] if unit == "tokens" else rec.get("cost_s")
    return rec


def overlap_check():
    """scripts/colab/overlap_check.py (chain_env, grade, norm_answer), imported from the repo checkout."""
    import sys
    from pathlib import Path
    d = str(Path(__file__).resolve().parents[2] / "scripts" / "colab")
    if d not in sys.path:
        sys.path.insert(0, d)
    import overlap_check as oc
    return oc


def _clean(v):
    if v is None:
        return None
    try:
        if isinstance(v, float) and math.isnan(v):
            return None
    except TypeError:
        pass
    return v.item() if hasattr(v, "item") else v


class Budget:
    """What the learner may spend and has spent.
    - Live (ledger given, flotilla.rl.spend.Ledger): spent is the instance's uptime x its hourly price plus the disk,
      the same number the instance's auto-shutdown reads. Per-question seconds are still summed (gpu_seconds) for
      reporting only.
    - Dry run (no ledger): spent is the summed per-question seconds x usd_per_gpu_hour, an upper bound (questions
      one at a time).
    limit_usd is the learner's limit, the 15% held back for final benchmarks already taken off. charge() takes wall
    seconds whatever the reward's cost unit: tokens drive the reward only, never the budget or the shutdown."""

    def __init__(self, limit_usd: float, usd_per_gpu_hour: float, ledger=None):
        self.limit_usd, self.rate, self.ledger, self.seconds = limit_usd, usd_per_gpu_hour, ledger, 0.0
        self._lock = threading.Lock()      # the learner's concurrent questions charge and read it from threads

    def __getstate__(self):
        return {k: v for k, v in self.__dict__.items() if k != "_lock"}

    def __setstate__(self, d):
        self.__dict__.update(d)
        self._lock = threading.Lock()

    def charge(self, cost_s: float | None) -> None:
        with self._lock:
            self.seconds += float(cost_s or 0)
            if self.ledger is not None:
                self.ledger.tick()

    @property
    def spent_usd(self) -> float:
        with self._lock:
            if self.ledger is not None:
                return self.ledger.spent_usd()
            return self.seconds / 3600 * self.rate

    @property
    def left_usd(self) -> float:
        return self.limit_usd - self.spent_usd


class Draining(RuntimeError):
    """The API answered 503: the instance is draining (stopping). The question was not answered."""


class GradeError(RuntimeError):
    """The route answered but our side could not grade it (a bad or missing grader input, such as a code row without
    tests): the run says nothing about the route, so the learner logs it invalid and leaves it out of every stat."""


class ReplayEnv:
    """The saved runs as a live environment. env: overlap_check.chain_env's dict. Each run's cost is relabelled in the
    cost unit (tokens: tokens_out + token_w * tokens_in from the saved run's token counts); run() charges the budget
    the run's seconds (cost_s)."""

    def __init__(self, env: dict, budget: Budget, cost_unit: str = "tokens", token_w: float = TOKEN_W):
        self.routes, self.budget, self.cost_unit, self.token_w = env["routes"], budget, cost_unit, token_w
        self.task_type = env["task_type"]
        self.runs = env["runs"]
        self._rows = {k: with_costs({c: _clean(v) for c, v in r.items()}, cost_unit, token_w)
                      for k, r in self.runs.to_dict("index").items()}

    def has(self, qid: str, route: str) -> bool:
        r = self._rows.get((qid, route))
        return bool(r and r.get("has_run") and r.get("correct") is not None)

    def peek(self, qid: str, route: str) -> dict:
        """The saved run without charging the budget (replay only: the true always-deep on the same questions)."""
        return dict(self._rows[(qid, route)])

    def run(self, q: dict, route: str) -> dict:
        r = dict(self._rows[(q["id"], route)])
        self.budget.charge(r.get("cost_s"))
        r["correct"] = bool(r.get("correct"))
        return r


class LiveEnv:
    """The Flotilla API on the GPU instance: POST {api}/run {"id", "question", "task_type", "route"} returns the
    trace record fields (final_answer, wall_seconds and SIGNALS; tokens_in and tokens_out summed over every model call
    of the run). Graded here with overlap_check.grade (the pool's graders). The budget is charged the run's wall
    seconds (cost_s; with a ledger the budget reads the ledger); the policy and the reward see cost, the record's
    tokens_out + token_w * tokens_in in the tokens unit (a record without token counts falls back to its wall seconds
    mapped to tokens by the run-03 fit, cost_tokens_estimated True) or the wall seconds in the seconds unit. Code rows
    carry their tests in row["tests"] (JSON); a row without them (a question restored from a checkpoint, or a stream
    written before the builder kept every column) takes them from tests_by_id, then from its public_tests."""

    def __init__(self, api: str, routes: list[str], budget: Budget, timeout_s: float = 3600, grade=None,
                 cost_unit: str = "tokens", token_w: float = TOKEN_W, tests_by_id: dict | None = None):
        self.api, self.routes, self.budget, self.timeout_s = api.rstrip("/"), routes, budget, timeout_s
        self.tests_by_id = tests_by_id or {}
        self.grade, self.cost_unit, self.token_w = grade, cost_unit, token_w

    def has(self, qid: str, route: str) -> bool:
        return True

    def run(self, q: dict, route: str) -> dict:
        oc = overlap_check()
        body = json.dumps({"id": q["id"], "question": q["question"], "task_type": q["task_type"],
                           "route": route}).encode()
        req = urllib.request.Request(self.api + "/run", body, {"Content-Type": "application/json"})
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                rec = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            if e.code == 503:
                raise Draining(f"{q['id']} {route}: API draining (503)") from e
            raise
        cost = float(rec.get("wall_seconds") or (time.time() - t0))
        self.budget.charge(cost)
        try:
            return self.record(q, rec, cost, oc)
        except Exception as e:
            raise GradeError(f"{type(e).__name__}: {e}") from e

    def code_tests(self, q: dict) -> str:
        """A code row's tests (JSON): its own, else tests_by_id's, else its public_tests."""
        t = q.get("tests") or self.tests_by_id.get(q["id"]) or q.get("public_tests")
        if not t:
            raise KeyError(f"{q['id']}: no tests")
        return t

    def record(self, q: dict, rec: dict, cost: float, oc=None) -> dict:
        """The learner's record of one API record: graded, with its costs (cost_s = wall seconds)."""
        from flotilla.routers import label_loop
        oc = oc or overlap_check()
        it = oc.item({**q, "ground_truth": q.get("ground_truth")},
                     {q["id"]: json.loads(self.code_tests(q))} if q["task_type"] == "code" else None)
        if isinstance(it.get("ground_truth"), str) and it["ground_truth"]:
            it["ground_truth"] = json.loads(it["ground_truth"])
        correct = (self.grade or label_loop.grade)(it, rec.get("final_answer"))
        ans = rec.get("final_answer")
        out = with_costs({"correct": bool(correct), "cost_s": cost, "answer": ans,
                          "norm_answer": oc.norm_answer(q["task_type"], ans, q["question"]),
                          **{k: rec.get(k) for k in SIGNALS}, "raw": rec}, self.cost_unit, self.token_w)
        if out["cost_tokens"] is None:
            out["cost_tokens"] = max(0.0, (cost - H100_S_PER_RUN) / H100_S_PER_TOKEN)
            out["h100_equiv_s"], out["cost_tokens_estimated"] = h100_equiv_s(out["cost_tokens"]), True
            if self.cost_unit == "tokens":
                out["cost"] = out["cost_tokens"]
        return out
