"""The live chain learner (2026-12-12). Started from the offline policy (heads fit on chain_env's train ids), then
updated online after every window of questions.

Stages (what the policy may do):
  1  single pick: step 1 only.
  2  chains of two from a fixed start: deep, then escalate to vote (first window: when P(right) < 0.7; then by the
     sampled gain).
  3  learned chains of two: step 1 learned, step 2 may escalate to any other route.
  4  stage 3 plus an agreement check: after an escalation, the two answers are compared; if they disagree and
     neither was vote, vote breaks the tie.
Move to the next stage as soon as the running window (last RUNNING windows of this stage) beats always-deep (accuracy
above the reference's by more than BEATS_Z standard errors, and reward above it), or when accuracy levels off (the running accuracy has not beaten the
stage's best by LEVEL points for PATIENCE windows). Stop the stage when accuracy fell in each of the last DROP windows. Every move and stop is logged
with its reason; a stop, the end of stage 4 and the budget limit are decisions for the user: the learner
checkpoints, writes pending_decision.json, calls the pause hook and waits for decision.json
({"action": "next" | "repeat" | "stop"}).

A slice of every window (ref_frac) is answered by deep alone: the live always-deep reference, pooled over every
window so far (deep does not change with the policy, so pooling only shrinks its noise).

    python -m flotilla.rl.learner dry-run --dir $DIR --run-dir runs/rl-dry --serve
    python -m flotilla.rl.learner live --dir $DIR --stream rl_stream_5000.parquet --api http://localhost:8000 \
        --run-dir /data/rl --budget-usd 167.45 --usd-per-gpu-hour 0.98 --pause-cmd "make -C ~/flotilla-deploy pause"
"""
import argparse
import json
import math
import random
import subprocess
import time
from pathlib import Path

import numpy as np

from flotilla.rl.env import Budget, LiveEnv, ReplayEnv, overlap_check
from flotilla.rl.policy import INIT_THRESHOLD, LAM, Policy

RUNNING = 3
LEVEL = 0.5      # accuracy points: a running accuracy this much above the stage's best counts as progress
PATIENCE = 3     # windows without progress: the stage has levelled off
DROP = 3
MIN_WINDOWS = 2
BEATS_Z = 1.64   # "beats always-deep" needs the accuracy gap above 1.64 standard errors (one-sided 95%)
STAGES = (1, 2, 3, 4)
RUN_FIELDS = ["id", "route", "source", "task_type", "tokens_in", "tokens_out", "model_calls", "calls", "tool_calls",
              "hit_length", "wall_seconds", "correct", "verifier_verdict", "verifier_attempts"]


