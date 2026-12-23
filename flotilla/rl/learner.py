"""The live chain learner (2026-12-12). Started from the offline policy (heads fit on chain_env's train ids), then
updated online after every window of questions.

Stages (what the policy may do):
  1  single pick: step 1 only.
  2  chains of two: the router picks step 1, then the flip model decides whether to escalate to vote (first
     window: when P(right) < 0.7; then by the sampled gain). Before 2026-12-13 step 1 was deep; it was changed so
     the router keeps choosing and exploring. Stage 2 keeps stage 1's stratified always-deep reference slice.
  3  the router's step 1, then a learned escalation to any other route (deep first before 2026-12-13).
  4  stage 3 plus an agreement check: after an escalation, the two answers are compared; if they disagree and
     neither was vote, vote breaks the tie.
  5  three-way chain (2026-12-15, the last stage, reached only by `learner switch-stage` from the stage-3
     policy): the router's step 1, a learned escalation as in stage 3, then the same decision once more on step 2's
     answer: stop or escalate to a third route not yet run (at most 3 steps). No forced vote and no agreement check:
     vote is just one route it may choose. Its gate and auto rules are the last stage's (it repeats until the budget).
Stages 2-4 log every question to chains.jsonl: step-1 route and verdict, step-2 route and verdict (and the stage-4
tie-break), and the outcome: fixed (step 1 wrong, the escalation made it right), broke (step 1 right, made wrong),
wasted (escalated though step 1 was right, still right), both_wrong (escalated, wrong before and after), missed
(stopped on a wrong step 1) or kept (stopped on a right step 1). Each window's counts are in metrics.jsonl.

"Beats always-deep" (over the last RUNNING windows of the stage):
  - stage 1: against the live reference, a slice of every window (ref_frac, 0.25) answered by deep alone and pooled
    over every window so far: the 95% CI of the accuracy gap above 0 and reward above the reference's.
  - stages 1 and 2 since 2026-12-13: the reference slice is drawn stratified by task type (the window's mix), and
    the gate compares against the reference answered since state["ref_from_window"] (the corrected policy's).
  - stages 3 and 4: every chain runs deep first, so the comparison is paired on the same questions: the chain's final
    answer against deep's own step-1 answer. Beats when the 95% CI of the mean paired accuracy difference is above 0
    and the mean paired reward difference (escalation costs included) is positive. No reference slice is needed.
Move to the next stage as soon as the stage beats always-deep, or when accuracy levels off (the running accuracy has
not beaten the stage's best by LEVEL points for PATIENCE windows). Stop the stage when accuracy fell in each of the
last DROP windows. Every move and stop is logged
with its reason; a stop, the end of stage 4 and the budget limit are manual decisions: the learner
checkpoints, writes pending_decision.json, calls the pause hook and waits for decision.json
({"action": "next" | "repeat" | "stop"}).

Cost (2026-12-12): the reward and the policy's cost heads use the cost unit, by default tokens (cost_tokens =
tokens_out + token_w * tokens_in per route run, all model calls summed; lam per token, LAM_TOKENS), so the same lam
holds on any GPU. --cost-unit seconds restores wall seconds (lam per second, LAM). The budget never uses tokens: it is
the spend ledger live (uptime x price + disk) and summed wall seconds in the dry run. Every run and window still logs
wall seconds (cost_s, wall_seconds: the instance GPU's real seconds) and serial_cost_usd (those seconds x
usd_per_gpu_hour), plus cost_tokens and h100_equiv_s (run-03 H100-equivalent seconds from tokens,
flotilla.rl.env.h100_equiv_s); window rows are per-question means (serial_cost_usd_window: the window's total) and
the always-deep reference carries all four (always_deep_cost_s, _cost_tokens, _h100_equiv_s, _serial_cost_usd).
budget_spent_usd is the real spend (the ledger).


    python -m flotilla.rl.learner dry-run --dir $DIR --run-dir runs/rl-dry --serve
    python -m flotilla.rl.learner live --dir $DIR --stream rl_stream_5000.parquet --api http://localhost:8000 \
        --run-dir /data/rl --budget-usd 167.45 --usd-per-gpu-hour 1.861 --spend-ledger /data/rl/spend.json \
        --pause-cmd "make -C ~/flotilla-deploy pause" --cost-unit tokens --token-w 0.18 --lam 1.1e-05 --concurrency 8

Concurrency (2026-12-12): --concurrency N keeps up to N questions in flight on a rolling basis (vLLM batches them;
one stream at a time leaves the L4 mostly idle). Each question's chain runs in order inside its own task. Decisions
use the policy as of the last applied group: finished questions' runs are observed and the heads refit each time
--refit-every (default N) have finished, plus the window's refit at its end (Thompson sampling with delayed feedback).
Logs, metrics, checkpoints, the stage gate and the pause hook stay per window, in question-index order. Before each
question starts: spent + (in flight + 1) x the running mean serial_cost_usd of a finished question must stay within
the limit, else no new question starts and the window ends when the ones in flight finish. A 503 (the API draining)
stops new starts too; the drained question is retried in the next window, not counted as answered. A run waiting in
vLLM's queue (several vote escalations at once on a small KV cache) just blocks its own task.

Failures and restarts (2026-12-12, after the first L4 window died on one timed-out run): a timeout or API error is
one failed run (failed_run: wrong, reward 0, its error and wall seconds logged; never observed by the heads), never a
crash; the client timeout is 2 h (--timeout-s). --checkpoint-every N (25 live) checkpoints after every N finished
answers inside a window; a restart with --resume continues that window, keeping the finished answers and running the
rest again. --auto-decide rules answers the learner's own pauses unattended (auto_rules: only the budget stops).
"""
import argparse
import json
import math
import random
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from flotilla.rl.env import TOKEN_W, Budget, Draining, LiveEnv, ReplayEnv, overlap_check, with_costs
from flotilla.rl.policy import INIT_THRESHOLD, LAM, LAM_TOKENS, Policy, lam_for  # noqa: F401

RUNNING = 3
LEVEL = 0.5      # accuracy points: a running accuracy this much above the stage's best counts as progress
PATIENCE = 3     # windows without progress: the stage has levelled off
DROP = 3
MIN_WINDOWS = 2
CI_Z = 1.96      # "beats always-deep": the lower end of the 95% CI of the accuracy difference is above 0
REF_FRAC = 0.25  # stage 1's live always-deep reference slice
DEEP_FIRST = ()   # stages whose chains start with deep: none since 2026-12-13 (the router picks step 1 in
#                   every stage, so every stage keeps the stratified always-deep reference slice); (3, 4) restores it
STAGES = (1, 2, 3, 4)
THREE_WAY = 5   # stage 5: only through switch-stage; treated as the last stage (no stage after it)
OUTCOMES = ("fixed", "broke", "wasted", "both_wrong", "missed", "kept")


def outcome(step1_correct: bool, escalated: bool, final_correct: bool) -> str:
    """A chain's effect on one question, against its own step 1."""
    if not escalated:
        return "kept" if step1_correct else "missed"
    if step1_correct:
        return "wasted" if final_correct else "broke"
    return "fixed" if final_correct else "both_wrong"
RUN_FIELDS = ["id", "route", "source", "task_type", "tokens_in", "tokens_out", "model_calls", "calls", "tool_calls",
              "hit_length", "wall_seconds", "correct", "verifier_verdict", "verifier_attempts", "cost_tokens",
              "h100_equiv_s", "cost_tokens_estimated", "failed", "invalid", "error", "reward"]
COSTS = ("cost_s", "cost", "cost_tokens", "h100_equiv_s")   # wall seconds, the reward's cost, tokens, H100-equiv s


def run_costs(rec: dict) -> dict:
    """One run's costs as floats (missing as 0): cost_s (wall seconds), cost (the reward's unit), cost_tokens,
    h100_equiv_s. cost falls back to cost_s for a record without one."""
    f = lambda v: float(v or 0)
    return {"cost_s": f(rec.get("cost_s")), "cost": f(rec["cost"] if "cost" in rec else rec.get("cost_s")),
            "cost_tokens": f(rec.get("cost_tokens")), "h100_equiv_s": f(rec.get("h100_equiv_s"))}


def _add(out: dict, rec: dict) -> None:
    for k, v in run_costs(rec).items():
        out[k] = out.get(k, 0.0) + v


def failed_run(err: Exception, wall_s: float) -> dict:
    """A run that timed out or hit an API error (2026-12-12): wrong, with reward 0 (cost 0 in the reward's unit and
    in tokens), its wall seconds kept for the $ logs. Logged with failed True and the error; never observed by the
    heads (a fake cost of 0 would teach them the slowest runs are cheap). A grading error (GradeError: the route
    answered, we could not grade it) is also invalid: left out of the window's stats and the always-deep reference."""
    from flotilla.rl.env import GradeError
    return {"correct": False, "failed": True, "invalid": isinstance(err, GradeError),
            "error": f"{type(err).__name__}: {err}"[:300], "answer": None,
            "norm_answer": None, "cost_s": float(wall_s), "cost": 0.0, "cost_tokens": 0.0, "h100_equiv_s": 0.0,
            "wall_seconds": float(wall_s), "reward": 0.0}


