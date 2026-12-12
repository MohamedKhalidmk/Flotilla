# Sources: bge-small, scikit-learn, tabpfn (docs/reference/REFERENCES.md)
"""Supervised route picker v1 for a route set (configs/route_sets/<name>.json) on a cost table such as
router_train_7.parquet (scripts/colab/overlap_check.py:build_cost_labels). Design from the research cowork, 2026-12-11.

Predict, then pick. For each route, one head predicts P(correct | question) and one predicts cost_s (seconds of GPU per
question; fitted on log seconds, scaled back by smearing). At inference: score = P(correct) - lam * predicted cost_s,
the best-scoring route wins. lam is chosen after training, so one fit serves every lam.

Generality rules:
- Input is the question text only: no task_type, no source or dataset id, no answer. task_type and source are used
  only to report (and source to hold a dataset out).
- One shared frozen encoder, one small head pair per route. Adding or dropping a route is adding or dropping a head
  (Router.add_head / drop_head); the encoder is never retrained. Routes come from the route set file.
- No GPQA: a table with a row whose id or source mentions GPQA is refused (gpqa_check).

Encoder: BAAI/bge-small-en-v1.5 (33M parameters, 384-d CLS embedding, L2-normalised, 512 tokens, MIT licence). Why:
strong on MTEB classification for its size, fast enough on CPU for the service (the router must cost far less than the
cheapest route), and the encoder our bge_lr and knn routers already use, so results compare. Another encoder can be
passed by name (CLS pooling).

Models raced on the same split (train split minus test300; tuned on 5 validation folds of it; scored on test300 only):
- "mlp" (main): per-route MLP heads (one hidden layer of 64, scaled inputs), weight decay tuned per route;
- "lr": logistic regression (P) and ridge regression (log cost) per route, C (ridge alpha = 1/C) tuned per route;
- "tabpfn": TabPFN classifier and regressor per route on the same embeddings (research-only licence: comparison only).
The chosen model is the one with the best out-of-fold utility at the middle lam (validation folds, never test300).
"""
import json
from pathlib import Path

import numpy as np

ENCODER = "BAAI/bge-small-en-v1.5"
LAMS = [0, 0.001, 0.003, 0.01, 0.03, 0.1]
MID_LAM = 0.01
LODO_SOURCES = ["math", "lcb", "mmlu_pro", "ifeval_like"]
TEST_SEED = 20261205
FOLDS = 5
GRIDS = {"mlp": [{"alpha": a} for a in (1e-4, 1e-3, 1e-2)],
         "lr": [{"C": c} for c in (0.1, 1.0, 10.0)],
         "tabpfn": [{}]}
SCORE = "P(correct) - lam * predicted cost_s"


def _ok(v) -> bool:
    return v is not None and v == v


def _true(v) -> bool:
    return _ok(v) and bool(v)


# ---------------------------------------------------------------- inputs

def gpqa_check(table) -> None:
    """Refuses any GPQA row: no GPQA anywhere in training."""
    bad = [r["id"] for r in table.to_dict("records")
           if "gpqa" in str(r["id"]).lower() or "gpqa" in str(r.get("source", "")).lower()]
    if bad:
        raise ValueError(f"GPQA rows in the table ({len(bad)}, e.g. {bad[:3]}): remove them before training")


def embed_texts(texts: list[str], encoder: str = ENCODER, device: str | None = None, bs: int = 64,
                max_len: int = 512) -> np.ndarray:
    """Frozen encoder: CLS vector, L2-normalised (bge pooling)."""
    import torch
    from transformers import AutoModel, AutoTokenizer
    dev = device or ("cuda" if torch.cuda.is_available() else "cpu")
    tok = AutoTokenizer.from_pretrained(encoder)
    model = AutoModel.from_pretrained(encoder).to(dev).eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(texts), bs):
            enc = tok(texts[i:i + bs], truncation=True, max_length=max_len, padding=True, return_tensors="pt").to(dev)
            cls = model(**enc).last_hidden_state[:, 0]
            out.append(torch.nn.functional.normalize(cls, dim=-1).float().cpu().numpy())
    return np.concatenate(out) if out else np.zeros((0, 384), np.float32)


