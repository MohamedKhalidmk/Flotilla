"""The chain policy: step 1 picks a route from the question alone, step 2 decides "stop" or "escalate to b" from the
question and the step-1 run's signals. Every head is an ensemble of K copies fit on bootstrap samples; Thompson
sampling draws one copy per decision, so exploration shrinks as the copies agree.

- Step-1 heads (per route): P(correct | question embedding) and log1p cost | embedding.
- Flip head (one, shared): P(the step-1 answer is right | embedding, run signals, step-1 route).
- Reward = correct - lam * cost. Step 1 maximizes sampled p - lam * cost; step 2 escalates to b when the sampled
  gain p_b - p_right(a) - lam * cost_b is positive (stage 2's first window: deep, then vote when P(right) < 0.7).
- cost is the run record's "cost" (flotilla.rl.env.with_costs): cost_tokens = tokens_out + 0.18 * tokens_in in the
  tokens unit (the default since 2026-12-12, lam = LAM_TOKENS per token), wall seconds in the seconds unit (lam = LAM
  per second). A record without "cost" falls back to cost_s.

Live weighting and calibration (2026-12-13, after stage 1's first 4 live windows trailed always-deep: the heads,
fit almost only on the offline pool (~790 rows a route against 5 to 260 live), predicted deep 90% right on live math
where it got 62%, forced_code 94% where it got 60%). Both are off on an old pickled policy and on by
live_weighting / calibrate = True:
  - live_weighting: a live row weighs 1; the offline rows of a route share a total weight of offline_total(n_live):
    the live count while it is under OFF_FULL_UNTIL (at least OFF_FLOOR), shrinking linearly to OFF_MIN_FRAC x the
    live count at OFF_MIN_AT live rows and after. The flip head the same, on its own live count.
  - calibrate: after each fit, logit offsets learned from the live rows' out-of-bag predictions (each row predicted
    only by the bootstrap copies that did not draw it), each shrunk toward 0 by n / (n + CAL_SHRINK) and stacked:
    per task type over every route's live rows (the live stream is harder than the pool for every route, so a route
    with few live rows still gets its task type's shift), then per route, then per route x task type; applied to
    every P(right) the step-1 heads and the flip head give."""
import math

import numpy as np

K = 5
LAM = 3e-4           # per second: deep's ~108 s costs 0.032 of a right answer (offline, 1e-3 drops to 91.8%)
# per cost token: the value whose starting policy (offline_policy on chain_env's train ids, seed 0) best matches the
# seconds policy at LAM on the held-out ids: 90.8% of step-1 picks, 97.1% of step-2 escalations (2026-12-12)
LAM_TOKENS = 1.1e-5
INIT_THRESHOLD = 0.7
OFF_FLOOR = 50.0        # live weighting: the offline rows' total weight never falls below this
OFF_FULL_UNTIL = 100    # ... equals the live count up to here
OFF_MIN_AT = 300        # ... shrinks linearly to OFF_MIN_FRAC x the live count at this many live rows
OFF_MIN_FRAC = 0.25
CAL_SHRINK = 20.0       # calibration offsets shrink by n / (n + CAL_SHRINK)


def offline_total(n_live: int) -> float:
    """The offline rows' total weight for a head with n_live live rows."""
    if n_live <= OFF_FULL_UNTIL:
        frac = 1.0
    elif n_live >= OFF_MIN_AT:
        frac = OFF_MIN_FRAC
    else:
        frac = 1.0 - (1.0 - OFF_MIN_FRAC) * (n_live - OFF_FULL_UNTIL) / (OFF_MIN_AT - OFF_FULL_UNTIL)
    return max(OFF_FLOOR, frac * n_live)


def row_weights(live: np.ndarray) -> np.ndarray:
    """Per-row weights: live rows 1, offline rows sharing offline_total(live count)."""
    live = np.asarray(live, bool)
    n_live, n_off = int(live.sum()), int((~live).sum())
    w = np.ones(len(live))
    if n_off:
        w[~live] = offline_total(n_live) / n_off
    return w


def _logit(p):
    p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.asarray(z, float)))


def fit_offset(z: np.ndarray, y: np.ndarray, base: np.ndarray | float = 0.0, iters: int = 25) -> float:
    """The logit offset b minimising the log loss of sigmoid(z + base + b) against y (Newton, b in [-6, 6])."""
    if len(y) == 0:
        return 0.0
    b = 0.0
    for _ in range(iters):
        q = _sigmoid(z + base + b)
        g, h = float(np.sum(q - y)), float(np.sum(q * (1 - q))) + 1e-6
        b = float(np.clip(b - g / h, -6, 6))
        if abs(g / h) < 1e-6:
            break
    return b


def shrink(b: float, n: int) -> float:
    return b * n / (n + CAL_SHRINK)


