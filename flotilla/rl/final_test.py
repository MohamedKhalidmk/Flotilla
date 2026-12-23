"""The final paired comparison (2026-12-15): ~100 fresh stream questions that no
stage saw (per_type of each task type, the first ones after the run's stream position, none of them in questions.jsonl
or runs.jsonl), each answered by every stage's final policy (stage 1 corrected, 2, 3, 4, the three-way stage 5) and by
always-deep, with exploration off: step 1 is the router's mean pick, each escalation the mean gain. Nothing is
learned (no observe, no refit).

Same questions for every policy, and the same answer for the same (question, route): each route is run once per
question and its record reused by every policy that picks it (a policy's chain and its costs are what it would have
paid alone). The comparison is paired: per policy the accuracy, the paired gap to always-deep with its 95% CI (mean of
the per-question differences, normal), the discordant counts with McNemar's exact p, tokens and serial $ per question
(its chain's runs), and the same by task type; the best policy is also compared, paired, with every other one.
A question is left out of every row when a run any policy used is invalid (could not be graded).

    python -m flotilla.rl.final_test --run-dir /data/rl --stream STREAM --api http://127.0.0.1:8000 \
        --policy s1=w0013.joblib --policy s2=w0020.joblib --policy s3=w0025.joblib --policy s4=w0034.joblib \
        --policy s5=latest.joblib --limit-usd 166 --spend-ledger /data/rl/spend.json
"""
import argparse
import copy
import json
import math
import threading
import time
from pathlib import Path

import numpy as np

from flotilla.rl.env import TOKEN_W, Budget, Draining, LiveEnv
from flotilla.rl import learner as lr

STAGE_OF = {"s1": 1, "s2": 2, "s3": 3, "s4": 4, "s5": lr.THREE_WAY}
LABEL = {"s1": "stage 1 (corrected)", "s2": "stage 2", "s3": "stage 3", "s4": "stage 4", "s5": "three-way (stage 5)",
         "deep": "always-deep"}


class CachedEnv:
    """One run per (question, route), shared by every policy; a run in progress is waited for, not repeated."""

    def __init__(self, env):
        self.env, self.budget, self.routes = env, env.budget, env.routes
        self._lock, self._cells, self.runs = threading.Lock(), {}, {}

    def has(self, qid: str, route: str) -> bool:
        return self.env.has(qid, route)

    def run(self, q: dict, route: str) -> dict:
        key = (q["id"], route)
        with self._lock:
            cell = self._cells.get(key)
            mine = cell is None
            if mine:
                cell = self._cells[key] = {"ev": threading.Event()}
        if mine:
            t0 = time.time()
            try:
                cell["rec"] = self.env.run(q, route)
            except Draining as e:
                cell["drain"] = e
            except Exception as e:      # noqa: BLE001 - one failed run, as in the learner
                rec = lr.failed_run(e, time.time() - t0)
                try:
                    self.env.budget.charge(rec["cost_s"])
                except Exception:       # noqa: BLE001
                    pass
                cell["rec"] = rec
            self.runs[key] = cell.get("rec")
            cell["ev"].set()
        else:
            cell["ev"].wait()
        if "drain" in cell:
            raise cell["drain"]
        return copy.deepcopy(cell["rec"])


def pick_questions(stream: list[dict], start: int, seen: set, per_type: int) -> list[dict]:
    """The first per_type questions of each task type from stream[start:] that were never asked."""
    out, n = [], {}
    for q in stream[start:]:
        t = q.get("task_type")
        if q["id"] in seen or n.get(t, 0) >= per_type:
            continue
        n[t] = n.get(t, 0) + 1
        out.append(q)
    return out