def stratified_ref(qs: list[dict], n_ref: int, rng: random.Random) -> set[int]:
    """n_ref question indices drawn stratified by task type: each type gets its share of n_ref (largest remainder),
    so the always-deep reference has the window's task mix."""
    by = {}
    for i, q in enumerate(qs):
        by.setdefault(q.get("task_type"), []).append(i)
    quota = {t: n_ref * len(v) / len(qs) for t, v in by.items()}
    take = {t: int(math.floor(x)) for t, x in quota.items()}
    for t in sorted(quota, key=lambda t: quota[t] - take[t], reverse=True)[: n_ref - sum(take.values())]:
        take[t] += 1
    out = set()
    for t in sorted(by, key=str):
        out |= set(rng.sample(by[t], min(take[t], len(by[t]))))
    return out


def by_task(rows: list[dict], key: str = "task_type") -> dict:
    """{task type: accuracy %, n} over rows that carry it."""
    out = {}
    for r in rows:
        t = r.get(key)
        if t is None:
            continue
        a = out.setdefault(t, [0, 0])
        a[0] += bool(r["correct"])
        a[1] += 1
    return {t: {"accuracy": round(100 * a / n, 1), "n": n} for t, (a, n) in sorted(out.items())}


class Learner:
    def __init__(self, policy: Policy, env, stream: list[dict], embed, run_dir: str, window: int = 100,
                 ref_frac: float = REF_FRAC, pause_hook=None, auto_decision: str | None = None, seed: int = 0,
                 concurrency: int = 1, refit_every: int | None = None, question_rng: bool | None = None,
                 checkpoint_every: int = 0, stall_s: float = 0, log_props: bool = False):
        """stream: question rows in order; embed: {id: vector} or a function rows -> (n, d); pause_hook: a shell
        command or a callable (None: no-op); auto_decision: answer decisions without waiting (dry run).
        concurrency: questions in flight at once (1: the serial learner). refit_every: observe and refit after every
        this many finished questions (None: concurrency when > 1, else 0 = only at the window's end).
        question_rng: each question draws from its own generator seeded (seed, window, index) (None: when
        concurrency > 1; 1 keeps the policy's shared generator, so it reproduces the serial learner exactly)."""
        self.policy, self.env, self.stream, self.embed = policy, env, stream, embed
        self.concurrency, self.seed, self.checkpoint_every = max(1, int(concurrency)), seed, int(checkpoint_every)
        self.stall_s = float(stall_s)
        self.log_props = log_props
        self.refit_every = (self.concurrency if self.concurrency > 1 else 0) if refit_every is None else refit_every
        self.question_rng = self.concurrency > 1 if question_rng is None else question_rng
        self._plock, self._halt = threading.RLock(), None
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        (self.run_dir / "checkpoints").mkdir(exist_ok=True)
        self.window, self.ref_frac, self.pause_hook, self.auto = window, ref_frac, pause_hook, auto_decision
        self.rng = random.Random(seed)
        self.state = {"pos": 0, "window": 0, "stage": 1, "stage_windows": [], "history": [], "done": False,
                      "ref": [], "paired": [], "questions_done": 0,
                      "last_decision": "started from the offline policy"}

    def _ref(self) -> list[dict]:
        """The always-deep reference slice the gate uses: entries since state["ref_from_window"] (all by default)."""
        k = self.state.get("ref_from_window", 0)
        return [r for r in self.state["ref"] if r["window"] >= k]

    def _alive(self) -> None:
        """Progress (a question started or finished, a window began): re-arms the stall watchdog. With stall_s > 0,
        no progress for stall_s seconds makes faulthandler (a C thread: it fires even when the main thread is stuck
        inside C code holding the GIL, as on 2026-12-13 06:28) dump every thread's stack to stderr and exit 1, so
        systemd restarts the learner from its last checkpoint. Keep stall_s above the client timeout."""
        if self.stall_s > 0:
            import faulthandler
            faulthandler.dump_traceback_later(self.stall_s, exit=True)

    # -------------------------------------------------------------- one question
    def _x(self, q: dict) -> np.ndarray:
        if callable(self.embed):
            return np.asarray(self.embed([q]))[0]
        return np.asarray(self.embed[q["id"]])

    def _run(self, q: dict, route: str, log: list) -> dict:
        t0 = time.time()
        try:
            rec = self.env.run(q, route)
        except Draining:
            raise
        except Exception as e:          # a timeout or API error: one failed run, reward 0, never a crash
            rec = failed_run(e, time.time() - t0)
            try:
                self.env.budget.charge(rec["cost_s"])
            except Exception:
                pass
        log.append({"id": q["id"], "route": route, "source": q.get("source"), "task_type": q.get("task_type"),
                    "final_answer": rec.get("answer"), "wall_seconds": rec.get("cost_s"),
                    "serial_cost_usd": round(float(rec.get("cost_s") or 0) / 3600 * self.env.budget.rate, 6),
                    "cost": rec.get("cost"),
                    **{k: rec.get(k) for k in RUN_FIELDS if k in rec and k not in ("id", "route")},
                    "stage": self.state["stage"], "window": self.state["window"]})
        return rec

    def answer(self, q: dict, log: list, x=None, rng=None, obs: list | None = None, explore: bool = True) -> dict:
        """The current stage's chain on one question, in order (step 1, any escalation, stage 4's tie-break).
        Returns the outcome row for the window. x: its embedding (else computed); rng: the question's own generator
        for the Thompson draws (None: the policy's shared one); obs: collect the runs to observe instead of observing
        them at once (the concurrent window applies them in groups from the main thread)."""
        st, pol = self.state["stage"], self.policy
        x = self._x(q) if x is None else x
        _obs = (lambda *a: pol.observe(*a, live=True)) if obs is None else (lambda *a: obs.append(a))
        observe = lambda x_, r_, rec_: None if rec_.get("failed") else _obs(x_, r_, rec_)
        allowed = [r for r in pol.routes if self.env.has(q["id"], r)] or pol.routes
        first_window = not any(h["stage"] == st for h in self.state["history"])
        thr = INIT_THRESHOLD if st == 2 and first_window else None
        task = q.get("task_type")
        probs = None
        if st in DEEP_FIRST:     # every chain runs deep first: the paired always-deep reference comes for free
            a, explored = ("deep" if "deep" in allowed else allowed[0]), False
        else:
            with self._plock:
                a, explored = pol.pick(x, allowed, explore=explore, rng=rng, task=task)
                if self.log_props:
                    probs = pol.pick_probs(x, allowed, task=task, seed=hash(q["id"]) % (2 ** 31))
        ra = self._run(q, a, log)
        ra.setdefault("task_type", task)
        observe(x, a, ra)
        out = {"id": q["id"], "stage": st, "step1": a, "step1_correct": bool(ra["correct"]), "step2": "stop",
               "step2_correct": None, "final": a, "explored": explored, "correct": ra["correct"],
               **run_costs(ra), "pass": q.get("pass", 1), "task_type": task}
        if probs is not None:
            out["pick_probs"], out["propensity"] = probs, probs.get(a)
        if ra.get("invalid"):
            out["invalid"] = True
        if a == "deep":
            out["deep_correct"] = bool(ra["correct"])
            out.update({f"deep_{k}": v for k, v in run_costs(ra).items()})
        if st == 1:
            return out
        out["outcome"] = "kept" if ra["correct"] else "missed"
        targets = ["vote"] if st == 2 else [r for r in allowed if r != a]
        targets = [t for t in targets if t in allowed and t != a]
        if not targets:
            return out
        with self._plock:
            b, pr = pol.escalate(x, a, ra, targets, explore=explore, threshold=thr, rng=rng, task=task)
        out["p_right"] = pr
        if b == "stop":
            return out
        with self._plock:
            out["explored"] = out["explored"] or b != pol.escalate(x, a, ra, targets, explore=False, threshold=thr,
                                                                  rng=rng, task=task)[0]
        rb = self._run(q, b, log)
        rb.setdefault("task_type", task)
        observe(x, b, rb)
        out.update(step2=b, step2_correct=bool(rb["correct"]), final=b, correct=rb["correct"])
        out["invalid"] = out.get("invalid", False) or bool(rb.get("invalid"))
        _add(out, rb)
        if st == THREE_WAY:     # step 3: the same decision once more, on step 2's answer, to a route not yet run
            t3 = [r for r in allowed if r not in (a, b)]
            if not t3:
                return out
            with self._plock:
                c, pr2 = pol.escalate(x, b, rb, t3, explore=explore, rng=rng, task=task)
            out["p_right2"] = pr2
            if c == "stop":
                out["step3"] = "stop"
                return out
            with self._plock:
                out["explored"] = out["explored"] or c != pol.escalate(x, b, rb, t3, explore=False, rng=rng,
                                                                      task=task)[0]
            rc = self._run(q, c, log)
            rc.setdefault("task_type", task)
            observe(x, c, rc)
            out.update(step3=c, step3_correct=bool(rc["correct"]), final=c, correct=rc["correct"])
            out["invalid"] = out.get("invalid", False) or bool(rc.get("invalid"))
            _add(out, rc)
            return out
        if st == 4 and "vote" not in (a, b) and "vote" in allowed:
            oc = overlap_check()
            agree = oc.answers_agree(q["task_type"], ra.get("norm_answer"), rb.get("norm_answer"), sympy=False)
            out["agree"] = agree
            if not agree:
                rv = self._run(q, "vote", log)
                rv.setdefault("task_type", task)
                observe(x, "vote", rv)
                out.update(step3="vote", step3_correct=bool(rv["correct"]), final="vote", correct=rv["correct"])
                out["invalid"] = out.get("invalid", False) or bool(rv.get("invalid"))
                _add(out, rv)
        return out

    # -------------------------------------------------------------- one window
    def _embed_all(self, qs: list[dict]) -> list:
        if not callable(self.embed):
            return [np.asarray(self.embed[q["id"]]) for q in qs]
        out = []
        for k in range(0, len(qs), 32):
            out += list(np.asarray(self.embed(qs[k:k + 32])))
        return out

    def _task(self, i: int, q: dict, x, is_ref: bool) -> dict:
        """One question of the window, start to finish (runs in a worker thread when concurrency > 1). Returns its
        logs, the runs to observe and its outcome; a 503 (draining) returns it as not run."""
        log, obs = [], []
        rng = np.random.default_rng([self.seed, self.state["window"], i]) if self.question_rng else None
        try:
            if is_ref:
                r = self._run(q, "deep", log)
                r.setdefault("task_type", q.get("task_type"))
                if not r.get("failed"):
                    obs.append((x, "deep", r))
                return {"i": i, "kind": "ref", "rec": r, "log": log, "obs": obs}
            return {"i": i, "kind": "q", "out": self.answer(q, log, x=x, rng=rng, obs=obs), "log": log, "obs": obs}
        except Draining as e:
            return {"i": i, "kind": "drained", "q": q, "log": log, "obs": obs, "why": str(e)}

    def _expected_usd(self) -> float:
        s = self.state
        return s.get("q_usd_sum", 0.0) / s["q_usd_n"] if s.get("q_usd_n") else 0.0

    def _may_start(self, in_flight: int) -> bool:
        """The dispatch rule: start another question only if nothing halted the window and spent (the ledger live)
        + (questions in flight + 1) x the expected cost of a question stays within the limit. Expected cost: the
        running mean of finished questions' serial_cost_usd (their runs' wall seconds x usd_per_gpu_hour; 0 before
        the first finishes). Concurrent runs overlap, so this overstates a question's share of the uptime: a
        conservative margin."""
        if self._halt:
            return False
        b = self.env.budget
        if b.spent_usd + (in_flight + 1) * self._expected_usd() > b.limit_usd or b.left_usd <= 0:
            self._halt = self._halt or (f"budget limit reached (${b.spent_usd:.2f} of ${b.limit_usd:.2f}, "
                                        f"{in_flight} in flight) in stage {self.state['stage']}")
            return False
        return True

    def _finished(self, res: dict) -> None:
        """Main thread, as each question finishes: its cost into the running mean, a drain halts dispatch."""
        s = self.state
        if res["kind"] != "drained":
            s["q_usd_sum"] = s.get("q_usd_sum", 0.0) + sum(r.get("serial_cost_usd") or 0 for r in res["log"])
            s["q_usd_n"] = s.get("q_usd_n", 0) + 1
        elif not self._halt:
            self._halt = f"API draining: {res['why']}"

    def _apply(self, group: list[dict], refit: bool) -> None:
        """Main thread: a group of finished questions' runs observed (in question-index order), then a refit."""
        for res in sorted(group, key=lambda r: r["i"]):
            for o in res["obs"]:
                self.policy.observe(*o, live=True)
        if refit:
            with self._plock:
                self.policy.fit()

    def step_window(self) -> dict | None:
        """One window, up to `concurrency` questions in flight on a rolling basis (a new one starts as soon as one
        finishes). Questions are decided with the policy as of the last applied group (Thompson sampling with
        delayed feedback): finished results are held and observed together each time `refit_every` have finished,
        then the heads are refit; the rest at the window's end, followed by the window's refit as before (with
        concurrency 1 and refit_every 0 this is exactly the serial learner). Logs, metrics, the stage gate and the
        checkpoint use finished answers only, in question-index order. No new question starts once the budget rule
        (_may_start) fails or the API drains (503); questions in flight finish, unstarted ones stay queued and
        drained ones are retried in the next window, never counted as answered."""
        s = self.state
        part = s.get("partial")
        self._halt = None
        if part:                # resumed inside a window: its finished answers are kept, the rest run again
            qs, is_ref, n_retry = part["qs"], part["is_ref"], part["n_retry"]
            results = {int(i): r for i, r in part["results"].items()}
        else:
            retry = s.get("retry", [])
            new = self.stream[s["pos"]: s["pos"] + self.window - len(retry)]
            qs, n_retry = retry + new, len(retry)
            if not qs:
                return None
            s["window"] += 1
            n_ref = (max(1, round(self.ref_frac * len(qs))) if self.ref_frac > 0 and s["stage"] not in DEEP_FIRST
                     else 0)
            ref_idx = (stratified_ref(qs, n_ref, self.rng) if s.get("ref_stratified") else
                       set(self.rng.sample(range(len(qs)), min(n_ref, len(qs)))))
            is_ref = [i in ref_idx and self.env.has(q["id"], "deep") for i, q in enumerate(qs)]
            results = {}
        self._alive()
        xs = self._embed_all(qs)
        todo = [i for i in range(len(qs)) if i not in results]     # always dispatched in index order
        group, every, ce = [], self.refit_every, self.checkpoint_every

        def done(res):
            self._alive()
            results[res["i"]] = res
            self._finished(res)
            group.append(res)
            if every and len(group) >= every:
                self._apply(group, refit=True)
                group.clear()
            if ce and len(results) % ce == 0 and len(results) < len(qs):
                self._apply(group, refit=bool(every))
                group.clear()
                self._checkpoint_partial(qs, is_ref, n_retry, results)

        if self.concurrency == 1:
            while todo and self._may_start(0):
                i = todo.pop(0)
                done(self._task(i, qs[i], xs[i], is_ref[i]))
        else:
            from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
            with ThreadPoolExecutor(self.concurrency) as pool:
                futs = set()
                while True:
                    while todo and len(futs) < self.concurrency and self._may_start(len(futs)):
                        i = todo.pop(0)
                        futs.add(pool.submit(self._task, i, qs[i], xs[i], is_ref[i]))
                        self._alive()
                    if not futs:
                        break
                    fin, futs = wait(futs, return_when=FIRST_COMPLETED)
                    for f in sorted(fin, key=lambda f: f.result()["i"]):
                        done(f.result())
        self._apply(group, refit=False)
        s.pop("partial", None)
        drained = [i for i in results if results[i]["kind"] == "drained"]
        s["retry"] = [qs[i] for i in sorted(drained + [i for i in todo if i < n_retry])]
        s["pos"] += (len(qs) - n_retry) - sum(1 for i in todo if i >= n_retry)
        answered = [results[i] for i in sorted(results) if results[i]["kind"] != "drained"]
        if not answered:
            s["window"] -= 1
            self.need_decision(self._halt or "nothing to run", final=bool(self._halt and "budget" in self._halt))
            return {"window": s["window"], "empty": True}
        log, outs, n_invalid, qlog = [], [], 0, []
        for res in [results[i] for i in sorted(results)]:
            log += res["log"]
            if res["kind"] in ("ref", "q"):
                o = res.get("out") or {}
                rec = res.get("rec") or {}
                qlog.append({"window": s["window"], "stage": s["stage"], "id": qs[res["i"]]["id"], "i": res["i"],
                             "task_type": qs[res["i"]].get("task_type"), "kind": res["kind"],
                             "step1": o.get("step1", "deep"), "explored": o.get("explored", False),
                             "propensity": o.get("propensity"), "pick_probs": o.get("pick_probs"),
                             "step2": o.get("step2", "stop"),
                             **({"step3": o.get("step3") or "stop"} if s["stage"] == THREE_WAY else {}),
                             "correct": bool(o["correct"] if o else rec.get("correct")),
                             "invalid": bool(o.get("invalid") or rec.get("invalid")),
                             "cost_tokens": (o or rec).get("cost_tokens")})
            if (res.get("rec") or res.get("out") or {}).get("invalid"):
                n_invalid += 1          # graded by nobody: in runs.jsonl (invalid True), in no stat
                continue
            if res["kind"] == "ref":
                s["ref"].append({"window": s["window"], "id": qs[res["i"]]["id"], "task_type": qs[res["i"]].get("task_type"),
                                 "correct": bool(res["rec"]["correct"]),
                                 **run_costs(res["rec"])})
            elif res["kind"] == "q":
                outs.append(res["out"])
        s["questions_done"] += len(answered)
        chains = []
        for o in outs:
            if o["stage"] >= 2:
                o["outcome"] = outcome(o["step1_correct"], o["step2"] != "stop", bool(o["correct"]))
                chains.append({k: o.get(k) for k in ("id", "stage", "step1", "step1_correct", "step2", "step2_correct",
                                                      "step3", "step3_correct", "final", "correct", "outcome",
                                                      "p_right", "p_right2", "cost_s", "cost_tokens", "h100_equiv_s", "explored")}
                              | {"window": s["window"], "wall_seconds": o["cost_s"],
                                 "serial_cost_usd": round(o["cost_s"] / 3600 * self.env.budget.rate, 6)})
        if qlog:
            with open(self.run_dir / "questions.jsonl", "a") as f:
                for c in qlog:
                    f.write(json.dumps(c, default=str) + "\n")
        if chains:
            with open(self.run_dir / "chains.jsonl", "a") as f:
                for c in chains:
                    f.write(json.dumps(c, default=str) + "\n")
        for o in outs:
            if "deep_correct" in o and o["stage"] in DEEP_FIRST:
                s["paired"].append({"window": s["window"], "stage": s["stage"],
                                    "d_acc": float(o["correct"]) - float(o["deep_correct"]),
                                    "d_reward": float(o["correct"]) - float(o["deep_correct"])
                                    - self.policy.lam * (o["cost"] - o["deep_cost"])})
        with self._plock:
            self.policy.fit()
        with open(self.run_dir / "runs.jsonl", "a") as f:
            for r in log:
                f.write(json.dumps(r, default=str) + "\n")
        m = self.metrics(outs)
        m["invalid"] = n_invalid
        s["history"].append(m)
        s["stage_windows"].append(m)
        if self._halt:          # budget or drain stopped the window early: pause for a decision after logging it
            m["halted"] = self._halt
            self.need_decision(self._halt, final="budget" in self._halt)
        else:
            self.decide()
        m["last_decision"] = s["last_decision"]
        with open(self.run_dir / "metrics.jsonl", "a") as f:
            f.write(json.dumps(m) + "\n")
        self.checkpoint()
        return m

    def metrics(self, outs: list[dict]) -> dict:
        s, pol = self.state, self.policy
        n = len(outs) or 1
        paired = [o for o in outs if "deep_correct" in o]
        ref_costs = {}
        if s["stage"] in DEEP_FIRST and paired:      # deep's own step-1 answers on these questions
            ref_acc = 100 * np.mean([o["deep_correct"] for o in paired])
            ref_costs = {k: float(np.mean([o.get(f"deep_{k}", 0.0) for o in paired])) for k in COSTS}
            ref_kind = "paired"
        else:                               # stages 1-2: the pooled reference slice (since ref_from_window)
            ref_w = self._ref()
            ref_acc = 100 * np.mean([r["correct"] for r in ref_w]) if ref_w else None
            if ref_w:
                ref_costs = {k: float(np.mean([r.get(k, r["cost_s"] if k == "cost" else 0.0) for r in ref_w]))
                             for k in COSTS}
            ref_kind = "reference slice"
        ref_cost = ref_costs.get("cost_s")
        rnd = lambda v, d=2: None if v is None else round(v, d)
        passes = [o.get("pass", 1) for o in outs]
        acc = 100 * sum(o["correct"] for o in outs) / n
        cost = sum(o["cost_s"] for o in outs) / n
        b = self.env.budget
        return {"window": s["window"], "stage": s["stage"], "accuracy": round(acc, 2),
                "always_deep_accuracy": None if ref_acc is None else round(float(ref_acc), 2),
                "always_deep_cost_s": None if ref_cost is None else round(ref_cost, 2),
                "gap_to_deep": None if ref_acc is None else round(acc - float(ref_acc), 2),
                "cost_s": round(cost, 2),
                "cost_tokens": round(sum(o.get("cost_tokens", 0.0) for o in outs) / n, 1),
                "h100_equiv_s": round(sum(o.get("h100_equiv_s", 0.0) for o in outs) / n, 2),
                "always_deep_cost_tokens": rnd(ref_costs.get("cost_tokens"), 1),
                "always_deep_h100_equiv_s": rnd(ref_costs.get("h100_equiv_s")),
                "wall_seconds": round(cost, 2),
                "serial_cost_usd": round(cost / 3600 * b.rate, 6),
                "serial_cost_usd_window": round(cost * n / 3600 * b.rate, 4),
                "always_deep_serial_cost_usd": None if ref_cost is None else round(ref_cost / 3600 * b.rate, 6),
                "cost_unit": getattr(pol, "cost_unit", "seconds"), "lam": pol.lam,
                "reward": round(sum(o["correct"] - pol.lam * o.get("cost", o["cost_s"]) for o in outs) / n, 4),
                "pick_share": {r: round(100 * sum(o["step1"] == r for o in outs) / n, 1) for r in pol.routes},
                "route_accuracy": {r: {"accuracy": round(100 * sum(bool(o["step1_correct"]) for o in outs
                                                                    if o["step1"] == r) / k, 1), "n": k}
                                   for r in pol.routes if (k := sum(o["step1"] == r for o in outs))},
                "explore_share": round(100 * sum(o["explored"] for o in outs) / n, 1),
                "escalation_share": round(100 * sum(o["step2"] != "stop" for o in outs) / n, 1),
                "budget_spent_usd": round(b.spent_usd, 2), "budget_limit_usd": round(b.limit_usd, 2),
                "budget_basis": "instance uptime + disk" if b.ledger is not None else "summed question seconds",
                "gpu_seconds": round(b.seconds, 1),
                "questions_done": s["questions_done"], "last_decision": s["last_decision"], "n_policy": len(outs),
                "always_deep_kind": ref_kind, "always_deep_n": len(paired) if ref_kind == "paired" else len(self._ref()),
                "accuracy_by_task": by_task(outs), "always_deep_by_task": by_task(self._ref(), key="task_type"),
                **{k: sum(o.get("outcome") == k for o in outs) for k in OUTCOMES},
                **({"step3_share": round(100 * sum(o.get("step3") not in (None, "stop") for o in outs) / n, 1),
                    **{f"step3_{k}": sum(o.get("step3") not in (None, "stop") and
                                         outcome(bool(o["step2_correct"]), True, bool(o["correct"])) == k
                                         for o in outs) for k in ("fixed", "broke", "wasted", "both_wrong")}}
                   if s["stage"] == THREE_WAY else {}),
                "pass": max(passes) if passes else 1,
                "seen_questions": bool(passes) and max(passes) > 1,
                **self._same_question_deep(outs)}

    def _same_question_deep(self, outs: list[dict]) -> dict:
        """Replay only: always-deep's accuracy on this window's policy questions (free there, so the live
        reference's sampling noise can be checked)."""
        peek = getattr(self.env, "peek", None)
        if not peek or not outs:
            return {}
        d = [peek(o["id"], "deep") for o in outs]
        d = [r for r in d if r.get("correct") is not None]
        return {"always_deep_same_questions": round(100 * sum(bool(r["correct"]) for r in d) / len(d), 2)} if d else {}

    # -------------------------------------------------------------- stage logic
    def decide(self) -> None:
        s, w = self.state, self.state["stage_windows"]
        if self.env.budget.left_usd <= 0:
            return self.need_decision(f"budget limit reached (${self.env.budget.spent_usd:.2f} of "
                                      f"${self.env.budget.limit_usd:.2f}) in stage {s['stage']}", final=True)
        need = max(MIN_WINDOWS, s.get("min_windows", 0))
        if len(w) < need:
            s["last_decision"] = f"window {s['window']}: stage {s['stage']}, collecting ({len(w)}/{need})"
            return
        last = w[-RUNNING:]
        acc = float(np.mean([m["accuracy"] for m in last]))
        rew = float(np.mean([m["reward"] for m in last]))
        if len(w) > DROP and all(w[-i]["accuracy"] < w[-i - 1]["accuracy"] for i in range(1, DROP + 1)):
            return self.need_decision(f"stage {s['stage']} stopped: accuracy fell {DROP} windows in a row "
                                      f"({' > '.join(str(m['accuracy']) for m in w[-DROP - 1:])})")
        beats, why = self.beats_deep(last)
        if beats:
            return self.next_stage(f"stage {s['stage']} beats always-deep over the last {len(last)} windows: {why}")
        if acc > s.get("stage_best", -1) + LEVEL:
            s["stage_best"], s["since_best"] = acc, 0
        else:
            s["since_best"] = s.get("since_best", 0) + 1
        if s["since_best"] >= PATIENCE:
            return self.next_stage(f"stage {s['stage']} levelled off: running accuracy {acc:.1f}, no gain over "
                                   f"{s['stage_best']:.1f} for {PATIENCE} windows")
        s["last_decision"] = (f"window {s['window']}: stage {s['stage']} continues, running accuracy {acc:.1f}"
                              + ("" if beats is None else f", not yet above always-deep ({why})"))

    def beats_deep(self, last: list[dict]) -> tuple[bool | None, str]:
        """Stage 1: running accuracy against the pooled reference slice; stage 2 on: paired differences against
        deep's own step-1 answers on the same questions. Both need the 95% CI of the accuracy difference above 0
        and a positive reward difference. Returns (beats or None when there is no reference, reason)."""
        s, lam = self.state, self.policy.lam
        wins = {m["window"] for m in last}
        if s["stage"] in DEEP_FIRST:
            d = [p for p in s["paired"] if p["window"] in wins and p["stage"] == s["stage"]]
            if len(d) < 2:
                return None, ""
            da = np.array([p["d_acc"] for p in d])
            mean, se = 100 * da.mean(), 100 * da.std(ddof=1) / math.sqrt(len(da))
            dr = float(np.mean([p["d_reward"] for p in d]))
            lo, hi = mean - CI_Z * se, mean + CI_Z * se
            return bool(lo > 0 and dr > 0), (f"paired on {len(d)} questions: accuracy difference {mean:+.1f} points "
                                       f"(95% CI {lo:+.1f} to {hi:+.1f}), reward difference {dr:+.4f}")
        ref_w = self._ref()
        if not ref_w:
            return None, ""
        n_pol = sum(m["n_policy"] for m in last)
        acc = sum(m["accuracy"] * m["n_policy"] for m in last) / max(n_pol, 1)
        rew = sum(m["reward"] * m["n_policy"] for m in last) / max(n_pol, 1)
        ra = 100 * float(np.mean([r["correct"] for r in ref_w]))
        rr = float(np.mean([r["correct"] - lam * r.get("cost", r["cost_s"]) for r in ref_w]))
        se = 100 * math.sqrt(max(acc / 100 * (1 - acc / 100), 1e-4) / max(n_pol, 1)
                             + max(ra / 100 * (1 - ra / 100), 1e-4) / len(ref_w))
        lo, hi = acc - ra - CI_Z * se, acc - ra + CI_Z * se
        return bool(lo > 0 and rew > rr), (f"accuracy {acc:.1f} vs reference {ra:.1f} on {len(ref_w)} questions "
                                     f"(95% CI of the gap {lo:+.1f} to {hi:+.1f}), reward {rew:.3f} vs {rr:.3f}")

    def next_stage(self, reason: str) -> None:
        s = self.state
        if s["stage"] >= STAGES[-1]:
            return self.need_decision(reason + f"; stage {s['stage']} is the last stage", final=True)
        s["stage"] += 1
        s["stage_windows"], s["stage_best"], s["since_best"] = [], -1, 0
        s.pop("min_windows", None)
        s["last_decision"] = f"{reason}; moved to stage {s['stage']}"
        self._log_decision({"window": s["window"], "kind": "next_stage", "reason": reason, "stage": s["stage"]})

    def need_decision(self, reason: str, final: bool = False) -> None:
        s = self.state
        s["last_decision"] = f"{reason}; paused for a decision"
        self._log_decision({"window": s["window"], "kind": "pause", "reason": reason, "stage": s["stage"]})
        self.checkpoint()
        (self.run_dir / "pending_decision.json").write_text(json.dumps({"reason": reason, "stage": s["stage"],
                                                                         "window": s["window"]}))
        if callable(self.auto):
            action, rule = self.auto(reason, final, s["stage"])
            self._log_decision({"window": s["window"], "kind": "auto_decision", "action": action, "rule": rule,
                                "reason": reason, "stage": s["stage"]})
        else:
            action = self.auto if self.auto else self.wait_for_decision()
        (self.run_dir / "pending_decision.json").unlink(missing_ok=True)
        self.apply_decision(action, reason, final)

    def apply_decision(self, action: str, reason: str, final: bool) -> None:
        s = self.state
        if action == "stop" or (action == "next" and final and s["stage"] >= STAGES[-1]):
            s["done"] = True
            s["last_decision"] = f"{reason}; decision: stop"
        elif action == "next" and s["stage"] < STAGES[-1]:
            s["stage"] += 1
            s["stage_windows"], s["stage_best"], s["since_best"] = [], -1, 0
            s["last_decision"] = f"{reason}; decision: go to stage {s['stage']}"
        else:
            s["stage_windows"], s["stage_best"], s["since_best"] = [], -1, 0
            s["last_decision"] = f"{reason}; decision: repeat stage {s['stage']}"
        self._log_decision({"window": s["window"], "kind": "decision", "action": action, "stage": s["stage"]})

    def wait_for_decision(self, poll_s: float = 30) -> str:
        if self.stall_s > 0:        # waiting for a person is not a stall
            import faulthandler
            faulthandler.cancel_dump_traceback_later()
        if self.pause_hook:
            if callable(self.pause_hook):
                self.pause_hook()
            else:
                subprocess.run(self.pause_hook, shell=True, check=False)
        f = self.run_dir / "decision.json"
        while not f.exists():
            time.sleep(poll_s)
        action = json.loads(f.read_text()).get("action", "repeat")
        f.unlink()
        return action

    def _log_decision(self, d: dict) -> None:
        with open(self.run_dir / "decisions.jsonl", "a") as f:
            f.write(json.dumps({**d, "time": time.strftime("%Y-%m-%dT%H:%M:%S")}) + "\n")

    # -------------------------------------------------------------- checkpoints and the loop
    def _checkpoint_partial(self, qs: list, is_ref: list, n_retry: int, results: dict) -> Path:
        """Mid-window checkpoint (every checkpoint_every finished answers): the policy with every finished run
        applied, and the window's finished results (without their runs to observe, already applied). A restart
        resumes inside this window: the finished answers are kept, the rest (those in flight included) run again."""
        keep = {i: {k: v for k, v in r.items() if k != "obs"} for i, r in results.items()}
        self.state["partial"] = {"qs": qs, "is_ref": is_ref, "n_retry": n_retry, "results": keep}
        try:
            return self.checkpoint(tag=f"-p{len(results):03d}")
        finally:
            self.state.pop("partial", None)

    def checkpoint(self, tag: str = "") -> Path:
        import os
        import joblib
        p = self.run_dir / "checkpoints" / f"w{self.state['window']:04d}{tag}.joblib"
        with self._plock:
            blob = {"policy": self.policy, "state": self.state, "budget_seconds": self.env.budget.seconds,
                    "rng": self.rng.getstate()}
            for dest in (p, self.run_dir / "checkpoints" / "latest.joblib"):   # written whole, then renamed
                tmp = dest.with_suffix(".tmp")
                joblib.dump(blob, tmp)
                os.replace(tmp, dest)
        return p

    def restore(self, path: str | None = None) -> None:
        import joblib
        blob = joblib.load(path or self.run_dir / "checkpoints" / "latest.joblib")
        self.policy, self.state = blob["policy"], blob["state"]
        self.env.budget.seconds = blob["budget_seconds"]
        self.rng.setstate(blob["rng"])

    def run(self, max_windows: int | None = None) -> list[dict]:
        if (self.run_dir / "pending_decision.json").exists():       # restarted while paused (instance stopped)
            p = json.loads((self.run_dir / "pending_decision.json").read_text())
            if callable(self.auto):
                action, rule = self.auto(p["reason"], p["stage"] >= STAGES[-1], p["stage"])
                self._log_decision({"window": p.get("window"), "kind": "auto_decision", "action": action,
                                    "rule": rule, "reason": p["reason"], "stage": p["stage"]})
            else:
                action = self.auto or self.wait_for_decision()
            (self.run_dir / "pending_decision.json").unlink(missing_ok=True)
            self.apply_decision(action, p["reason"], final=p["stage"] >= STAGES[-1])
        n = 0
        while not self.state["done"] and (max_windows is None or n < max_windows):
            m = self.step_window()
            if m is None:
                self.state["last_decision"] = "stream finished"
                break
            n += 1
            if m.get("empty"):      # halted before any question finished (budget, drain): decided, nothing to print
                continue
            print(f"window {m['window']} stage {m['stage']}: accuracy {m['accuracy']} (always-deep "
                  f"{m['always_deep_accuracy']}), cost {m['cost_tokens']} tokens, {m['cost_s']} s wall, "
                  f"{m['h100_equiv_s']} H100-equiv s, escalation {m['escalation_share']}%, "
                  f"explore {m['explore_share']}%, ${m['budget_spent_usd']} | {self.state['last_decision']}",
                  flush=True)
        if self.stall_s > 0:        # finished or stopped: serving the monitor afterwards is not a stall
            import faulthandler
            faulthandler.cancel_dump_traceback_later()
        return self.state["history"]


