"""Which set of routes is best on the 153 forced-route pilot questions, counting replacement, not just unique wins.

Inputs (no model calls, no GPU; all in this repo, grader 2 on full answers):
  ../test-04-strategy-router/runs/run-03/graded_v2/run03_verdicts.jsonl         run-03's 6 routes (1,450 questions)
  ../test-04-strategy-router/runs/run-03/graded_v2/forced_pilot_verdicts.jsonl  the pilot's 8 routes (153 questions)
  ../test-04-strategy-router/runs/run-03/graded_v2/summary.json                 run-03 job GPU-seconds per route
  PILOT_JOB_GPU_S below: the pilot's job GPU-seconds per route, from compute.json in
  /scratch/khaledmk/flotilla/forced_tools/pilot/<route>/pool/ on Fir (read 2026-12-05; 1 GPU per route job).

GPU-seconds per question follow strategy_labels._rates: a route's job GPU-seconds / questions / mean wall seconds gives
GPU-seconds per wall-second, times the question's wall seconds (server load included).

Two views:
  run03:    run-03's fast, tools, deep, deep_tools, vote, vote_tools + the 4 forced routes (the pilot, another day).
  sameday:  the pilot's own reruns of fast, tools, deep, deep_tools (same day as the forced routes) + run-03's vote and
            vote_tools (never rerun) + the 4 forced routes.

    python experiments/test-10-forced-tools/route_sets.py [--out experiments/test-10-forced-tools/route_sets]
"""
import argparse
import json
import random
from itertools import combinations
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
V2 = HERE.parent / "test-04-strategy-router" / "runs" / "run-03" / "graded_v2"
REG = ["fast", "tools", "deep", "deep_tools", "vote", "vote_tools"]
FORCED = ["forced_code", "forced_sympy", "forced_rules", "self_check"]
PILOT_JOB_GPU_S = {"fast": 836.0, "tools": 1135.4, "deep": 1610.4, "deep_tools": 1391.3,
                   "forced_code": 2791.0, "forced_sympy": 411.6, "forced_rules": 497.6, "self_check": 828.5}
RUN03_N = 1450
PRICE_PER_M = {"input": 0.06, "output": 1.96}  # Wafer FP8 on OpenRouter, as scripts/colab/overlap_check.py
FORCED500 = 500
SEED, B = 20261205, 1000
GOLD_REVIEW = {"mmlupro-9344", "gsm8k-train-2882"}  # in reports/gold_review/to_check_2026-12-05.md, not decided


def load():
    pilot = [json.loads(l) for l in open(V2 / "forced_pilot_verdicts.jsonl")]
    ids = sorted({r["id"] for r in pilot})
    assert len(ids) == 153
    want = set(ids)
    r3 = [json.loads(l) for l in open(V2 / "run03_verdicts.jsonl") if json.loads(l)["id"] in want]
    per = json.load(open(V2 / "summary.json"))["per_strategy"]
    rate3 = {s: per[s]["gpu_seconds_job"] / RUN03_N / per[s]["mean_wall_seconds"] for s in REG}
    pw = {s: sum(r["wall_seconds"] for r in pilot if r["route"] == s) / 153 for s in PILOT_JOB_GPU_S}
    ratep = {s: PILOT_JOB_GPU_S[s] / 153 / pw[s] for s in PILOT_JOB_GPU_S}
    cells = {}
    for r in r3:
        cells[("r3", r["route"], r["id"])] = (bool(r["correct"]), rate3[r["route"]] * (r["wall_seconds"] or 0))
    for r in pilot:
        cells[("p", r["route"], r["id"])] = (bool(r["correct"]), ratep[r["route"]] * (r["wall_seconds"] or 0))
    views = {
        "run03": {**{s: ("r3", s) for s in REG}, **{f: ("p", f) for f in FORCED}},
        "sameday": {**{s: ("p", s) for s in REG[:4]}, "vote": ("r3", "vote"), "vote_tools": ("r3", "vote_tools"),
                    **{f: ("p", f) for f in FORCED}},
    }
    out = {}
    for v, src in views.items():
        ok = {s: [cells[(*src[s], i)][0] for i in ids] for s in src}
        gs = {s: [cells[(*src[s], i)][1] for i in ids] for s in src}
        out[v] = (ok, gs)
    return ids, out, pilot


def oracle_cols(ok, gs, routes):
    """Per question: any route right; GPU-s of the cheapest right route, else of the cheapest route."""
    n = len(next(iter(ok.values())))
    a, c = [], []
    for i in range(n):
        right = [gs[r][i] for r in routes if ok[r][i]]
        a.append(1 if right else 0)
        c.append(min(right) if right else min(gs[r][i] for r in routes))
    return a, c


def stats(a, c, idx=None):
    idx = range(len(a)) if idx is None else idx
    k = len(idx)
    return sum(a[i] for i in idx) / k, sum(c[i] for i in idx) / k


