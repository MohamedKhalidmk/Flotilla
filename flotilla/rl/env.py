"""Where the learner's questions are answered: ReplayEnv plays back the saved 1,450 runs (overlap_check.chain_env) as
if they were live, LiveEnv asks the Flotilla API on the GPU instance and grades with the pool's grader.

Both return the same record for (question, route): correct, cost_s, answer, norm_answer and the run signals
(CHAIN_SIGNALS), and both keep the budget (US$ from GPU seconds at usd_per_gpu_hour)."""
import json
import math
import time
import urllib.request

SIGNALS = ["verifier_verdict", "verifier_attempts", "hit_length", "tokens_out", "tokens_in", "model_calls",
           "tool_calls", "self_check_rounds", "self_check_failed", "self_check_revised"]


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
    limit_usd is the learner's limit, the 15% held back for final benchmarks already taken off."""

    def __init__(self, limit_usd: float, usd_per_gpu_hour: float, ledger=None):
        self.limit_usd, self.rate, self.ledger, self.seconds = limit_usd, usd_per_gpu_hour, ledger, 0.0

    def charge(self, cost_s: float | None) -> None:
        self.seconds += float(cost_s or 0)
        if self.ledger is not None:
            self.ledger.tick()

    @property
    def spent_usd(self) -> float:
        if self.ledger is not None:
            return self.ledger.spent_usd()
        return self.seconds / 3600 * self.rate

    @property
    def left_usd(self) -> float:
        return self.limit_usd - self.spent_usd


class ReplayEnv:
    """The saved runs as a live environment. env: overlap_check.chain_env's dict. run() charges the budget."""

    def __init__(self, env: dict, budget: Budget):
        self.routes, self.budget = env["routes"], budget
        self.task_type = env["task_type"]
        self.runs = env["runs"]
        self._rows = {k: {c: _clean(v) for c, v in r.items()} for k, r in self.runs.to_dict("index").items()}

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
    trace record fields (final_answer, wall_seconds and SIGNALS). Graded here with overlap_check.grade (the pool's
    graders); the cost is the run's wall seconds. Code rows carry their tests in row["tests"] (JSON)."""

    def __init__(self, api: str, routes: list[str], budget: Budget, timeout_s: float = 3600, grade=None):
        self.api, self.routes, self.budget, self.timeout_s = api.rstrip("/"), routes, budget, timeout_s
        self.grade = grade

    def has(self, qid: str, route: str) -> bool:
        return True

    def run(self, q: dict, route: str) -> dict:
        from flotilla.routers import label_loop
        oc = overlap_check()
        body = json.dumps({"id": q["id"], "question": q["question"], "task_type": q["task_type"],
                           "route": route}).encode()
        req = urllib.request.Request(self.api + "/run", body, {"Content-Type": "application/json"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            rec = json.loads(resp.read())
        cost = float(rec.get("wall_seconds") or (time.time() - t0))
        self.budget.charge(cost)
        it = oc.item({**q, "ground_truth": q.get("ground_truth")},
                     {q["id"]: json.loads(q["tests"])} if q["task_type"] == "code" else None)
        if isinstance(it.get("ground_truth"), str) and it["ground_truth"]:
            it["ground_truth"] = json.loads(it["ground_truth"])
        correct = (self.grade or label_loop.grade)(it, rec.get("final_answer"))
        ans = rec.get("final_answer")
        return {"correct": bool(correct), "cost_s": cost, "answer": ans,
                "norm_answer": oc.norm_answer(q["task_type"], ans, q["question"]),
                **{k: rec.get(k) for k in SIGNALS}, "raw": rec}