def test300_ids(router_table, pilot153) -> list[str]:
    """The cost-model test set (Colab notebook, 2026-12-05): router_table rows with deep output tokens and wall
    seconds both > 0, minus the 153 pilot questions; 300 drawn with numpy default_rng(20261205), no replacement."""
    import pandas as pd
    rt = router_table if isinstance(router_table, pd.DataFrame) else pd.read_parquet(router_table)
    rt = rt.set_index("id") if "id" in rt else rt
    d = rt[["deep_output_tokens", "deep_wall_seconds"]].dropna()
    d = d[(d.deep_wall_seconds > 0) & (d.deep_output_tokens > 0)]
    pool = np.where(~d.index.isin(list(pilot153)))[0]
    pick = np.random.default_rng(TEST_SEED).choice(pool, 300, replace=False)
    return [d.index[i] for i in pick]


def route_target(rows: list[dict], route: str):
    """(available mask, correct 0/1, cost_s) of one route over rows."""
    m = np.array([_ok(r.get(f"{route}_correct")) and _ok(r.get(f"{route}_cost_s")) for r in rows], bool)
    y = np.array([float(_true(r.get(f"{route}_correct"))) for r in rows])
    c = np.array([float(r[f"{route}_cost_s"]) if _ok(r.get(f"{route}_cost_s")) else np.nan for r in rows])
    return m, y, c


# ---------------------------------------------------------------- heads

class Const:
    """A head for a route whose training labels are all one value."""

    def __init__(self, v):
        self.v = float(v)

    def predict_proba(self, X):
        return np.column_stack([np.full(len(X), 1 - self.v), np.full(len(X), self.v)])

    def predict(self, X):
        return np.full(len(X), self.v)


def _tabpfn_device():
    import os
    if not os.environ.get("TABPFN_TOKEN"):
        raise RuntimeError('TABPFN_TOKEN is not set: os.environ["TABPFN_TOKEN"] = userdata.get("tf") in Colab first')
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"


def make_heads(kind: str, params: dict, seed: int = 0):
    """(classifier, regressor) for one route."""
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    if kind == "mlp":
        from sklearn.neural_network import MLPClassifier, MLPRegressor
        kw = dict(hidden_layer_sizes=(64,), alpha=params["alpha"], max_iter=500, early_stopping=True,
                  n_iter_no_change=20, random_state=seed)
        return make_pipeline(StandardScaler(), MLPClassifier(**kw)), make_pipeline(StandardScaler(), MLPRegressor(**kw))
    if kind == "lr":
        from sklearn.linear_model import LogisticRegression, Ridge
        return (make_pipeline(StandardScaler(), LogisticRegression(C=params["C"], max_iter=5000, random_state=seed)),
                make_pipeline(StandardScaler(), Ridge(alpha=1.0 / params["C"])))
    if kind == "tabpfn":
        dev = _tabpfn_device()
        from tabpfn import TabPFNClassifier, TabPFNRegressor
        return TabPFNClassifier(random_state=seed, device=dev), TabPFNRegressor(random_state=seed, device=dev)
    raise ValueError(f"unknown head kind {kind}: {list(GRIDS)}")


class RouteHead:
    """One route's pair of heads: P(correct) and cost_s (fitted on log seconds, smeared back to seconds)."""

    def __init__(self, route: str, kind: str, params: dict, make=make_heads, seed: int = 0):
        self.route, self.kind, self.params, self._make, self.seed = route, kind, dict(params), make, seed

    def fit(self, X: np.ndarray, y: np.ndarray, cost: np.ndarray) -> "RouteHead":
        clf, reg = self._make(self.kind, self.params, self.seed)
        # too few rows or one class: a constant head (MLP early stopping needs a few rows of each class)
        if len(set(y.tolist())) < 2 or min(int(y.sum()), int(len(y) - y.sum())) < 2:
            self.clf = Const(y.mean() if len(y) else 0.5)
        else:
            self.clf = clf.fit(X, y.astype(int))
        ly = np.log(np.clip(cost, 1e-3, None))
        if len(ly) < 10 or np.allclose(ly, ly[0]):
            self.reg, self.smear = Const(ly.mean() if len(ly) else 0.0), 1.0
        else:
            self.reg = reg.fit(X, ly)
            self.smear = float(np.mean(np.exp(ly - np.asarray(self.reg.predict(X), float))))
        return self

    def p(self, X: np.ndarray) -> np.ndarray:
        P = np.asarray(self.clf.predict_proba(X), float)
        if isinstance(self.clf, Const):
            return P[:, 1]
        classes = list(getattr(self.clf, "classes_", [0, 1]))
        return P[:, classes.index(1)] if 1 in classes else np.zeros(len(X))

    def cost(self, X: np.ndarray) -> np.ndarray:
        return np.exp(np.asarray(self.reg.predict(X), float)) * self.smear