def boot_idx(n):
    rng = random.Random(SEED)
    return [[rng.randrange(n) for _ in range(n)] for _ in range(B)]


def ci(xs):
    xs = sorted(xs)
    return xs[int(0.025 * len(xs))], xs[int(0.975 * len(xs)) - 1]


def mcnemar(x, y):
    b = sum(1 for p, q in zip(x, y) if p and not q)
    c = sum(1 for p, q in zip(x, y) if q and not p)
    n = b + c
    p = min(1.0, 2 * sum(comb(n, k) for k in range(0, min(b, c) + 1)) / 2 ** n) if n else 1.0
    return {"only_first_right": b, "only_second_right": c, "exact_p": round(p, 4)}


def analyse(ok, gs, boots, ids):
    routes = list(ok)
    n = len(ok[routes[0]])
    subs = []
    for k in range(1, len(routes) + 1):
        for s in combinations(routes, k):
            a, c = oracle_cols(ok, gs, s)
            acc, cost = stats(a, c)
            subs.append({"routes": list(s), "size": k, "right": sum(a), "acc": acc, "gpu_s": cost, "_a": a, "_c": c})
    assert len(subs) == 1023
    best = {}
    for s in subs:
        b = best.get(s["size"])
        if b is None or (s["right"], -s["gpu_s"]) > (b["right"], -b["gpu_s"]):
            best[s["size"]] = s
    pareto = [s for s in subs if not any((t["right"] >= s["right"] and t["gpu_s"] < s["gpu_s"]) or
                                         (t["right"] > s["right"] and t["gpu_s"] <= s["gpu_s"]) for t in subs)]
    # ties (same right, same cost): keep the smallest set, since a route that is never the cheapest right one adds nothing
    seen = {}
    for s in sorted(pareto, key=lambda s: s["size"]):
        seen.setdefault((s["right"], round(s["gpu_s"], 6)), s)
    pareto = sorted(seen.values(), key=lambda s: s["gpu_s"])
    for s in list(best.values()) + pareto:
        if "acc_ci" not in s:
            acc_b, cost_b = zip(*(stats(s["_a"], s["_c"], ix) for ix in boots))
            s["acc_ci"], s["gpu_s_ci"] = ci(acc_b), ci(cost_b)
    base_a, base_c = oracle_cols(ok, gs, REG)
    swaps = []
    for f in FORCED:
        for r in REG:
            s = [x for x in REG if x != r] + [f]
            a, c = oracle_cols(ok, gs, s)
            d_acc = [stats(a, c, ix)[0] - stats(base_a, base_c, ix)[0] for ix in boots]
            d_cost = [stats(a, c, ix)[1] - stats(base_a, base_c, ix)[1] for ix in boots]
            da, dc = stats(a, c)[0] - stats(base_a, base_c)[0], stats(a, c)[1] - stats(base_a, base_c)[1]
            swaps.append({"forced": f, "replaces": r, "d_right": sum(a) - sum(base_a), "d_acc": da, "d_gpu_s": dc,
                          "d_acc_ci": ci(d_acc), "d_gpu_s_ci": ci(d_cost),
                          "keeps_acc_lowers_cost": sum(a) >= sum(base_a) and dc < 0})
    gains = {ids[i]: [f for f in FORCED if ok[f][i]] for i in range(n) if not any(ok[r][i] for r in REG)}
    single = {r: {"right": sum(ok[r]), "gpu_s": sum(gs[r]) / n} for r in routes}
    mc = {f"forced_code_vs_{r}": mcnemar(ok["forced_code"], ok[r]) for r in ("deep", "deep_tools")}
    base = {"right": sum(base_a), "gpu_s": stats(base_a, base_c)[1]}
    clean = lambda s: {k: (round(v, 4) if isinstance(v, float) else
                           [round(x, 4) for x in v] if isinstance(v, tuple) else v)
                       for k, v in s.items() if not k.startswith("_")}
    return {"single_routes": single, "base6": base, "best_by_size": {k: clean(v) for k, v in sorted(best.items())},
            "pareto": [clean(s) for s in pareto], "swaps": [clean(s) for s in swaps], "mcnemar": mc, "gains": gains}


def api_cost(pilot):
    out = {}
    for f in FORCED:
        rs = [r for r in pilot if r["route"] == f]
        ti, to = sum(r["tokens_in"] or 0 for r in rs), sum(r["tokens_out"] or 0 for r in rs)
        usd = ti / 1e6 * PRICE_PER_M["input"] + to / 1e6 * PRICE_PER_M["output"]
        out[f] = {"usd_153": round(usd, 2), "usd_per_q": round(usd / 153, 4), "usd_500": round(usd / 153 * FORCED500, 2),
                  "usd_347_new": round(usd / 153 * (FORCED500 - 153), 2)}
    return out


def fmt(rs):
    return "+".join(rs)