class Learner:
    def __init__(self, policy: Policy, env, stream: list[dict], embed, run_dir: str, window: int = 100,
                 ref_frac: float = 0.1, pause_hook=None, auto_decision: str | None = None, seed: int = 0):
        """stream: question rows in order; embed: {id: vector} or a function rows -> (n, d); pause_hook: a shell
        command or a callable (None: no-op); auto_decision: answer decisions without waiting (dry run)."""
        self.policy, self.env, self.stream, self.embed = policy, env, stream, embed
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        (self.run_dir / "checkpoints").mkdir(exist_ok=True)
        self.window, self.ref_frac, self.pause_hook, self.auto = window, ref_frac, pause_hook, auto_decision
        self.rng = random.Random(seed)
        self.state = {"pos": 0, "window": 0, "stage": 1, "stage_windows": [], "history": [], "done": False,
                      "ref": [], "questions_done": 0, "last_decision": "started from the offline policy"}

    # -------------------------------------------------------------- one question
    def _x(self, q: dict) -> np.ndarray:
        if callable(self.embed):
            return np.asarray(self.embed([q]))[0]
        return np.asarray(self.embed[q["id"]])

    def _run(self, q: dict, route: str, log: list) -> dict:
        rec = self.env.run(q, route)
        log.append({"id": q["id"], "route": route, "source": q.get("source"), "task_type": q.get("task_type"),
                    "final_answer": rec.get("answer"), "wall_seconds": rec.get("cost_s"),
                    "cost_usd": round(float(rec.get("cost_s") or 0) / 3600 * self.env.budget.rate, 6),
                    **{k: rec.get(k) for k in RUN_FIELDS if k in rec and k not in ("id", "route")},
                    "stage": self.state["stage"], "window": self.state["window"]})
        return rec

    def answer(self, q: dict, log: list) -> dict:
        """The current stage's chain on one question. Returns the outcome row for the window."""
        st, x, pol = self.state["stage"], self._x(q), self.policy
        allowed = [r for r in pol.routes if self.env.has(q["id"], r)] or pol.routes
        first_window = not any(h["stage"] == st for h in self.state["history"])
        if st == 2:
            a, explored = ("deep" if "deep" in allowed else allowed[0]), False
        else:
            a, explored = pol.pick(x, allowed)
        ra = self._run(q, a, log)
        pol.observe(x, a, ra)
        out = {"id": q["id"], "step1": a, "step2": "stop", "final": a, "explored": explored,
               "correct": ra["correct"], "cost_s": float(ra.get("cost_s") or 0)}
        if st == 1:
            return out
        targets = ["vote"] if st == 2 else [r for r in allowed if r != a]
        targets = [t for t in targets if t in allowed and t != a]
        if not targets:
            return out
        b, pr = pol.escalate(x, a, ra, targets, threshold=INIT_THRESHOLD if st == 2 and first_window else None)
        out["p_right"] = pr
        if b == "stop":
            return out
        rb = self._run(q, b, log)
        pol.observe(x, b, rb)
        out.update(step2=b, final=b, correct=rb["correct"], cost_s=out["cost_s"] + float(rb.get("cost_s") or 0))
        if st == 4 and "vote" not in (a, b) and "vote" in allowed:
            oc = overlap_check()
            agree = oc.answers_agree(q["task_type"], ra.get("norm_answer"), rb.get("norm_answer"), sympy=False)
            out["agree"] = agree
            if not agree:
                rv = self._run(q, "vote", log)
                pol.observe(x, "vote", rv)
                out.update(final="vote", correct=rv["correct"], cost_s=out["cost_s"] + float(rv.get("cost_s") or 0))
        return out

    # -------------------------------------------------------------- one window
    def step_window(self) -> dict | None:
        s = self.state
        qs = self.stream[s["pos"]: s["pos"] + self.window]
        if not qs:
            return None
        s["pos"] += len(qs)
        s["window"] += 1
        n_ref = max(1, round(self.ref_frac * len(qs))) if self.ref_frac > 0 else 0
        ref_idx = set(self.rng.sample(range(len(qs)), min(n_ref, len(qs))))
        log, outs = [], []
        for i, q in enumerate(qs):
            if i in ref_idx and self.env.has(q["id"], "deep"):
                r = self._run(q, "deep", log)
                s["ref"].append({"window": s["window"], "correct": bool(r["correct"]),
                                 "cost_s": float(r.get("cost_s") or 0)})
                self.policy.observe(self._x(q), "deep", r)
            else:
                outs.append(self.answer(q, log))
        s["questions_done"] += len(qs)
        self.policy.fit()
        with open(self.run_dir / "runs.jsonl", "a") as f:
            for r in log:
                f.write(json.dumps(r, default=str) + "\n")
        m = self.metrics(outs)
        s["history"].append(m)
        s["stage_windows"].append(m)
        self.decide()
        m["last_decision"] = s["last_decision"]
        with open(self.run_dir / "metrics.jsonl", "a") as f:
            f.write(json.dumps(m) + "\n")
        self.checkpoint()
        return m

    def metrics(self, outs: list[dict]) -> dict:
        s, pol = self.state, self.policy
        n = len(outs) or 1
        ref_w = s["ref"]   # always-deep does not change with the policy: pool every reference question
        ref_acc = 100 * np.mean([r["correct"] for r in ref_w]) if ref_w else None
        ref_cost = float(np.mean([r["cost_s"] for r in ref_w])) if ref_w else None
        acc = 100 * sum(o["correct"] for o in outs) / n
        cost = sum(o["cost_s"] for o in outs) / n
        b = self.env.budget
        return {"window": s["window"], "stage": s["stage"], "accuracy": round(acc, 2),
                "always_deep_accuracy": None if ref_acc is None else round(float(ref_acc), 2),
                "always_deep_cost_s": None if ref_cost is None else round(ref_cost, 2),
                "gap_to_deep": None if ref_acc is None else round(acc - float(ref_acc), 2),
                "cost_s": round(cost, 2),
                "reward": round(sum(o["correct"] - pol.lam * o["cost_s"] for o in outs) / n, 4),
                "pick_share": {r: round(100 * sum(o["step1"] == r for o in outs) / n, 1) for r in pol.routes},
                "explore_share": round(100 * sum(o["explored"] for o in outs) / n, 1),
                "escalation_share": round(100 * sum(o["step2"] != "stop" for o in outs) / n, 1),
                "budget_spent_usd": round(b.spent_usd, 2), "budget_limit_usd": round(b.limit_usd, 2),
                "questions_done": s["questions_done"], "last_decision": s["last_decision"], "n_policy": len(outs),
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
        if len(w) < MIN_WINDOWS:
            s["last_decision"] = f"window {s['window']}: stage {s['stage']}, collecting ({len(w)}/{MIN_WINDOWS})"
            return
        last = w[-RUNNING:]
        acc = float(np.mean([m["accuracy"] for m in last]))
        rew = float(np.mean([m["reward"] for m in last]))
        ref_w = s["ref"]   # always-deep does not change with the policy: pool every reference question
        if len(w) > DROP and all(w[-i]["accuracy"] < w[-i - 1]["accuracy"] for i in range(1, DROP + 1)):
            return self.need_decision(f"stage {s['stage']} stopped: accuracy fell {DROP} windows in a row "
                                      f"({' > '.join(str(m['accuracy']) for m in w[-DROP - 1:])})")
        beats = None
        if ref_w:
            ra = 100 * float(np.mean([r["correct"] for r in ref_w]))
            rr = float(np.mean([r["correct"] - self.policy.lam * r["cost_s"] for r in ref_w]))
            n_pol = sum(m["n_policy"] for m in last)
            se = 100 * math.sqrt(max(acc / 100 * (1 - acc / 100), 1e-4) / max(n_pol, 1)
                                 + max(ra / 100 * (1 - ra / 100), 1e-4) / len(ref_w))
            beats = acc - ra > BEATS_Z * se and rew > rr
            if beats:
                return self.next_stage(f"stage {s['stage']} beats always-deep over the last {len(last)} windows: "
                                       f"accuracy {acc:.1f} vs {ra:.1f} (gap {acc - ra:.1f} > {BEATS_Z} x SE {se:.1f}), "
                                       f"reward {rew:.3f} vs {rr:.3f}")
        if acc > s.get("stage_best", -1) + LEVEL:
            s["stage_best"], s["since_best"] = acc, 0
        else:
            s["since_best"] = s.get("since_best", 0) + 1
        if s["since_best"] >= PATIENCE:
            return self.next_stage(f"stage {s['stage']} levelled off: running accuracy {acc:.1f}, no gain over "
                                   f"{s['stage_best']:.1f} for {PATIENCE} windows")
        s["last_decision"] = (f"window {s['window']}: stage {s['stage']} continues, running accuracy {acc:.1f}"
                              + ("" if beats is None else ", not yet above always-deep"))

    def next_stage(self, reason: str) -> None:
        s = self.state
        if s["stage"] == STAGES[-1]:
            return self.need_decision(reason + "; stage 4 is the last stage", final=True)
        s["stage"] += 1
        s["stage_windows"], s["stage_best"], s["since_best"] = [], -1, 0
        s["last_decision"] = f"{reason}; moved to stage {s['stage']}"
        self._log_decision({"window": s["window"], "kind": "next_stage", "reason": reason, "stage": s["stage"]})

    def need_decision(self, reason: str, final: bool = False) -> None:
        s = self.state
        s["last_decision"] = f"{reason}; paused for a decision"
        self._log_decision({"window": s["window"], "kind": "pause", "reason": reason, "stage": s["stage"]})
        self.checkpoint()
        (self.run_dir / "pending_decision.json").write_text(json.dumps({"reason": reason, "stage": s["stage"],
                                                                         "window": s["window"]}))
        action = self.auto if self.auto else self.wait_for_decision()
        (self.run_dir / "pending_decision.json").unlink(missing_ok=True)
        self.apply_decision(action, reason, final)

    def apply_decision(self, action: str, reason: str, final: bool) -> None:
        s = self.state
        if action == "stop" or (action == "next" and final and s["stage"] == STAGES[-1]):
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
    def checkpoint(self) -> Path:
        import joblib
        blob = {"policy": self.policy, "state": self.state, "budget_seconds": self.env.budget.seconds,
                "rng": self.rng.getstate()}
        p = self.run_dir / "checkpoints" / f"w{self.state['window']:04d}.joblib"
        joblib.dump(blob, p)
        joblib.dump(blob, self.run_dir / "checkpoints" / "latest.joblib")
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
            action = self.auto or self.wait_for_decision()
            (self.run_dir / "pending_decision.json").unlink(missing_ok=True)
            self.apply_decision(action, p["reason"], final=p["stage"] == STAGES[-1])
        n = 0
        while not self.state["done"] and (max_windows is None or n < max_windows):
            m = self.step_window()
            if m is None:
                self.state["last_decision"] = "stream finished"
                break
            n += 1
            print(f"window {m['window']} stage {m['stage']}: accuracy {m['accuracy']} (always-deep "
                  f"{m['always_deep_accuracy']}), cost {m['cost_s']} s, escalation {m['escalation_share']}%, "
                  f"explore {m['explore_share']}%, ${m['budget_spent_usd']} | {self.state['last_decision']}",
                  flush=True)
        return self.state["history"]


# ------------------------------------------------------------------ offline start
def offline_policy(env: dict, X: dict, ids: list[str], lam: float = LAM, seed: int = 0) -> Policy:
    """The offline policy: every saved (id, route) run on ids (chain_env's train ids) observed, then fit."""
    pol = Policy(env["routes"], lam=lam, seed=seed)
    rows = env["runs"].to_dict("index")
    from flotilla.rl.env import _clean
    for i in ids:
        for r in env["routes"]:
            rec = {k: _clean(v) for k, v in rows[(i, r)].items()}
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


def dry_run(out_dir: str, run_dir: str, window: int = 50, ref_frac: float = 0.1, lam: float = LAM,
            budget_usd: float = 167.45, usd_per_gpu_hour: float = 0.98, seed: int = 20261212, env: dict | None = None,
            X: dict | None = None, max_windows: int | None = None, passes: int = 1, **paths) -> list[dict]:
    """The whole loop on the saved runs: offline policy from chain_env's train ids, then the other questions
    replayed as a live stream (shuffled; passes > 1 replays them again) through the stages, decisions answered
    "next" without waiting."""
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
    stream = [{"id": i, "task_type": tt[i]} for i in stream_ids]
    pol = offline_policy(env, X, env["train_ids"], lam=lam, seed=seed)
    budget = Budget(budget_usd, usd_per_gpu_hour)
    lr = Learner(pol, ReplayEnv(env, budget), stream, X, run_dir, window=window, ref_frac=ref_frac,
                 auto_decision="next", seed=seed)
    print(f"dry run: offline policy on {len(train)} train questions, {len(stream)} replayed as live in windows of "
          f"{window}", flush=True)
    return lr.run(max_windows)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("dry-run", "live"):
        p = sub.add_parser(name)
        p.add_argument("--dir", required=True, help="DIR: router_train_7.parquet, forced_api_*.jsonl, embeddings/")
        p.add_argument("--run-dir", required=True)
        p.add_argument("--window", type=int, default=50 if name == "dry-run" else 100)
        p.add_argument("--ref-frac", type=float, default=0.1)
        p.add_argument("--lam", type=float, default=LAM)
        p.add_argument("--budget-usd", type=float, default=167.45, help="US$197 credit minus the 15%% held back")
        p.add_argument("--usd-per-gpu-hour", type=float, default=0.98)
        if name == "dry-run":
            p.add_argument("--passes", type=int, default=1)
        p.add_argument("--serve", action="store_true", help="serve /metrics.json on 9100 and the monitor on 8080")
        for k in ("pool", "router-table", "forced500", "traces"):
            p.add_argument(f"--{k}")
        if name == "live":
            p.add_argument("--stream", required=True, help="rl stream parquet (flotilla.rl.dataset build)")
            p.add_argument("--api", required=True)
            p.add_argument("--pause-cmd", default="make -C ~/flotilla-deploy pause")
            p.add_argument("--resume", action="store_true")
    a = ap.parse_args()
    paths = {k: getattr(a, k.replace("-", "_")) for k in ("pool", "router-table", "forced500", "traces")}
    paths = {k.replace("-", "_"): v for k, v in paths.items() if v}
    if a.serve:
        from flotilla.rl import metrics
        metrics.serve_background(a.run_dir)
    if a.cmd == "dry-run":
        dry_run(a.dir, a.run_dir, a.window, a.ref_frac, a.lam, a.budget_usd, a.usd_per_gpu_hour, passes=a.passes,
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
        pol = offline_policy(env, X, env["train_ids"], lam=a.lam)
        budget = Budget(a.budget_usd, a.usd_per_gpu_hour)
        emb = Embedder()
        lr = Learner(pol, LiveEnv(a.api, env["routes"], budget), stream, emb, a.run_dir, window=a.window,
                     ref_frac=a.ref_frac, pause_hook=a.pause_cmd)
        if a.resume:
            lr.restore()
        lr.run()
    if a.serve:
        print("serving the monitor on :8080 and /metrics.json on :9100; Ctrl-C to stop", flush=True)
        while True:
            time.sleep(3600)


if __name__ == "__main__":
    main()
