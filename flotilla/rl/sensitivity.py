"""Cost sensitivity of the live learner's starting point (2026-12-12), offline on the saved 1,450 runs, 5-fold CV.

(a) The starting policy (step-1 router heads, and the stage-2 chain deep -> vote): each route's predicted cost x0.8 and
    x1.2, one route at a time and all together. Real verdicts and real costs score the result.
(b) The cost labels: each forced route's TabPFN cost (forced_code, forced_rules, self_check) x0.8 and x1.2, one at a
    time. Reports the route-set decision's inputs (oracle coverage, which the 7-route decision used; cost never
    entered it), the cheapest-correct oracle's cost and its route shares, the stage-2 chain, and the policy retrained on
    the scaled labels.
A variant is flagged when >= 5% of picks (or escalations) change, accuracy moves >= 1 point, or mean cost >= 10%.

    python -m flotilla.rl.sensitivity --dir $DIR --out reports/rl/cost_sensitivity.json
"""
import argparse
import json

import numpy as np

from flotilla.rl.env import _clean, overlap_check
from flotilla.rl.policy import Policy

FACTORS = (0.8, 1.2)
FORCED = ("forced_code", "forced_rules", "self_check")
THRESHOLD = 0.7
FLAG = {"share": 5.0, "acc": 1.0, "cost_pct": 10.0}


def folds(ids: list[str], k: int = 5, seed: int = 20261212) -> list[list[str]]:
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(ids))
    return [[ids[i] for i in idx[j::k]] for j in range(k)]


def _rows(env: dict, cost_scale: dict | None = None) -> dict:
    """(id, route) -> run record; cost_scale scales the cost labels (b)."""
    rows = {k: {c: _clean(v) for c, v in r.items()} for k, r in env["runs"].to_dict("index").items()}
    for (i, r), rec in rows.items():
        if cost_scale and r in cost_scale and rec.get("cost_s") is not None:
            rec["cost_s"] = rec["cost_s"] * cost_scale[r]
    return rows


def fit(env: dict, rows: dict, X: dict, train: list[str], lam: float, seed: int = 0) -> Policy:
    pol = Policy(env["routes"], lam=lam, seed=seed)
    for i in train:
        for r in env["routes"]:
            rec = rows[(i, r)]
            if rec.get("has_run") and rec.get("correct") is not None:
                pol.observe(np.asarray(X[i]), r, rec)
    pol.fit()
    return pol


def predict(pol: Policy, rows: dict, X: dict, test: list[str]) -> dict:
    """Ensemble-mean predictions for the held-out ids: p and cost per route, and P(right) of deep's own answer."""
    Xt = np.stack([np.asarray(X[i]) for i in test])
    p = {r: pol.p[r].all(Xt).mean(0) for r in pol.routes}
    c = {r: np.expm1(np.maximum(pol.c[r].all(Xt).mean(0), 0)) for r in pol.routes}
    F = np.stack([pol.flip_features(np.asarray(X[i]), "deep", rows[(i, "deep")]) for i in test])
    return {"ids": test, "p": p, "cost": c, "p_right_deep": pol.flip.all(F).mean(0)}


def decide(pred: dict, rows: dict, lam: float, scale: dict | None = None) -> dict:
    """Greedy step-1 picks and the deep -> vote chain (threshold rule and gain rule) under predicted-cost scales."""
    scale = scale or {}
    routes = list(pred["p"])
    picks, esc_gain, esc_thr = [], [], []
    for k, i in enumerate(pred["ids"]):
        ok = [r for r in routes if rows[(i, r)].get("has_run") and rows[(i, r)].get("correct") is not None] or routes
        picks.append(max(ok, key=lambda r: pred["p"][r][k] - lam * pred["cost"][r][k] * scale.get(r, 1.0)))
        pr = pred["p_right_deep"][k]
        esc_thr.append(bool(pr < THRESHOLD))
        esc_gain.append(bool(pred["p"]["vote"][k] - pr - lam * pred["cost"]["vote"][k] * scale.get("vote", 1.0) > 0))
    return {"picks": picks, "esc_gain": esc_gain, "esc_thr": esc_thr}


def score(ids: list[str], d: dict, rows: dict) -> dict:
    """Real verdicts and costs: the step-1 policy, and the chain under both escalation rules."""
    def chain(esc):
        acc = [rows[(i, "vote" if e else "deep")]["correct"] for i, e in zip(ids, esc)]
        cost = [rows[(i, "deep")]["cost_s"] + (rows[(i, "vote")]["cost_s"] if e else 0) for i, e in zip(ids, esc)]
        return {"accuracy": 100 * float(np.mean(acc)), "mean_cost_s": float(np.mean(cost)),
                "escalation_pct": 100 * float(np.mean(esc))}
    acc = [bool(rows[(i, r)]["correct"]) for i, r in zip(ids, d["picks"])]
    cost = [rows[(i, r)]["cost_s"] for i, r in zip(ids, d["picks"])]
    share = {r: 100 * d["picks"].count(r) / len(ids) for r in sorted(set(d["picks"]))}
    return {"policy": {"accuracy": 100 * float(np.mean(acc)), "mean_cost_s": float(np.mean(cost)), "share": share},
            "chain_gain": chain(d["esc_gain"]), "chain_threshold": chain(d["esc_thr"])}


def compare(base: dict, var: dict, d0: dict, d1: dict) -> dict:
    n = len(d0["picks"])
    out = {"picks_changed_pct": 100 * sum(a != b for a, b in zip(d0["picks"], d1["picks"])) / n,
           "escalations_changed_pct": 100 * sum(a != b for a, b in zip(d0["esc_gain"], d1["esc_gain"])) / n}
    for k in ("policy", "chain_gain"):
        out[k] = {"d_accuracy": var[k]["accuracy"] - base[k]["accuracy"],
                  "d_cost_pct": 100 * (var[k]["mean_cost_s"] / base[k]["mean_cost_s"] - 1)}
    out["flagged"] = flags(out)
    return out