def md(res):
    L = ["# Route sets on the 153 pilot questions (2026-12-05)", "",
         "Grader 2, full answers. Oracle accuracy = any route in the set right. Oracle cost = mean GPU-seconds per "
         "question of the cheapest right route (cheapest route if none right). GPU-seconds = job GPU-s spread by wall "
         f"time. Bootstrap: {B} resamples over questions, seed {SEED}, 95% percentile intervals. Made by "
         "`route_sets.py`; no model calls.", "",
         "Oracle cost assumes a perfect router that runs only the chosen route, so adding a route never raises it; the "
         "best set of each size is therefore near the largest set, and the Pareto front (ties kept as the smallest set) "
         "is the useful view. Costs depend on server load on the day: run-03's deep is 6.1 GPU-s per question, the "
         "pilot's 10.5. In sameday, vote and vote_tools keep run-03's cost and verdicts.", "",
         "Views: **run03** = run-03's six routes (another day) + the 4 forced routes from the pilot. **sameday** = the "
         "pilot's own fast, tools, deep, deep_tools (same day as the forced routes) + run-03's vote and vote_tools "
         "(never rerun) + the 4 forced routes.", ""]
    for v, r in res["views"].items():
        L += [f"## View: {v}", "", "Single routes:", "", "| Route | Right of 153 | GPU-s per q |", "|---|---|---|"]
        for k, s in sorted(r["single_routes"].items(), key=lambda kv: -kv[1]["right"]):
            L.append(f"| {k} | {s['right']} | {s['gpu_s']:.1f} |")
        L += ["", f"Full 6-route set: {r['base6']['right']} right, {r['base6']['gpu_s']:.1f} GPU-s per q.", "",
              "Best subset of each size (accuracy, ties by cost):", "",
              "| Size | Routes | Right | Acc (95% CI) | GPU-s per q (95% CI) |", "|---|---|---|---|---|"]
        for k, s in r["best_by_size"].items():
            L.append(f"| {k} | {fmt(s['routes'])} | {s['right']} | {s['acc']:.3f} ({s['acc_ci'][0]:.3f}-{s['acc_ci'][1]:.3f}) "
                     f"| {s['gpu_s']:.1f} ({s['gpu_s_ci'][0]:.1f}-{s['gpu_s_ci'][1]:.1f}) |")
        L += ["", "Pareto front (no other set is at least as accurate and cheaper):", "",
              "| Routes | Right | GPU-s per q |", "|---|---|---|"]
        for s in r["pareto"]:
            L.append(f"| {fmt(s['routes'])} | {s['right']} | {s['gpu_s']:.1f} |")
        L += ["", "Swaps into the full 6-route set (forced route replaces a regular one):", "",
              "| Forced | Replaces | Change in right | Change in acc (95% CI) | Change in GPU-s per q (95% CI) | Keeps acc, cheaper |",
              "|---|---|---|---|---|---|"]
        for s in r["swaps"]:
            L.append(f"| {s['forced']} | {s['replaces']} | {s['d_right']:+d} | {s['d_acc']:+.3f} ({s['d_acc_ci'][0]:+.3f} to "
                     f"{s['d_acc_ci'][1]:+.3f}) | {s['d_gpu_s']:+.1f} ({s['d_gpu_s_ci'][0]:+.1f} to {s['d_gpu_s_ci'][1]:+.1f}) | "
                     f"{'YES' if s['keeps_acc_lowers_cost'] else ''} |")
        L += ["", "Questions no regular route gets right, and the forced routes that do:", ""]
        for q, fs in r["gains"].items():
            L.append(f"- {q}: {', '.join(fs) or 'none'}{' (on the wrong-gold list)' if q in GOLD_REVIEW else ''}")
        L += ["", "McNemar (exact, single routes):", "", "| Pair | Only first right | Only second right | p |", "|---|---|---|---|"]
        for k, m in r["mcnemar"].items():
            L.append(f"| {k} | {m['only_first_right']} | {m['only_second_right']} | {m['exact_p']} |")
        L.append("")
    L += ["## API cost of the forced routes (pilot tokens, Wafer $0.06 in / $1.96 out per million)", "",
          "| Route | 153 pilot | per question | forced500 (500) | the 347 not in the pilot |", "|---|---|---|---|---|"]
    for f, c in res["api_cost"].items():
        L.append(f"| {f} | ${c['usd_153']} | ${c['usd_per_q']} | ${c['usd_500']} | ${c['usd_347_new']} |")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "route_sets"))
    a = ap.parse_args()
    ids, views, pilot = load()
    boots = boot_idx(len(ids))
    res = {"questions": len(ids), "seed": SEED, "resamples": B, "pilot_job_gpu_s": PILOT_JOB_GPU_S,
           "views": {v: analyse(ok, gs, boots, ids) for v, (ok, gs) in views.items()}, "api_cost": api_cost(pilot)}
    Path(a.out + ".json").write_text(json.dumps(res, indent=1) + "\n")
    Path(a.out + ".md").write_text(md(res))
    print(md(res))


if __name__ == "__main__":
    main()