class Router:
    """The frozen encoder's name plus one RouteHead per route (route-set order)."""

    def __init__(self, routes: list[str], kind: str, encoder: str = ENCODER, meta: dict | None = None):
        self.routes, self.kind, self.encoder, self.heads, self.meta = list(routes), kind, encoder, {}, dict(meta or {})

    def add_head(self, route: str, X, y, cost, params: dict | None = None, make=make_heads) -> None:
        """Adds (or refits) one route's heads on its rows; the encoder and the other heads are untouched."""
        self.heads[route] = RouteHead(route, self.kind, params or GRIDS[self.kind][0], make).fit(X, y, cost)
        if route not in self.routes:
            self.routes.append(route)

    def drop_head(self, route: str) -> None:
        self.heads.pop(route, None)
        self.routes = [r for r in self.routes if r != route]

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """P(correct) and predicted cost_s, each n x routes (route order)."""
        return (np.column_stack([self.heads[r].p(X) for r in self.routes]),
                np.column_stack([self.heads[r].cost(X) for r in self.routes]))

    def pick(self, texts: list[str], lam: float | None = None, embed_fn=None) -> list[str]:
        """Routes for new questions (what the service calls): score = P(correct) - lam * cost_s (lam: the saved one
        when omitted)."""
        lam = self.meta.get("lam", MID_LAM) if lam is None else lam
        X = (embed_fn or (lambda t: embed_texts(t, self.encoder)))(list(texts))
        P, C = self.predict(np.asarray(X))
        return pick_routes(P, C, lam, self.routes)


def pick_routes(P, C, lam: float, routes: list[str], available: list[set] | None = None) -> list:
    """argmax of P - lam * C per row; ties to the cheaper predicted route; with available, only those routes."""
    S = P - lam * C
    out = []
    for i in range(len(S)):
        cand = [j for j, r in enumerate(routes) if available is None or r in available[i]]
        out.append(routes[min(cand, key=lambda j: (-S[i, j], C[i, j], j))] if cand else None)
    return out


def fit_router(kind: str, X: np.ndarray, rows: list[dict], routes: list[str], params: dict | None = None,
               make=make_heads, encoder: str = ENCODER) -> Router:
    """One Router: each route's heads fitted on the rows where that route has a verdict and a cost."""
    rt = Router(routes, kind, encoder)
    for r in routes:
        m, y, c = route_target(rows, r)
        rt.add_head(r, X[m], y[m], c[m], (params or {}).get(r), make)
    return rt


# ---------------------------------------------------------------- tuning on validation folds of the train split

def tune(kind: str, X: np.ndarray, rows: list[dict], routes: list[str], folds: int = FOLDS, seed: int = 0,
         make=make_heads) -> tuple[dict, np.ndarray, np.ndarray]:
    """Per route, the grid value with the lowest out-of-fold log loss of the P head (the cost head uses the same
    value); returns (params per route, out-of-fold P and cost, n x routes). The folds are the same for every route."""
    from sklearn.model_selection import KFold
    n = len(rows)
    kf = list(KFold(min(folds, n), shuffle=True, random_state=seed).split(np.arange(n)))
    best, P, C = {}, np.zeros((n, len(routes))), np.zeros((n, len(routes)))
    for j, r in enumerate(routes):
        m, y, c = route_target(rows, r)
        scored = []
        for g in GRIDS[kind]:
            p_oof, c_oof = np.zeros(n), np.zeros(n)
            for a, b in kf:
                a = a[m[a]]
                h = RouteHead(r, kind, g, make).fit(X[a], y[a], c[a])
                p_oof[b], c_oof[b] = h.p(X[b]), h.cost(X[b])
            pp = np.clip(p_oof[m], 1e-6, 1 - 1e-6)
            loss = float(-np.mean(y[m] * np.log(pp) + (1 - y[m]) * np.log(1 - pp))) if m.any() else 0.0
            scored.append((loss, GRIDS[kind].index(g), g, p_oof, c_oof))
        _, _, g, P[:, j], C[:, j] = min(scored, key=lambda s: (s[0], s[1]))
        best[r] = g
    return best, P, C