def switch_stage(run_dir: str, policy_from: str, stage: int = THREE_WAY, stop_usd: float | None = None,
                 state_from: str | None = None) -> dict:
    """Moves a stopped learner to `stage` (2026-12-15: research's three-way chain, stage 5) with the policy of an
    earlier checkpoint (the stage-3 one) and the run's own state from the latest checkpoint (or state_from): window
    count, stream position, the always-deep reference, history, spend, so the logs and the stream go on where they
    stopped. The new stage starts fresh (no windows, no best); a partial window in state_from is dropped (its answers
    were never logged). stop_usd: the stage stops when the spend reaches it (state["budget_stop_usd"], applied
    on --resume under the run's own limit), leaving the rest of the limit for the final test. The latest checkpoint
    is kept as latest.joblib.before-switch; the switch is logged in decisions.jsonl."""
    import shutil
    import joblib
    cp = Path(run_dir) / "checkpoints"
    src = Path(state_from) if state_from else cp / "latest.joblib"
    blob, pol_blob = joblib.load(src), joblib.load(policy_from)
    old = blob["state"]
    if old.get("partial"):
        raise SystemExit(f"{src} is inside a window: switch from a window's own checkpoint (wNNNN.joblib)")
    st = dict(old)
    st.update(stage=stage, stage_windows=[], stage_best=-1, since_best=0, done=False)
    st.pop("min_windows", None)
    if stop_usd is not None:
        st["budget_stop_usd"] = float(stop_usd)
    reason = (f"switched to stage {stage} after window {st['window']} (stage {old['stage']}), policy from "
              f"{Path(policy_from).name} (its window {pol_blob['state']['window']}), state from {src.name}"
              + (f", stops at ${stop_usd:.2f}" if stop_usd is not None else ""))
    st["last_decision"] = reason
    shutil.copy2(cp / "latest.joblib", cp / "latest.joblib.before-switch")
    new = {**blob, "policy": pol_blob["policy"], "state": st}
    tmp = cp / "latest.tmp"
    joblib.dump(new, tmp)
    __import__("os").replace(tmp, cp / "latest.joblib")
    with open(Path(run_dir) / "decisions.jsonl", "a") as f:
        f.write(json.dumps({"window": st["window"], "kind": "switch_stage", "stage": stage, "from_stage": old["stage"],
                            "policy_from": Path(policy_from).name, "state_from": src.name, "stop_usd": stop_usd,
                            "reason": reason, "time": time.strftime("%Y-%m-%dT%H:%M:%S")}) + "\n")
    (Path(run_dir) / "pending_decision.json").unlink(missing_ok=True)
    return {"reason": reason, "window": st["window"], "pos": st["pos"], "stage": stage,
            "observed_runs": {r: len(new["policy"].data[r]) for r in new["policy"].routes}}