def flags(c: dict) -> list[str]:
    f = []
    if c["picks_changed_pct"] >= FLAG["share"]:
        f.append(f"picks changed {c['picks_changed_pct']:.1f}%")
    if c.get("escalations_changed_pct", 0) >= FLAG["share"]:
        f.append(f"escalations changed {c['escalations_changed_pct']:.1f}%")
    for k in ("policy", "chain_gain"):
        if k in c and abs(c[k]["d_accuracy"]) >= FLAG["acc"]:
            f.append(f"{k} accuracy {c[k]['d_accuracy']:+.2f} points")
        if k in c and abs(c[k]["d_cost_pct"]) >= FLAG["cost_pct"]:
            f.append(f"{k} cost {c[k]['d_cost_pct']:+.1f}%")
    return f


def _cv(env, rows, X, lam, k, seed):
    """Fold predictions over all ids (each id predicted by the model that did not see it)."""
    pred = {"ids": [], "p": {r: [] for r in env["routes"]}, "cost": {r: [] for r in env["routes"]}, "p_right_deep": []}
    for test in folds(env["ids"], k, seed):
        train = [i for i in env["ids"] if i not in set(test)]
        pf = predict(fit(env, rows, X, train, lam, seed), rows, X, test)
        pred["ids"] += test
        pred["p_right_deep"] = np.concatenate([pred["p_right_deep"], pf["p_right_deep"]])
        for r in env["routes"]:
            pred["p"][r] = np.concatenate([pred["p"][r], pf["p"][r]])
            pred["cost"][r] = np.concatenate([pred["cost"][r], pf["cost"][r]])
    return pred


def oracle(env: dict, rows: dict) -> dict:
    best = []
    for i in env["ids"]:
        ok = [(rows[(i, r)]["cost_s"], r) for r in env["routes"]
              if rows[(i, r)].get("correct") and rows[(i, r)].get("cost_s") is not None]
        best.append(min(ok) if ok else None)
    got = [b for b in best if b]
    share = {r: 100 * sum(b[1] == r for b in got) / len(env["ids"]) for r in env["routes"]}
    return {"coverage_pct": 100 * len(got) / len(env["ids"]), "mean_cost_s": float(np.mean([b[0] for b in got])),
            "share": share}


def run(env: dict, X: dict, lam: float = 3e-4, k: int = 5, seed: int = 0) -> dict:
    rows = _rows(env)
    pred = _cv(env, rows, X, lam, k, seed)
    d0 = decide(pred, rows, lam)
    base = score(pred["ids"], d0, rows)
    rep = {"lam": lam, "folds": k, "n": len(pred["ids"]), "flag_rule": FLAG, "base": base, "a": {}, "b": {}}
    for f in FACTORS:
        for r in list(env["routes"]) + ["all"]:
            sc = {x: f for x in env["routes"]} if r == "all" else {r: f}
            d1 = decide(pred, rows, lam, sc)
            rep["a"][f"{r} x{f}"] = compare(base, score(pred["ids"], d1, rows), d0, d1)
    o0 = oracle(env, rows)
    rep["b_base"] = {"oracle": o0}
    for r in FORCED:
        for f in FACTORS:
            rs = _rows(env, {r: f})
            o1 = oracle(env, rs)
            p1 = _cv(env, rs, X, lam, k, seed)
            d1 = decide(p1, rs, lam)
            v = score(p1["ids"], d1, rs)
            b0 = score(pred["ids"], d0, rs)      # the unchanged policy scored on the scaled labels
            c = compare(b0, v, d0, d1)
            c["oracle"] = {"coverage_pct": o1["coverage_pct"], "mean_cost_s": o1["mean_cost_s"],
                           "d_cost_pct": 100 * (o1["mean_cost_s"] / o0["mean_cost_s"] - 1),
                           "share_change": {x: o1["share"][x] - o0["share"][x] for x in env["routes"]
                                            if abs(o1["share"][x] - o0["share"][x]) >= 0.05}}
            c["route_set_unchanged"] = o1["coverage_pct"] == o0["coverage_pct"]
            c["chain_threshold"] = v["chain_threshold"]
            if abs(c["oracle"]["d_cost_pct"]) >= FLAG["cost_pct"]:
                c["flagged"].append(f"oracle cost {c['oracle']['d_cost_pct']:+.1f}%")
            rep["b"][f"{r} labels x{f}"] = c
    rep["any_flagged"] = sorted({k for part in ("a", "b") for k, v in rep[part].items() if v["flagged"]})
    return rep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--lam", type=float, default=3e-4)
    for x in ("pool", "router-table", "forced500", "traces"):
        ap.add_argument(f"--{x}")
    a = ap.parse_args()
    from flotilla.rl.learner import embeddings_for
    oc = overlap_check()
    paths = {k.replace("-", "_"): getattr(a, k.replace("-", "_")) for k in ("pool", "router-table", "forced500", "traces")
             if getattr(a, k.replace("-", "_"))}
    env = oc.chain_env(a.dir, sympy=False, **paths)
    d = oc.router_data(a.dir, **{k: v for k, v in paths.items() if k != "traces"})
    rep = run(env, embeddings_for(a.dir, d["ids"], d["texts"]), a.lam)
    with open(a.out, "w") as f:
        json.dump(rep, f, indent=1)
    print(json.dumps({"base": rep["base"], "any_flagged": rep["any_flagged"]}, indent=1))


if __name__ == "__main__":
    main()