def wilson(a: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if not n:
        return (0.0, 0.0)
    p, d = a / n, 1 + z * z / n
    c, h = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return 100 * (c - h), 100 * (c + h)


def mcnemar_p(b: int, c: int) -> float:
    """Exact two-sided McNemar p on the discordant pairs (b: only the policy right, c: only the other)."""
    n = b + c
    if not n:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def paired(x: list[bool], y: list[bool]) -> dict:
    d = np.array(x, float) - np.array(y, float)
    n = len(d)
    mean = 100 * d.mean() if n else 0.0
    se = 100 * d.std(ddof=1) / math.sqrt(n) if n > 1 else 0.0
    b, c = int(sum(a and not o for a, o in zip(x, y))), int(sum(o and not a for a, o in zip(x, y)))
    return {"gap": round(mean, 1), "ci": [round(mean - 1.96 * se, 1), round(mean + 1.96 * se, 1)],
            "only_this": b, "only_other": c, "mcnemar_p": round(mcnemar_p(b, c), 4),
            "significant": bool(n > 1 and (mean - 1.96 * se > 0 or mean + 1.96 * se < 0))}


def summarize(answers: list[dict], rate: float) -> dict:
    """answers: one row per (question, policy) with correct, cost_tokens, cost_s, task_type, invalid."""
    bad = {a["id"] for a in answers if a.get("invalid")}
    names = [k for k in ("s1", "s2", "s3", "s4", "s5", "deep") if any(a["policy"] == k for a in answers)]
    by = {k: {a["id"]: a for a in answers if a["policy"] == k and a["id"] not in bad} for k in names}
    ids = sorted(set.intersection(*[set(v) for v in by.values()])) if by else []
    tasks = sorted({by["deep"][i]["task_type"] for i in ids}) if ids else []
    rows = {}
    for k in names:
        c = [bool(by[k][i]["correct"]) for i in ids]
        tok = [float(by[k][i]["cost_tokens"] or 0) for i in ids]
        sec = [float(by[k][i]["cost_s"] or 0) for i in ids]
        r = {"label": LABEL[k], "n": len(ids), "right": sum(c), "accuracy": round(100 * sum(c) / max(len(c), 1), 1),
             "ci": [round(v, 1) for v in wilson(sum(c), len(c))],
             "tokens_per_q": round(float(np.mean(tok)), 0) if tok else 0,
             "serial_usd_per_q": round(float(np.mean(sec)) / 3600 * rate, 4) if sec else 0,
             "wall_s_per_q": round(float(np.mean(sec)), 1) if sec else 0,
             "by_task": {}}
        if k != "deep":
            r["vs_deep"] = paired(c, [bool(by["deep"][i]["correct"]) for i in ids])
            st = [by[k][i] for i in ids]
            r["escalated"] = sum(a.get("step2") not in (None, "stop") for a in st)
            r["step3"] = sum(a.get("step3") not in (None, "stop") for a in st)
        for t in tasks:
            ti = [i for i in ids if by["deep"][i]["task_type"] == t]
            ct = [bool(by[k][i]["correct"]) for i in ti]
            e = {"n": len(ti), "right": sum(ct), "accuracy": round(100 * sum(ct) / max(len(ti), 1), 1),
                 "tokens_per_q": round(float(np.mean([float(by[k][i]["cost_tokens"] or 0) for i in ti])), 0)}
            if k != "deep":
                e["vs_deep"] = paired(ct, [bool(by["deep"][i]["correct"]) for i in ti])
            r["by_task"][t] = e
        rows[k] = r
    pols = [k for k in names if k != "deep"]
    best = max(pols, key=lambda k: (rows[k]["accuracy"], -rows[k]["tokens_per_q"])) if pols else None
    vs_others = {k: paired([bool(by[best][i]["correct"]) for i in ids], [bool(by[k][i]["correct"]) for i in ids])
                 for k in names if k != best} if best else {}
    return {"n_questions": len(ids), "left_out_invalid": sorted(bad), "rows": rows, "best": best,
            "best_vs_others": vs_others}


def table_md(s: dict, spent: dict) -> str:
    L = [f"Final paired test: {s['n_questions']} fresh questions, exploration off"
         + (f", {len(s['left_out_invalid'])} left out (invalid run)" if s["left_out_invalid"] else ""), "",
         "| policy | accuracy (95% CI) | gap vs always-deep (95% CI) | only this / only deep, McNemar p | tokens/q "
         "| serial $/q | escalated | step 3 |", "|---|---|---|---|---|---|---|---|"]
    for k, r in s["rows"].items():
        v = r.get("vs_deep")
        L.append(f"| {r['label']} | {r['right']}/{r['n']} = {r['accuracy']} ({r['ci'][0]}-{r['ci'][1]}) | "
                 + (f"{v['gap']:+.1f} ({v['ci'][0]:+.1f}, {v['ci'][1]:+.1f})" if v else "-") + " | "
                 + (f"{v['only_this']} / {v['only_other']}, p {v['mcnemar_p']}" if v else "-")
                 + f" | {r['tokens_per_q']:,.0f} | {r['serial_usd_per_q']:.4f} | {r.get('escalated', '-')} | "
                 f"{r.get('step3', '-')} |")
    tasks = sorted(next(iter(s["rows"].values()))["by_task"]) if s["rows"] else []
    L += ["", "| policy | " + " | ".join(tasks) + " |", "|---|" + "---|" * len(tasks)]
    for k, r in s["rows"].items():
        cells = []
        for t in tasks:
            e = r["by_task"][t]
            g = e.get("vs_deep")
            cells.append(f"{e['right']}/{e['n']} = {e['accuracy']}" + (f" ({g['gap']:+.1f})" if g else "")
                         + f", {e['tokens_per_q']:,.0f} tok")
        L.append(f"| {r['label']} | " + " | ".join(cells) + " |")
    if s["best"]:
        L += ["", f"Best: {LABEL[s['best']]}. Paired against each other policy:"]
        for k, v in s["best_vs_others"].items():
            L.append(f"- vs {LABEL[k]}: {v['gap']:+.1f} pts (95% CI {v['ci'][0]:+.1f}, {v['ci'][1]:+.1f}), "
                     f"{v['only_this']} / {v['only_other']} discordant, McNemar p {v['mcnemar_p']}"
                     + (" (significant)" if v["significant"] else " (not significant)"))
    L += ["", f"Spend: ${spent['start']:.2f} at the start, ${spent['end']:.2f} at the end "
              f"(${spent['end'] - spent['start']:.2f} for the test, {spent['runs']} unique route runs)"]
    return "\n".join(L) + "\n"


def run_test(run_dir: str, stream: list[dict], policies: dict, env, embed, out_dir: str, per_type: int = 25,
             limit_usd: float = 1e9, concurrency: int = 8, start: int | None = None) -> dict:
    """policies: {name: checkpoint path}. Writes questions.json, runs.jsonl, answers.jsonl, summary.json, summary.md
    to out_dir. Stops starting questions once the budget's spend reaches limit_usd."""
    import joblib
    rd, out = Path(run_dir), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    seen = set()
    for f in ("questions.jsonl", "runs.jsonl"):
        if (rd / f).exists():
            seen |= {json.loads(l)["id"] for l in open(rd / f) if l.strip()}
    learners, pos = {}, 0
    for k, path in policies.items():
        blob = joblib.load(path)
        l = lr.Learner(blob["policy"], CachedEnv.__new__(CachedEnv), [], embed, str(out / "unused"), window=1)
        l.state = {**blob["state"], "stage": STAGE_OF[k]}
        learners[k] = l
        pos = max(pos, blob["state"]["pos"])
        seen |= {q["id"] for q in blob["state"].get("retry", [])}
    seen |= {q["id"] for q in stream[:pos]}
    qs = pick_questions(stream, pos if start is None else start, seen, per_type)
    (out / "questions.json").write_text(json.dumps({"start": pos, "ids": [q["id"] for q in qs],
                                                    "by_type": {t: sum(q.get("task_type") == t for q in qs)
                                                                for t in sorted({q.get("task_type") for q in qs})}},
                                                   indent=1))
    cenv = CachedEnv(env)
    for l in learners.values():
        l.env = cenv
    xs = list(np.asarray(embed(qs))) if callable(embed) else [np.asarray(embed[q["id"]]) for q in qs]
    answers, alock, t_start = [], threading.Lock(), env.budget.spent_usd

    def one(i: int) -> list[dict]:
        q, x, rows = qs[i], xs[i], []
        rd_ = cenv.run(q, "deep")
        rows.append({"id": q["id"], "policy": "deep", "task_type": q.get("task_type"), "step1": "deep",
                     "correct": bool(rd_["correct"]), "cost_tokens": rd_.get("cost_tokens"),
                     "cost_s": rd_.get("cost_s"), "invalid": bool(rd_.get("invalid"))})
        for k, l in learners.items():
            o = l.answer(q, [], x=x, obs=[], explore=False)
            rows.append({"id": q["id"], "policy": k, "task_type": q.get("task_type"),
                         **{f: o.get(f) for f in ("step1", "step1_correct", "step2", "step2_correct", "step3",
                                                  "step3_correct", "final", "agree", "cost_tokens", "cost_s")},
                         "correct": bool(o["correct"]), "invalid": bool(o.get("invalid"))})
        return rows

    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
    todo, halted = list(range(len(qs))), None
    with ThreadPoolExecutor(concurrency) as pool, open(out / "answers.jsonl", "w") as fa:
        futs = set()
        while True:
            while todo and len(futs) < concurrency and not halted:
                if env.budget.spent_usd >= limit_usd:
                    halted = f"spend ${env.budget.spent_usd:.2f} reached the test's limit ${limit_usd:.2f}"
                    break
                futs.add(pool.submit(one, todo.pop(0)))
            if not futs:
                break
            fin, futs = wait(futs, return_when=FIRST_COMPLETED)
            for f in fin:
                try:
                    rows = f.result()
                except Draining as e:
                    halted = halted or f"API draining: {e}"
                    continue
                with alock:
                    answers += rows
                    for r in rows:
                        fa.write(json.dumps(r, default=str) + "\n")
                    fa.flush()
                print(f"final test: {len({a['id'] for a in answers})}/{len(qs)} questions, "
                      f"{len(cenv.runs)} runs, ${env.budget.spent_usd:.2f}", flush=True)
    with open(out / "runs.jsonl", "w") as f:
        for (qid, route), rec in sorted(cenv.runs.items()):
            rec = rec or {}
            f.write(json.dumps({"id": qid, "route": route, **{k: rec.get(k) for k in
                    ("correct", "cost_tokens", "cost_s", "tokens_in", "tokens_out", "hit_length", "failed",
                     "invalid", "error", "answer")}}, default=str) + "\n")
    s = summarize(answers, env.budget.rate)
    s["halted"] = halted
    s["policies"] = {k: str(v) for k, v in policies.items()}
    s["questions_planned"] = len(qs)
    spent = {"start": t_start, "end": env.budget.spent_usd, "runs": len(cenv.runs)}
    s["spend"] = spent
    (out / "summary.json").write_text(json.dumps(s, indent=1))
    (out / "summary.md").write_text(table_md(s, spent))
    return s


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--out", default=None, help="default: RUN_DIR/final_test")
    ap.add_argument("--stream", required=True)
    ap.add_argument("--api", required=True)
    ap.add_argument("--policy", action="append", required=True, help="NAME=CHECKPOINT (s1 s2 s3 s4 s5)")
    ap.add_argument("--per-type", type=int, default=25)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--limit-usd", type=float, required=True, help="no new question once the spend reaches this")
    ap.add_argument("--spend-ledger", default="/data/rl/spend.json")
    ap.add_argument("--usd-per-gpu-hour", type=float, default=1.861)
    ap.add_argument("--disk-gb", type=float, default=150)
    ap.add_argument("--timeout-s", type=float, default=7200)
    ap.add_argument("--cost-unit", default="tokens")
    ap.add_argument("--token-w", type=float, default=TOKEN_W)
    a = ap.parse_args()
    import pyarrow.parquet as pq
    from flotilla.rl.spend import Ledger
    from flotilla.routers import route_picker as rp
    stream = pq.read_table(a.stream).to_pylist()
    rp.gpqa_check(__import__("pandas").DataFrame(stream))
    cp = Path(a.run_dir) / "checkpoints"
    pols = {}
    for p in a.policy:
        k, v = p.split("=", 1)
        assert k in STAGE_OF, k
        pols[k] = Path(v) if "/" in v else cp / v
    budget = Budget(a.limit_usd, a.usd_per_gpu_hour, ledger=Ledger(a.spend_ledger, a.usd_per_gpu_hour, a.disk_gb))
    import joblib
    routes = joblib.load(next(iter(pols.values())))["policy"].routes
    env = LiveEnv(a.api, routes, budget, timeout_s=a.timeout_s, cost_unit=a.cost_unit, token_w=a.token_w,
                  tests_by_id={r["id"]: r["tests"] for r in stream if r.get("tests")})
    s = run_test(a.run_dir, stream, pols, env, lr.Embedder(), a.out or str(Path(a.run_dir) / "final_test"),
                 per_type=a.per_type, limit_usd=a.limit_usd, concurrency=a.concurrency)
    print(table_md(s, s["spend"]), flush=True)


if __name__ == "__main__":
    main()