# ---------------------------------------------------------------- reports

def evaluate(rows: list[dict], picks: list, routes: list[str]) -> dict:
    """Accuracy, mean real cost_s and pick share (%) of one pick per row."""
    n = len(rows)
    right = sum(_true(r.get(f"{p}_correct")) for r, p in zip(rows, picks) if p)
    cost = [float(r[f"{p}_cost_s"]) for r, p in zip(rows, picks) if p and _ok(r.get(f"{p}_cost_s"))]
    return {"n": n, "accuracy": round(100 * right / n, 1) if n else None,
            "mean_cost_s": round(sum(cost) / len(cost), 1) if cost else None,
            "share": {r: round(100 * sum(p == r for p in picks) / n, 1) for r in routes if n and r in picks}}


def oracle(rows: list[dict], routes: list[str]) -> dict:
    """Cheapest correct route per row; accuracy = rows with any right route; mean cost over those rows."""
    picks = []
    for r in rows:
        ok = [x for x in routes if _true(r.get(f"{x}_correct")) and _ok(r.get(f"{x}_cost_s"))]
        picks.append(min(ok, key=lambda x: float(r[f"{x}_cost_s"])) if ok else None)
    return evaluate(rows, picks, routes)


def available(rows: list[dict], routes: list[str]) -> list[set]:
    """Routes with a verdict and a cost on each row (a pick is scored only among these)."""
    return [{x for x in routes if _ok(r.get(f"{x}_correct")) and _ok(r.get(f"{x}_cost_s"))} for r in rows]


def lam_curve(P, C, rows, routes, lams=LAMS) -> dict:
    av = available(rows, routes)
    return {lam: evaluate(rows, pick_routes(P, C, lam, routes, av), routes) for lam in lams}


def baselines(rows, routes) -> dict:
    out = {f"always_{r}": evaluate(rows, [r] * len(rows), routes) for r in ("vote", "deep") if r in routes}
    out["oracle"] = oracle(rows, routes)
    return out


def calibration(P, rows, routes, bins: int = 10) -> dict:
    """Per route: expected calibration error of P(correct) on the rows where the route has a verdict, and the
    reliability table (bin, rows, mean P, observed rate)."""
    out = {}
    edges = np.linspace(0, 1, bins + 1)
    for j, r in enumerate(routes):
        m, y, _ = route_target(rows, r)
        p, yy = P[m, j], y[m]
        tab, ece = [], 0.0
        for k in range(bins):
            sel = (p >= edges[k]) & ((p < edges[k + 1]) if k < bins - 1 else (p <= 1))
            if sel.any():
                tab.append({"bin": f"{edges[k]:.1f}-{edges[k + 1]:.1f}", "n": int(sel.sum()),
                            "mean_p": round(float(p[sel].mean()), 3), "observed": round(float(yy[sel].mean()), 3)})
                ece += sel.sum() / len(p) * abs(p[sel].mean() - yy[sel].mean())
        out[r] = {"ece": round(float(ece), 3), "n": int(m.sum()), "reliability": tab}
    return out


def sensitivity(P, C, rows, routes, lam: float, factors=(0.8, 1.2)) -> list[dict]:
    """Predicted costs times each factor, one route at a time and all together: picks changed and the accuracy and
    real cost change at lam. flag: at least 5% of picks change, accuracy moves 1 point or more, or cost 10% or more."""
    av = available(rows, routes)
    base_p = pick_routes(P, C, lam, routes, av)
    base = evaluate(rows, base_p, routes)
    out = []
    for who in routes + ["all"]:
        for f in factors:
            C2 = C.copy()
            if who == "all":
                C2 *= f
            else:
                C2[:, routes.index(who)] *= f
            p2 = pick_routes(P, C2, lam, routes, av)
            e = evaluate(rows, p2, routes)
            changed = sum(a != b for a, b in zip(base_p, p2))
            da = round((e["accuracy"] or 0) - (base["accuracy"] or 0), 1)
            dc = round((e["mean_cost_s"] or 0) - (base["mean_cost_s"] or 0), 1)
            flag = (changed >= 0.05 * len(rows) or abs(da) >= 1.0
                    or bool(base["mean_cost_s"] and abs(dc) >= 0.1 * base["mean_cost_s"]))
            out.append({"route": who, "factor": f, "picks_changed": changed, "d_accuracy": da, "d_cost_s": dc,
                        "flag": bool(flag)})
    return out