def replay_stage_best(windows: list[dict]) -> tuple[float, int]:
    """(stage_best, since_best) as decide() leaves them after these windows of one stage: from MIN_WINDOWS on, the
    running accuracy (last RUNNING windows) sets a new best when it beats the old by LEVEL, else since_best counts."""
    best, since = -1.0, 0
    for k in range(MIN_WINDOWS, len(windows) + 1):
        acc = float(np.mean([m["accuracy"] for m in windows[:k][-RUNNING:]]))
        if acc > best + LEVEL:
            best, since = acc, 0
        else:
            since += 1
    return best, since


def invalidate(run_dir: str, error_prefix: str, policy_check: bool = True) -> dict:
    """Marks the failed runs whose error starts with error_prefix invalid after the fact (2026-12-13: the 37 code runs
    of windows 1 and 2 that failed with KeyError: 'tests', before GradeError existed), with the learner stopped:
    runs.jsonl lines get invalid True; in the latest checkpoint the failed reference runs leave state["ref"] and every
    finished window's stats are recomputed without them (stage 1: one run per question, so a window's policy runs are
    its runs minus its reference runs); metrics.jsonl gets the recomputed windows; the stage's running best and windows
    since it are replayed from them (replay_stage_best); the heads are refit (failed runs were never observed, so their data is unchanged). Originals are kept as
    *.before-invalidate. Idempotent: runs already invalid are skipped. Returns a summary."""
    import os
    import shutil
    import joblib
    rd = Path(run_dir)
    runs = [json.loads(l) for l in open(rd / "runs.jsonl") if l.strip()]
    hit = [r for r in runs if r.get("failed") and str(r.get("error", "")).startswith(error_prefix)
           and not r.get("invalid")]
    if not hit:
        return {"invalidated": 0}
    ck = rd / "checkpoints" / "latest.joblib"
    for f in (rd / "runs.jsonl", rd / "metrics.jsonl", ck):
        b = f.with_name(f.name + ".before-invalidate")
        if not b.exists():
            shutil.copy2(f, b)
    blob = joblib.load(ck)
    st, pol = blob["state"], blob["policy"]
    if any(h["stage"] >= 2 for h in st["history"] if h["window"] in {r["window"] for r in hit}):
        raise ValueError("invalidate recomputes stage-1 windows only")
    # failed reference runs: failed_run's signature (wrong, 0 cost, 0 tokens) at the same window and wall seconds,
    # each paired with one failed deep run (reference runs are deep); entries since 2026-12-13 carry their id
    pool = sorted(hit, key=lambda r: r["route"] != "deep")
    keep_ref, ref_hit, used = [], [], set()
    for e in st["ref"]:
        m = None
        if not e["correct"] and e["cost_tokens"] == 0 and e["cost"] == 0:
            m = next((k for k, r in enumerate(pool) if k not in used and r["window"] == e["window"]
                      and (r["id"] == e["id"] if "id" in e else r["wall_seconds"] == e["cost_s"])), None)
        if m is None:
            keep_ref.append(e)
        else:
            used.add(m)
            ref_hit.append(e)
    st["ref"] = keep_ref
    pol_hit = [r for k, r in enumerate(pool) if k not in used]
    for r in hit:
        r["invalid"] = True
    rate = float(blob.get("rate") or (hit[0]["serial_cost_usd"] / hit[0]["wall_seconds"] * 3600
                                      if hit[0]["wall_seconds"] else 1.861))
    out_m, n_rm = [], {}
    for m in st["history"]:
        w = m["window"]
        k = [r for r in pol_hit if r["window"] == w]
        n_old, n_new = m["n_policy"], m["n_policy"] - len(k)
        n_rm[w] = {"policy": len(k), "reference": sum(1 for e in ref_hit if e["window"] == w)}
        if k or n_rm[w]["reference"]:
            # invalid runs were wrong with reward 0, cost 0 and tokens 0: only wall seconds and picks change
            m["accuracy"] = round(m["accuracy"] * n_old / n_new, 2)
            m["reward"] = round(m["reward"] * n_old / n_new, 4)
            for f in ("cost_tokens", "h100_equiv_s"):
                m[f] = round(m[f] * n_old / n_new, 2)
            m["cost_s"] = m["wall_seconds"] = round((m["cost_s"] * n_old - sum(r["wall_seconds"] for r in k)) / n_new, 2)
            m["serial_cost_usd"] = round(m["cost_s"] / 3600 * rate, 6)
            m["serial_cost_usd_window"] = round(m["cost_s"] * n_new / 3600 * rate, 4)
            for r in m["pick_share"]:
                c = m["pick_share"][r] * n_old / 100 - sum(1 for x in k if x["route"] == r)
                m["pick_share"][r] = round(100 * c / n_new, 1)
            m["explore_share"] = round(min(100.0, m["explore_share"] * n_old / n_new), 1)   # upper bound: not logged
            m["n_policy"], m["invalid"] = n_new, len(k) + n_rm[w]["reference"]
        ref_w = [e for e in st["ref"] if e["window"] <= w]
        if ref_w and m.get("always_deep_kind") == "reference slice":
            m["always_deep_accuracy"] = round(100 * float(np.mean([e["correct"] for e in ref_w])), 2)
            m["always_deep_cost_s"] = round(float(np.mean([e["cost_s"] for e in ref_w])), 2)
            m["always_deep_cost_tokens"] = round(float(np.mean([e["cost_tokens"] for e in ref_w])), 1)
            m["always_deep_h100_equiv_s"] = round(float(np.mean([e["h100_equiv_s"] for e in ref_w])), 2)
            m["always_deep_serial_cost_usd"] = round(m["always_deep_cost_s"] / 3600 * rate, 6)
            m["gap_to_deep"] = round(m["accuracy"] - m["always_deep_accuracy"], 2)
        out_m.append(m)
    sw = {m["window"] for m in st["stage_windows"]}
    st["stage_windows"] = [m for m in st["history"] if m["window"] in sw]
    st["stage_best"], st["since_best"] = replay_stage_best(st["stage_windows"])
    pol.fit()
    blob["policy"], blob["state"] = pol, st
    tmp = ck.with_suffix(".tmp")
    joblib.dump(blob, tmp)
    os.replace(tmp, ck)
    with open(rd / "runs.jsonl.tmp", "w") as f:
        for r in runs:
            f.write(json.dumps(r, default=str) + "\n")
    os.replace(rd / "runs.jsonl.tmp", rd / "runs.jsonl")
    old = [json.loads(l) for l in open(rd / "metrics.jsonl") if l.strip()]
    by_w = {m["window"]: m for m in out_m}
    with open(rd / "metrics.jsonl.tmp", "w") as f:
        for m in old:
            f.write(json.dumps({**m, **{k: v for k, v in by_w.get(m["window"], {}).items()
                                       if k != "last_decision"}}) + "\n")
    os.replace(rd / "metrics.jsonl.tmp", rd / "metrics.jsonl")
    left = sum(1 for e in st["ref"] if not e["correct"] and e["cost_tokens"] == 0 and e["cost"] == 0)
    return {"invalidated": len(hit), "reference": len(ref_hit), "policy": len(pol_hit),
            "failed_reference_left": left,
            "by_window": n_rm, "observed_runs": {r: len(pol.data[r]) for r in pol.routes}}