def lam_for(unit: str, lam: float | None = None) -> float:
    """lam as given, else the default for the cost unit (LAM_TOKENS per token, LAM per second)."""
    if lam is not None:
        return lam
    return LAM_TOKENS if unit == "tokens" else LAM


def signal_vector(rec: dict) -> np.ndarray:
    """A run's signals as 12 numbers (missing as 0): verdict accept/reject/none, verifier attempts, hit_length,
    log1p tokens out and in, model calls, tool calls, self_check rounds, failed, revised."""
    g = lambda k: rec.get(k)
    num = lambda v: 0.0 if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)
    v = g("verifier_verdict")
    return np.array([v == "accept", v == "reject", v not in ("accept", "reject"), num(g("verifier_attempts")),
                     num(g("hit_length")), math.log1p(num(g("tokens_out"))), math.log1p(num(g("tokens_in"))),
                     num(g("model_calls")), num(g("tool_calls")), num(g("self_check_rounds")),
                     num(g("self_check_failed")), num(g("self_check_revised"))], float)


class _Const:
    def __init__(self, v):
        self.v = float(v)

    def predict_proba(self, X):
        return np.column_stack([1 - np.full(len(X), self.v), np.full(len(X), self.v)])

    def predict(self, X):
        return np.full(len(X), self.v)


class Ensemble:
    """K bootstrap copies of a classifier (kind="clf": P(y=1)) or a ridge regressor (kind="reg")."""

    def __init__(self, kind: str = "clf", k: int = K, seed: int = 0, prior: float = 0.5):
        self.kind, self.k, self.seed, self.prior, self.models = kind, k, seed, prior, []

    def fit(self, X: np.ndarray, y: np.ndarray, round_: int = 0, w: np.ndarray | None = None) -> "Ensemble":
        """w: per-row sample weights (None: all 1, exactly the unweighted fit). Keeps each copy's out-of-bag mask."""
        from sklearn.linear_model import LogisticRegression, Ridge
        rng = np.random.default_rng(self.seed * 1000 + round_)
        n = len(y)
        models, oob = [], []     # built aside, then swapped in: readers never see a half-fit ensemble
        for _ in range(self.k):
            if n == 0:
                models.append(_Const(self.prior if self.kind == "clf" else 0.0))
                continue
            idx = rng.integers(0, n, n)
            m = np.ones(n, bool)
            m[idx] = False
            oob.append(m)
            Xb, yb = X[idx], y[idx]
            kw = {} if w is None else {"sample_weight": w[idx]}
            if self.kind == "clf":
                if len(set(yb.tolist())) < 2:
                    models.append(_Const((yb.sum() + self.prior) / (len(yb) + 1)))
                else:
                    models.append(LogisticRegression(max_iter=500).fit(Xb, yb, **kw))
            else:
                models.append(Ridge(alpha=1.0).fit(Xb, yb, **kw) if n >= 5 else _Const(float(np.mean(yb))))
        self.models, self.oob = models, oob
        return self

    def oob_mean(self, X: np.ndarray, rows: np.ndarray) -> np.ndarray:
        """Out-of-bag mean prediction for training rows `rows` (X: those rows' features): each row averaged over the
        copies that did not draw it (all copies when every copy drew it)."""
        a = self.all(X)
        oob = getattr(self, "oob", None)
        if not oob or len(oob) != len(a):
            return a.mean(0)
        M = np.stack([o[rows] for o in oob]).astype(float)
        k = M.sum(0)
        return np.where(k > 0, (a * M).sum(0) / np.maximum(k, 1), a.mean(0))

    def all(self, X: np.ndarray) -> np.ndarray:
        """(k, n): every copy's prediction (the prior before the first fit)."""
        if not self.models:
            return np.full((self.k, len(X)), self.prior if self.kind == "clf" else 0.0)
        if self.kind == "clf":
            return np.stack([m.predict_proba(X)[:, 1] for m in self.models])
        return np.stack([np.asarray(m.predict(X), float) for m in self.models])