def _curve_lines(curve: dict, base: dict) -> list[str]:
    top = max([e["mean_cost_s"] or 0 for e in curve.values()] + [b["mean_cost_s"] or 0 for b in base.values()]) or 1
    return [f"  lam={lam:<6} cost {e['mean_cost_s'] or 0:7.1f} s "
            f"{'#' * max(1, round(40 * (e['mean_cost_s'] or 0) / top)):<40} acc {e['accuracy'] or 0:5.1f}%"
            for lam, e in curve.items()]


# ---------------------------------------------------------------- the race

def race(table, texts: dict, test_ids, kinds=("mlp", "lr", "tabpfn"), route_set: str = "router_7", embed_fn=None,
         X_by_id: dict | None = None, lams=LAMS, mid_lam: float = MID_LAM, folds: int = FOLDS, lodo=LODO_SOURCES,
         make=make_heads, encoder: str = ENCODER, seed: int = 0) -> dict:
    """Trains every model kind on the train split minus test300 (tuned on its validation folds), scores each on
    test300 only for every lam, chooses the model with the best out-of-fold utility (accuracy - mid_lam * cost) on
    the train split, then for that model: calibration on test300, results by task_type, leave-one-dataset-out, and
    cost sensitivity at mid_lam. Prints everything. Returns {"models", "chosen", "router", ...}.
    X_by_id: id -> embedding (computed with embed_fn, else the encoder, when omitted)."""
    from flotilla.routers import route_set as rs_mod
    gpqa_check(table)
    routes = rs_mod.routes(route_set)
    rows = {r["id"]: r for r in table.to_dict("records")}
    test = list(test_ids)
    missing = [i for i in test if i not in rows]
    if missing:
        raise ValueError(f"{len(missing)} test ids are not in the table")
    ts = set(test)
    train = [i for i, r in rows.items() if r.get("split") == "train" and i not in ts]
    if X_by_id is None:
        ids = list(rows)
        X_by_id = dict(zip(ids, np.asarray((embed_fn or (lambda t: embed_texts(t, encoder)))([texts[i] for i in ids]))))
    Xtr, Xte = np.array([X_by_id[i] for i in train]), np.array([X_by_id[i] for i in test])
    trow, terow = [rows[i] for i in train], [rows[i] for i in test]
    base = baselines(terow, routes)
    print(f"route set {routes}; train {len(train)} (train split minus test300), test300 {len(test)} (never trained or "
          f"tuned on); score = {SCORE}; inputs: question text only ({encoder})")
    print("baselines on test300: " + "; ".join(f"{k} {v['accuracy']}% at {v['mean_cost_s']} s" for k, v in base.items()))
    models, oof_util = {}, {}
    for kind in kinds:
        try:
            params, Po, Co = tune(kind, Xtr, trow, routes, folds, seed, make)
        except RuntimeError as e:         # TabPFN without its token
            print(f"{kind}: skipped ({e})")
            continue
        e_oof = evaluate(trow, pick_routes(Po, Co, mid_lam, routes, available(trow, routes)), routes)
        oof_util[kind] = (e_oof["accuracy"] or 0) / 100 - mid_lam * (e_oof["mean_cost_s"] or 0)
        rt = fit_router(kind, Xtr, trow, routes, params, make, encoder)
        P, C = rt.predict(Xte)
        models[kind] = {"router": rt, "params": params, "curve": lam_curve(P, C, terow, routes, lams), "P": P, "C": C,
                        "oof": e_oof, "oof_utility": round(oof_util[kind], 4)}
        print(f"\n### {kind} on test300 (params tuned per route on the train folds: {params})")
        print("lam | accuracy % | mean cost_s | pick share %")
        for lam, e in models[kind]["curve"].items():
            print(f"{lam} | {e['accuracy']} | {e['mean_cost_s']} | {e['share']}")
        print("accuracy/cost curve:")
        print("\n".join(_curve_lines(models[kind]["curve"], base)))
    if not models:
        raise RuntimeError("no model trained")
    chosen = max(models, key=lambda k: (oof_util[k], -list(kinds).index(k)))
    M = models[chosen]
    print(f"\nchosen: {chosen} (best out-of-fold utility at lam={mid_lam} on the train split: "
          f"{ {k: round(v, 4) for k, v in oof_util.items()} })")
    cal = calibration(M["P"], terow, routes)
    print("calibration on test300 (ECE of P(correct)): " + ", ".join(f"{r} {c['ece']}" for r, c in cal.items()))
    picks = pick_routes(M["P"], M["C"], mid_lam, routes, available(terow, routes))
    per_tt = {}
    for tt in sorted({str(r.get("task_type")) for r in terow}):
        sel = [k for k, r in enumerate(terow) if str(r.get("task_type")) == tt]
        per_tt[tt] = evaluate([terow[k] for k in sel], [picks[k] for k in sel], routes)
    print(f"by task_type (reported only, not a feature), lam={mid_lam}: "
          + "; ".join(f"{t} {e['accuracy']}% at {e['mean_cost_s']} s" for t, e in per_tt.items()))
    lodo_res = {}
    for src in lodo or []:
        held = [i for i, r in rows.items() if r.get("source") == src]
        tr2 = [i for i in train if rows[i].get("source") != src]
        if not held or not tr2:
            continue
        rt2 = fit_router(chosen, np.array([X_by_id[i] for i in tr2]), [rows[i] for i in tr2], routes, M["params"],
                         make, encoder)
        hrow = [rows[i] for i in held]
        P2, C2 = rt2.predict(np.array([X_by_id[i] for i in held]))
        lodo_res[src] = {"n": len(held), "router": lam_curve(P2, C2, hrow, routes, [mid_lam])[mid_lam],
                         **baselines(hrow, routes),
                         "ece": {r: c["ece"] for r, c in calibration(P2, hrow, routes).items()}}
        L = lodo_res[src]
        print(f"leave out {src} ({len(held)} questions, all splits; trained on {len(tr2)}): router "
              f"{L['router']['accuracy']}% at {L['router']['mean_cost_s']} s; always-vote "
              f"{L.get('always_vote', {}).get('accuracy')}%, always-deep {L.get('always_deep', {}).get('accuracy')}%, "
              f"oracle {L['oracle']['accuracy']}% at {L['oracle']['mean_cost_s']} s")
    sens = sensitivity(M["P"], M["C"], terow, routes, mid_lam)
    flagged = sorted({s["route"] for s in sens if s["flag"]})
    print(f"cost sensitivity at lam={mid_lam} (predicted cost x0.8 / x1.2): flagged {flagged or 'none'}")
    for s in sens:
        print(f"  {s['route']} x{s['factor']}: {s['picks_changed']} picks change, accuracy {s['d_accuracy']:+}, "
              f"cost {s['d_cost_s']:+} s{'  FLAG' if s['flag'] else ''}")
    M["router"].meta.update({"route_set": route_set, "score": SCORE, "lam": mid_lam, "params": M["params"],
                             "train_n": len(train), "test_n": len(test), "test_seed": TEST_SEED,
                             "test300": M["curve"], "baselines": base,
                             "calibration_ece": {r: c["ece"] for r, c in cal.items()},
                             "lodo": {s: {"router": v["router"], "oracle": v["oracle"]} for s, v in lodo_res.items()},
                             "sensitivity_flagged": flagged, "inputs": "question text only", "gpqa": "none"})
    return {"models": models, "chosen": chosen, "router": M["router"], "baselines": base, "calibration": cal,
            "lodo": lodo_res, "sensitivity": sens, "by_task_type": per_tt, "train_ids": train}


# ---------------------------------------------------------------- save / load

def save_router(router: Router, out_dir: str) -> Path:
    """<out_dir>/heads.joblib (route -> RouteHead) and router.json (routes, encoder, kind, lam, metrics). Ready for
    MLflow logging (the heads as a joblib artifact or pyfunc, router.json as an artifact); nothing is pushed."""
    import joblib
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    for h in router.heads.values():
        h._make = None                 # the factory is not needed after fitting
    joblib.dump(router.heads, d / "heads.joblib")
    meta = {**router.meta, "routes": router.routes, "kind": router.kind, "encoder": router.encoder}
    (d / "router.json").write_text(json.dumps(meta, indent=1, default=str) + "\n")
    return d


def load_router(out_dir: str) -> Router:
    import joblib
    d = Path(out_dir)
    meta = json.loads((d / "router.json").read_text())
    rt = Router(meta["routes"], meta["kind"], meta["encoder"], meta)
    rt.heads = joblib.load(d / "heads.joblib")
    return rt