def auto_rules(reason: str, final: bool, stage: int) -> tuple[str, str]:
    """--auto-decide rules (2026-12-12, the unattended live run): answers the learner's own pauses with its own
    rules. The budget limit stops the run (the only stop). A stage that kept losing accuracy is left for the next
    stage (stage 4, the last: repeated). The end of stage 4 repeats it, so learning goes on until the budget or the
    stream ends. Anything else (a drain, nothing to run) repeats the stage. Returns (action, rule)."""
    r = reason.lower()
    if "budget" in r:
        return "stop", "budget limit: the only stop"
    if "accuracy fell" in r:
        return (("next", "stage kept losing accuracy: stopped, on to the next stage") if stage < STAGES[-1]
                else ("repeat", f"stage {stage} kept losing accuracy: no later stage, repeated"))
    if "last stage" in r:
        return "repeat", (f"stage {stage} beat always-deep or levelled off: repeated until the budget or the "
                          "stream ends")
    return "repeat", "no rule applies (drain or nothing to run): the stage repeats"


# ------------------------------------------------------------------ offline start
def offline_policy(env: dict, X: dict, ids: list[str], lam: float | None = None, seed: int = 0,
                   cost_unit: str = "tokens", token_w: float = TOKEN_W) -> Policy:
    """The offline policy: every saved (id, route) run on ids (chain_env's train ids) observed, then fit. Each run's
    cost is relabelled in cost_unit (tokens: tokens_out + token_w * tokens_in from chain_env's token counts; seconds:
    cost_s). lam: per unit, default lam_for(cost_unit)."""
    pol = Policy(env["routes"], lam=lam_for(cost_unit, lam), seed=seed, cost_unit=cost_unit)
    rows = env["runs"].to_dict("index")
    from flotilla.rl.env import _clean
    for i in ids:
        for r in env["routes"]:
            rec = with_costs({k: _clean(v) for k, v in rows[(i, r)].items()}, cost_unit, token_w)
            if rec.get("has_run") and rec.get("correct") is not None:
                pol.observe(np.asarray(X[i]), r, rec)
    pol.fit()
    return pol