class Policy:
    def __init__(self, routes: list[str], lam: float = LAM, k: int = K, seed: int = 0, cost_unit: str = "seconds"):
        """cost_unit only labels what the cost heads and lam are in ("tokens" or "seconds")."""
        self.routes, self.lam, self.k, self.seed, self.cost_unit = list(routes), lam, k, seed, cost_unit
        self.rng = np.random.default_rng(seed)
        self.p = {r: Ensemble("clf", k, seed + i) for i, r in enumerate(self.routes)}
        self.c = {r: Ensemble("reg", k, seed + 100 + i) for i, r in enumerate(self.routes)}
        self.flip = Ensemble("clf", k, seed + 200)
        self.data = {r: [] for r in self.routes}       # (embedding, correct, cost, live, task type)
        self.flip_data = []                             # (features, correct, live, task type, step-1 route)
        self.round = 0
        self.live_weighting, self.calibrate = False, False
        self.cal, self.flip_cal = {}, {}                # {route: {"_": route offset, task: cell offset}}

    # -------------------------------------------------------------- data and fitting
    def flip_features(self, x: np.ndarray, route: str, rec: dict) -> np.ndarray:
        onehot = np.array([route == r for r in self.routes], float)
        return np.concatenate([x, signal_vector(rec), onehot])

    def observe(self, x: np.ndarray, route: str, rec: dict, live: bool = False) -> None:
        """One observed run: step-1 data for its route (its cost: rec["cost"], else cost_s), flip data for its signals.
        live: a run from the live stream (the offline policy's rows are not); its task type is rec["task_type"]."""
        if rec.get("correct") is None:
            return
        cost = rec["cost"] if "cost" in rec else rec.get("cost_s")
        task = rec.get("task_type")
        self.data[route].append((x, bool(rec["correct"]), float(cost or 0.0), bool(live), task))
        self.flip_data.append((self.flip_features(x, route, rec), bool(rec["correct"]), bool(live), task, route))

    @staticmethod
    def _row(d: tuple, n: int) -> tuple:
        """Rows from a policy pickled before 2026-12-13 have no live flag or task: offline, unknown task."""
        return tuple(d) + (False, None, None)[: n - len(d)] if len(d) < n else tuple(d)

    def n_live(self, route: str) -> int:
        return sum(1 for d in self.data[route] if self._row(d, 5)[3])

    def fit(self) -> None:
        self.round += 1
        lw = getattr(self, "live_weighting", False)
        for r in self.routes:
            d = [self._row(t, 5) for t in self.data[r]]
            if d:
                X = np.stack([t[0] for t in d])
                w = row_weights([t[3] for t in d]) if lw else None
                self.p[r].fit(X, np.array([t[1] for t in d], int), self.round, w)
                self.c[r].fit(X, np.log1p(np.array([t[2] for t in d])), self.round, w)
            else:
                self.p[r].fit(np.zeros((0, 1)), np.zeros(0), self.round)
                self.c[r].fit(np.zeros((0, 1)), np.zeros(0), self.round)
        if self.flip_data:
            fd = [self._row(t, 5) for t in self.flip_data]
            w = row_weights([t[2] for t in fd]) if lw else None
            self.flip.fit(np.stack([t[0] for t in fd]), np.array([t[1] for t in fd], int), self.round, w)
        if getattr(self, "calibrate", False):
            self.fit_calibration()

    def fit_calibration(self) -> None:
        """Stacked logit offsets from the live rows' out-of-bag predictions: per task type over all routes ("*"),
        then per route ("_"), then per route x task type, each shrunk toward 0 by n / (n + CAL_SHRINK)."""
        cells = {}
        for r in self.routes:
            d = [(k, self._row(t, 5)) for k, t in enumerate(self.data[r])]
            live = [(k, t) for k, t in d if t[3]]
            if live:
                z = _logit(self.p[r].oob_mean(np.stack([t[0] for _, t in live]), np.array([k for k, _ in live])))
                cells[r] = (z, np.array([t[1] for _, t in live], float), np.array([str(t[4]) for _, t in live]))
        self.cal = self._stack(cells)
        fd = [(k, self._row(t, 5)) for k, t in enumerate(self.flip_data)]
        fcells = {}
        live = [(k, t) for k, t in fd if t[2]]
        if live:
            z = _logit(self.flip.oob_mean(np.stack([t[0] for _, t in live]), np.array([k for k, _ in live])))
            routes = np.array([t[4] for _, t in live])
            for r in self.routes:
                m = routes == r
                if m.any():
                    fcells[r] = (z[m], np.array([t[1] for _, t in live], float)[m],
                                 np.array([str(t[3]) for _, t in live])[m])
        self.flip_cal = self._stack(fcells)

    @staticmethod
    def _stack(cells: dict) -> dict:
        """{"*": {task: b}, route: {"_": b, task: b}} from {route: (logits, y, tasks)}."""
        if not cells:
            return {}
        Z = np.concatenate([c[0] for c in cells.values()])
        Y = np.concatenate([c[1] for c in cells.values()])
        T = np.concatenate([c[2] for c in cells.values()])
        glob = {}
        for t in sorted(set(T.tolist()) - {"None"}):
            m = T == t
            glob[t] = shrink(fit_offset(Z[m], Y[m]), int(m.sum()))
        out = {"*": glob}
        for r, (z, y, tasks) in cells.items():
            g = np.array([glob.get(t, 0.0) for t in tasks])
            b_r = shrink(fit_offset(z, y, base=g), len(y))
            out[r] = {"_": b_r}
            for t in sorted(set(tasks.tolist()) - {"None"}):
                m = tasks == t
                out[r][t] = shrink(fit_offset(z[m], y[m], base=g[m] + b_r), int(m.sum()))
        return out

    def _cal(self, table: dict, route: str, task) -> float:
        if not getattr(self, "calibrate", False) or not table:
            return 0.0
        c = table.get(route) or {}
        g = table.get("*", {}).get(str(task), 0.0) if task is not None else 0.0
        return g + c.get("_", 0.0) + (c.get(str(task), 0.0) if task is not None else 0.0)

    def _adj(self, p, route: str, task, table: dict | None = None):
        b = self._cal(getattr(self, "cal", {}) if table is None else table, route, task)
        return p if b == 0.0 else _sigmoid(_logit(p) + b)

    # -------------------------------------------------------------- decisions
    def _draw(self, ens: Ensemble, X: np.ndarray, explore: bool, rng=None) -> tuple[np.ndarray, np.ndarray]:
        """One Thompson draw (a random copy) or the ensemble mean. rng: the question's own generator (the learner
        gives each question one, so concurrent questions draw the same samples as serial ones); default self.rng."""
        a = ens.all(X)
        pick = a[(rng or self.rng).integers(0, len(a))] if explore else a.mean(0)
        return pick, a.mean(0)

    def route_scores(self, x: np.ndarray, routes=None, explore: bool = True, rng=None, task=None) -> dict:
        """{route: (sampled p, sampled cost, mean p, mean cost)} for one question (cost in the policy's unit); p
        calibrated for the question's task type when calibrate is on."""
        X = x[None, :]
        out = {}
        for r in routes or self.routes:
            p, pm = self._draw(self.p[r], X, explore, rng)
            lc, lcm = self._draw(self.c[r], X, explore, rng)
            out[r] = (float(self._adj(p[0], r, task)), float(np.expm1(max(lc[0], 0))), float(self._adj(pm[0], r, task)),
                      float(np.expm1(max(lcm[0], 0))))
        return out

    def pick(self, x: np.ndarray, allowed=None, explore: bool = True, rng=None, task=None) -> tuple[str, bool]:
        """Step 1: the route with the highest sampled p - lam * cost; explored = it differs from the greedy pick."""
        s = self.route_scores(x, allowed, explore, rng, task)
        best = max(s, key=lambda r: s[r][0] - self.lam * s[r][1])
        greedy = max(s, key=lambda r: s[r][2] - self.lam * s[r][3])
        return best, best != greedy

    def pick_probs(self, x: np.ndarray, allowed=None, task=None, n: int = 400, seed: int = 0) -> dict:
        """P(step 1 picks each route) under Thompson sampling, by Monte Carlo over n draws (every route draws its
        own copy of each head, as route_scores does): the logged propensity for off-policy estimates."""
        routes = list(allowed or self.routes)
        X = x[None, :]
        rng = np.random.default_rng(seed)
        P = np.stack([self._adj(self.p[r].all(X)[:, 0], r, task) for r in routes])          # (routes, k)
        C = np.stack([np.expm1(np.maximum(self.c[r].all(X)[:, 0], 0)) for r in routes])
        ip = rng.integers(0, P.shape[1], (n, len(routes)))
        ic = rng.integers(0, C.shape[1], (n, len(routes)))
        rr = np.arange(len(routes))
        score = P[rr, ip] - self.lam * C[rr, ic]
        best = np.bincount(score.argmax(1), minlength=len(routes)) / n
        return {r: float(b) for r, b in zip(routes, best)}

    def p_right(self, x: np.ndarray, route: str, rec: dict, explore: bool = True, rng=None, task=None) -> float:
        p, _ = self._draw(self.flip, self.flip_features(x, route, rec)[None, :], explore, rng)
        return float(self._adj(p[0], route, task, getattr(self, "flip_cal", {})))

    def escalate(self, x: np.ndarray, route: str, rec: dict, targets: list[str], explore: bool = True,
                 threshold: float | None = None, rng=None, task=None) -> tuple[str, float]:
        """Step 2: "stop" or the target with the largest positive sampled gain p_b - p_right - lam * cost_b.
        threshold (stage 2's first window): escalate to targets[0] when P(right) < threshold. Returns
        (decision, P(right))."""
        pr = self.p_right(x, route, rec, explore, rng, task)
        if threshold is not None:
            return (targets[0] if pr < threshold else "stop"), pr
        s = self.route_scores(x, targets, explore, rng, task)
        gain = {b: s[b][0] - pr - self.lam * s[b][1] for b in targets if b != route}
        if not gain:
            return "stop", pr
        b = max(gain, key=gain.get)
        return (b if gain[b] > 0 else "stop"), pr