class Embedder:
    """bge-small loaded once: rows -> (n, 384) L2-normalised CLS vectors, as route_picker.embed_texts."""

    def __init__(self, encoder: str | None = None, max_len: int = 512):
        import torch
        from transformers import AutoModel, AutoTokenizer
        from flotilla.routers import route_picker as rp
        self.torch, self.max_len = torch, max_len
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.tok = AutoTokenizer.from_pretrained(encoder or rp.ENCODER)
        self.model = AutoModel.from_pretrained(encoder or rp.ENCODER).to(self.dev).eval()

    def __call__(self, rows: list[dict]) -> np.ndarray:
        with self.torch.no_grad():
            enc = self.tok([r["question"] for r in rows], truncation=True, max_length=self.max_len, padding=True,
                           return_tensors="pt").to(self.dev)
            cls = self.model(**enc).last_hidden_state[:, 0]
            return self.torch.nn.functional.normalize(cls, dim=-1).float().cpu().numpy()


def embeddings_for(out_dir: str, ids: list[str], texts: dict) -> dict:
    """bge-small embeddings for ids, from the race's cache in out_dir/embeddings, else computed (and cached)."""
    from flotilla.routers import route_picker as rp
    oc = overlap_check()
    cache = oc._emb_cache(out_dir, ids, rp.ENCODER)
    if cache.exists():
        return dict(zip(ids, np.load(cache)))
    E = rp.embed_texts([texts[i] for i in ids])
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.save(cache, E)
    return dict(zip(ids, E))


def dry_run(out_dir: str, run_dir: str, window: int = 50, ref_frac: float = REF_FRAC, lam: float | None = None,
            budget_usd: float = 167.45, usd_per_gpu_hour: float = 1.861, seed: int = 20261212, env: dict | None = None,
            X: dict | None = None, max_windows: int | None = None, passes: int = 1, cost_unit: str = "tokens",
            token_w: float = TOKEN_W, concurrency: int = 1, refit_every: int | None = None, **paths) -> list[dict]:
    """The whole loop on the saved runs: offline policy from chain_env's train ids, then the other questions
    replayed as a live stream (shuffled; passes > 1 replays them again) through the stages, decisions answered
    "next" without waiting. Reward cost in cost_unit (lam default lam_for(cost_unit)); budget in summed seconds."""
    oc = overlap_check()
    env = env or oc.chain_env(out_dir, sympy=False, **paths)
    if X is None:
        d = oc.router_data(out_dir, **{k: v for k, v in paths.items() if k != "traces"})
        X = embeddings_for(out_dir, d["ids"], d["texts"])
    train = set(env["train_ids"])
    base = [i for i in env["ids"] if i not in train]
    stream_ids = []
    for k in range(passes):          # passes > 1 replays the same questions again, reshuffled, to reach every stage
        b = list(base)
        random.Random(seed + k).shuffle(b)
        stream_ids += b
    tt = env["task_type"]
    n_base = len(base)
    stream = [{"id": i, "task_type": tt[i], "pass": k // n_base + 1} for k, i in enumerate(stream_ids)]
    pol = offline_policy(env, X, env["train_ids"], lam=lam, seed=seed, cost_unit=cost_unit, token_w=token_w)
    budget = Budget(budget_usd, usd_per_gpu_hour)
    lr = Learner(pol, ReplayEnv(env, budget, cost_unit, token_w), stream, X, run_dir, window=window, ref_frac=ref_frac,
                 auto_decision="next", seed=seed, concurrency=concurrency, refit_every=refit_every)
    print(f"dry run: offline policy on {len(train)} train questions, {len(stream)} replayed as live in windows of "
          f"{window}" + (f" ({passes} passes; passes 2+ are seen questions)" if passes > 1 else ""), flush=True)
    hist = lr.run(max_windows)
    summary = pass_summary(hist)
    (Path(run_dir) / "passes.json").write_text(json.dumps(summary, indent=1))
    for p in summary:
        print(f"pass {p['pass']}{' (seen questions)' if p['seen_questions'] else ''}: windows {p['windows']}, "
              f"stages {p['stages']}, accuracy {p['accuracy']}, always-deep same questions "
              f"{p['always_deep_same_questions']}, cost {p['cost_s']} s, escalation {p['escalation_share']}%",
              flush=True)
    return hist


def pass_summary(hist: list[dict]) -> list[dict]:
    """Per pass of a dry run (a window counts toward the highest pass it holds): accuracy, always-deep on the same
    questions, cost and escalation, weighted by questions. Passes 2+ replay questions the policy has seen."""
    out = []
    for p in sorted({m.get("pass", 1) for m in hist}):
        w = [m for m in hist if m.get("pass", 1) == p]
        n = sum(m["n_policy"] for m in w) or 1
        avg = lambda k: round(sum((m.get(k) or 0) * m["n_policy"] for m in w) / n, 2)
        out.append({"pass": p, "seen_questions": p > 1, "windows": len(w), "stages": sorted({m["stage"] for m in w}),
                    "accuracy": avg("accuracy"), "always_deep_same_questions": avg("always_deep_same_questions"),
                    "cost_s": avg("cost_s"), "cost_tokens": avg("cost_tokens"), "h100_equiv_s": avg("h100_equiv_s"),
                    "escalation_share": avg("escalation_share")})
    return out


def tag_live_rows(pol: Policy, runs: list[dict]) -> dict:
    """A policy pickled before 2026-12-13 has no live flag on its rows: the last rows of each route are the valid live
    runs (observed after the offline policy's), matched by (correct, cost) to runs.jsonl for their task type; the flip
    rows observed with them are the last ones, matched by embedding. Returns per-route counts; raises when the counts
    or values do not match."""
    from collections import Counter
    valid = [r for r in runs if not r.get("invalid") and not r.get("failed") and r.get("correct") is not None]
    by_route = {}
    for r in valid:
        by_route.setdefault(r["route"], []).append(r)
    rep, emb_task = {}, {}
    for route in pol.routes:
        d = [Policy._row(t, 5) for t in pol.data[route]]
        lv = by_route.get(route, [])
        n_off = len(d) - len(lv)
        if n_off < 0:
            raise ValueError(f"{route}: {len(lv)} live runs but {len(d)} rows")
        pool = Counter((bool(r["correct"]), round(float(r.get("cost", r.get("cost_tokens", 0.0))), 2)) for r in lv)
        tasks = {}
        for r in lv:
            tasks.setdefault((bool(r["correct"]), round(float(r.get("cost", r.get("cost_tokens", 0.0))), 2)),
                             []).append(r["task_type"])
        new = []
        for k, t in enumerate(d):
            if k < n_off:
                new.append((t[0], t[1], t[2], False, None))
                continue
            key = (bool(t[1]), round(float(t[2]), 2))
            if not pool.get(key):
                raise ValueError(f"{route}: live row {k} (correct {t[1]}, cost {t[2]}) not in runs.jsonl")
            pool[key] -= 1
            task = tasks[key].pop()
            new.append((t[0], t[1], t[2], True, task))
            emb_task[np.asarray(t[0], np.float32).tobytes()] = task
        pol.data[route] = new
        rep[route] = {"offline": n_off, "live": len(lv)}
    n_live = sum(v["live"] for v in rep.values())
    fd = [Policy._row(t, 5) for t in pol.flip_data]
    dim = len(next(iter(pol.data[pol.routes[0]]))[0])
    out = []
    for k, t in enumerate(fd):
        if k < len(fd) - n_live:
            out.append((t[0], t[1], False, None, pol.routes[int(np.argmax(t[0][-len(pol.routes):]))]))
            continue
        task = emb_task.get(np.asarray(t[0][:dim], np.float32).tobytes())
        if task is None:
            raise ValueError(f"flip row {k}: no live step-1 row with its embedding")
        out.append((t[0], t[1], True, task, pol.routes[int(np.argmax(t[0][-len(pol.routes):]))]))
    pol.flip_data = out
    rep["flip"] = {"offline": len(fd) - n_live, "live": n_live}
    return rep


def calibration_table(pol: Policy, oob: bool = True) -> dict:
    """{route: {task: [n, mean predicted P(right) %, actual %]}} over the live rows (oob: each row predicted only by
    the copies that did not draw it), with the policy's calibration applied when it is on."""
    out = {}
    for r in pol.routes:
        rows = [(k, Policy._row(t, 5)) for k, t in enumerate(pol.data[r])]
        live = [(k, t) for k, t in rows if t[3]]
        if not live:
            continue
        X = np.stack([t[0] for _, t in live])
        p = pol.p[r].oob_mean(X, np.array([k for k, _ in live])) if oob else pol.p[r].all(X).mean(0)
        tasks = [t[4] for _, t in live]
        p = np.array([pol._adj(pi, r, ti) for pi, ti in zip(p, tasks)])
        for t in sorted(set(map(str, tasks))):
            m = np.array([str(x) == t for x in tasks])
            out.setdefault(r, {})[t] = [int(m.sum()), round(100 * float(p[m].mean()), 1),
                                        round(100 * float(np.mean([live[i][1][1] for i in np.where(m)[0]])), 1)]
    return out


def recalibrate(run_dir: str, checkpoint: str | None = None, min_windows: int = 3) -> dict:
    """2026-12-13, a change of plan after stage 1's first 4 windows trailed always-deep: with the learner
    stopped at a window boundary, the latest checkpoint's policy gets live flags on its rows (tag_live_rows), live
    weighting and calibration on, and a refit; stage 1 restarts its gate on the corrected policy (a move to stage 2 at
    that boundary is undone): no stage decision for min_windows windows, the reference since the next window drawn
    stratified by task type. Originals kept as *.before-calibrate. Returns the calibration before and after."""
    import os
    import shutil
    import joblib
    rd = Path(run_dir)
    ck = Path(checkpoint) if checkpoint else rd / "checkpoints" / "latest.joblib"
    for f in (ck, rd / "metrics.jsonl", rd / "decisions.jsonl"):
        b = f.with_name(f.name + ".before-calibrate")
        if f.exists() and not b.exists():
            shutil.copy2(f, b)
    blob = joblib.load(ck)
    st, pol = blob["state"], blob["policy"]
    if st.get("partial"):
        raise ValueError("the checkpoint is inside a window: recalibrate at a window boundary")
    runs = [json.loads(l) for l in open(rd / "runs.jsonl") if l.strip()]
    tags = tag_live_rows(pol, runs)
    before = calibration_table(pol, oob=False)
    pol.live_weighting, pol.calibrate = True, True
    pol.fit()
    after = calibration_table(pol)
    moved = st["stage"] != 1
    if moved:
        if st["stage"] != 2 or any(h["stage"] >= 2 for h in st["history"]):
            raise ValueError(f"stage {st['stage']} with stage-2+ windows: not a fresh move to undo")
        st["stage"] = 1
    st["stage_windows"], st["stage_best"], st["since_best"] = [], -1, 0
    st["min_windows"], st["ref_from_window"], st["ref_stratified"] = min_windows, st["window"] + 1, True
    reason = ("2026-12-13: stage 1 restarted on the corrected policy (live weighting and per route x task "
              f"calibration), at least {min_windows} windows, stratified reference from window {st['window'] + 1}"
              + ("; the move to stage 2 at this boundary undone" if moved else ""))
    st["last_decision"] = reason
    with open(rd / "decisions.jsonl", "a") as f:
        f.write(json.dumps({"window": st["window"], "kind": "recalibrate", "reason": reason, "stage": 1}) + "\n")
    for dest in (rd / "checkpoints" / f"w{st['window']:04d}-calibrated.joblib", rd / "checkpoints" / "latest.joblib"):
        tmp = dest.with_suffix(".tmp")
        joblib.dump(blob, tmp)
        os.replace(tmp, dest)
    return {"rows": tags, "undid_stage_2": moved, "before": before, "after_oob": after,
            "offsets": {"p": pol.cal, "flip": pol.flip_cal}}


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("dry-run", "live"):
        p = sub.add_parser(name)
        p.add_argument("--dir", required=True, help="DIR: router_train_7.parquet, forced_api_*.jsonl, embeddings/")
        p.add_argument("--run-dir", required=True)
        p.add_argument("--window", type=int, default=50 if name == "dry-run" else 100)
        p.add_argument("--ref-frac", type=float, default=REF_FRAC, help="stage 1's always-deep reference slice")
        p.add_argument("--cost-unit", choices=("tokens", "seconds"), default="tokens",
                       help="the reward's cost: tokens_out + W * tokens_in per run (GPU-independent) or wall seconds")
        p.add_argument("--token-w", type=float, default=TOKEN_W, help="W, the tokens_in weight in the token cost")
        p.add_argument("--lam", type=float, default=None,
                       help=f"cost weight per unit; default {LAM_TOKENS:g} per token, {LAM:g} per second")
        p.add_argument("--concurrency", type=int, default=8,
                       help="questions in flight at once (match vLLM's max-num-seqs); 1: one at a time, as before")
        p.add_argument("--refit-every", type=int, default=None,
                       help="observe and refit after every N finished questions (default: --concurrency when > 1, "
                            "else only at the window's end)")
        p.add_argument("--budget-usd", type=float, default=167.45, help="US$197 credit minus the 15%% held back")
        p.add_argument("--usd-per-gpu-hour", type=float, default=1.861, help="g6e.xlarge on-demand, us-east-1")
        if name == "dry-run":
            p.add_argument("--passes", type=int, default=1)
        p.add_argument("--serve", action="store_true", help="serve /metrics.json on 9100 and the monitor on 8080")
        for k in ("pool", "router-table", "forced500", "traces"):
            p.add_argument(f"--{k}")
        if name == "live":
            p.add_argument("--stream", required=True, help="rl stream parquet (flotilla.rl.dataset build)")
            p.add_argument("--api", required=True)
            p.add_argument("--pause-cmd", default="make -C ~/flotilla-deploy pause")
            p.add_argument("--spend-ledger", default="/data/rl/spend.json",
                           help="flotilla.rl.spend ledger the instance ticks: the budget is uptime x price + disk")
            p.add_argument("--disk-gb", type=float, default=150)
            p.add_argument("--resume", action="store_true")
            p.add_argument("--timeout-s", type=float, default=7200, help="client timeout per route run (2 h)")
            p.add_argument("--checkpoint-every", type=int, default=25,
                           help="checkpoint every N finished answers inside a window; a restart resumes there")
            p.add_argument("--stall-s", type=float, default=10800,
                           help="no question started or finished for this long: dump every thread's stack and exit 1 "
                                "(systemd restarts from the checkpoint); 0: off; keep above --timeout-s")
            p.add_argument("--auto-decide", choices=("rules",), default=None,
                           help="answer the learner's pauses with auto_rules instead of waiting for decision.json")
    rc = sub.add_parser("recalibrate", help="live weighting + calibration, stage 1 gate restart (learner stopped)")
    rc.add_argument("--run-dir", required=True)
    rc.add_argument("--checkpoint", default=None)
    rc.add_argument("--min-windows", type=int, default=3)
    sw = sub.add_parser("switch-stage", help="move a stopped learner to a stage with an earlier checkpoint's policy")
    sw.add_argument("--run-dir", required=True)
    sw.add_argument("--policy-from", required=True, help="checkpoint whose policy the stage starts from")
    sw.add_argument("--stage", type=int, default=THREE_WAY)
    sw.add_argument("--stop-usd", type=float, default=None, help="stop the stage at this spend")
    sw.add_argument("--state-from", default=None, help="checkpoint with the run's state (default: latest)")
    iv = sub.add_parser("invalidate", help="mark failed runs invalid after the fact (learner stopped)")
    iv.add_argument("--run-dir", required=True)
    iv.add_argument("--error", required=True, help="error prefix, e.g. \"KeyError: 'tests'\"")
    a = ap.parse_args()
    if a.cmd == "recalibrate":
        print(json.dumps(recalibrate(a.run_dir, a.checkpoint, a.min_windows), indent=1, default=str))
        return
    if a.cmd == "switch-stage":
        print(json.dumps(switch_stage(a.run_dir, a.policy_from, a.stage, a.stop_usd, a.state_from), indent=1))
        return
    if a.cmd == "invalidate":
        print(json.dumps(invalidate(a.run_dir, a.error), indent=1))
        return
    paths = {k: getattr(a, k.replace("-", "_")) for k in ("pool", "router-table", "forced500", "traces")}
    paths = {k.replace("-", "_"): v for k, v in paths.items() if v}
    if a.serve:
        from flotilla.rl import metrics
        metrics.serve_background(a.run_dir)
    if a.cmd == "dry-run":
        dry_run(a.dir, a.run_dir, a.window, a.ref_frac, a.lam, a.budget_usd, a.usd_per_gpu_hour, passes=a.passes,
                cost_unit=a.cost_unit, token_w=a.token_w, concurrency=a.concurrency, refit_every=a.refit_every,
                **paths)
    else:
        import pyarrow.parquet as pq
        from flotilla.routers import route_picker as rp
        oc = overlap_check()
        env = oc.chain_env(a.dir, sympy=False, **paths)
        d = oc.router_data(a.dir, **{k: v for k, v in paths.items() if k != "traces"})
        X = embeddings_for(a.dir, d["ids"], d["texts"])
        stream = pq.read_table(a.stream).to_pylist()
        rp.gpqa_check(__import__("pandas").DataFrame(stream))
        pol = offline_policy(env, X, env["train_ids"], lam=a.lam, cost_unit=a.cost_unit, token_w=a.token_w)
        from flotilla.rl.spend import Ledger
        budget = Budget(a.budget_usd, a.usd_per_gpu_hour, ledger=Ledger(a.spend_ledger, a.usd_per_gpu_hour, a.disk_gb))
        emb = Embedder()
        lr = Learner(pol, LiveEnv(a.api, env["routes"], budget, timeout_s=a.timeout_s, cost_unit=a.cost_unit,
                                  token_w=a.token_w, tests_by_id={r["id"]: r["tests"] for r in stream
                                                                  if r.get("tests")}), stream,
                     emb, a.run_dir, window=a.window, concurrency=a.concurrency, refit_every=a.refit_every,
                     ref_frac=a.ref_frac, pause_hook=a.pause_cmd, checkpoint_every=a.checkpoint_every,
                     stall_s=a.stall_s, log_props=True,
                     auto_decision=auto_rules if a.auto_decide == "rules" else None)
        if a.resume:
            lr.restore()
            if lr.state.get("budget_stop_usd") is not None:     # the stage's own stop, under the run's limit
                budget.limit_usd = min(budget.limit_usd, float(lr.state["budget_stop_usd"]))
        lr.run()
    if a.serve:
        print("serving the monitor on :8080 and /metrics.json on :9100; Ctrl-C to stop", flush=True)
        while True:
            time.sleep(3600)


if __name__ == "__main__":
    main()
