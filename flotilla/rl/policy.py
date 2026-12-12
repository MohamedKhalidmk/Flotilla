"""The chain policy: step 1 picks a route from the question alone, step 2 decides "stop" or "escalate to b" from the
question and the step-1 run's signals. Every head is an ensemble of K copies fit on bootstrap samples; Thompson
sampling draws one copy per decision, so exploration shrinks as the copies agree.

- Step-1 heads (per route): P(correct | question embedding) and log1p cost | embedding.
- Flip head (one, shared): P(the step-1 answer is right | embedding, run signals, step-1 route).
- Reward = correct - lam * cost. Step 1 maximizes sampled p - lam * cost; step 2 escalates to b when the sampled
  gain p_b - p_right(a) - lam * cost_b is positive (stage 2's first window: deep, then vote when P(right) < 0.7).
- cost is the run record's "cost" (flotilla.rl.env.with_costs): cost_tokens = tokens_out + 0.18 * tokens_in in the
  tokens unit (the default since 2026-12-12, lam = LAM_TOKENS per token), wall seconds in the seconds unit (lam = LAM
  per second). A record without "cost" falls back to cost_s."""
import math

import numpy as np

K = 5
LAM = 3e-4           # per second: deep's ~108 s costs 0.032 of a right answer (offline, 1e-3 drops to 91.8%)
# per cost token: the value whose starting policy (offline_policy on chain_env's train ids, seed 0) best matches the
# seconds policy at LAM on the held-out ids: 90.8% of step-1 picks, 97.1% of step-2 escalations (2026-12-12)
LAM_TOKENS = 1.1e-5
INIT_THRESHOLD = 0.7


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

    def fit(self, X: np.ndarray, y: np.ndarray, round_: int = 0) -> "Ensemble":
        from sklearn.linear_model import LogisticRegression, Ridge
        rng = np.random.default_rng(self.seed * 1000 + round_)
        n = len(y)
        models = []      # built aside, then swapped in: readers never see a half-fit ensemble
        for _ in range(self.k):
            if n == 0:
                models.append(_Const(self.prior if self.kind == "clf" else 0.0))
                continue
            idx = rng.integers(0, n, n)
            Xb, yb = X[idx], y[idx]
            if self.kind == "clf":
                if len(set(yb.tolist())) < 2:
                    models.append(_Const((yb.sum() + self.prior) / (len(yb) + 1)))
                else:
                    models.append(LogisticRegression(max_iter=500).fit(Xb, yb))
            else:
                models.append(Ridge(alpha=1.0).fit(Xb, yb) if n >= 5 else _Const(float(np.mean(yb))))
        self.models = models
        return self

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
        self.data = {r: [] for r in self.routes}       # (embedding, correct, cost in the cost unit)
        self.flip_data = []                             # (features, correct)
        self.round = 0

    # -------------------------------------------------------------- data and fitting
    def flip_features(self, x: np.ndarray, route: str, rec: dict) -> np.ndarray:
        onehot = np.array([route == r for r in self.routes], float)
        return np.concatenate([x, signal_vector(rec), onehot])

    def observe(self, x: np.ndarray, route: str, rec: dict) -> None:
        """One observed run: step-1 data for its route (its cost: rec["cost"], else cost_s), flip data for its signals."""
        if rec.get("correct") is None:
            return
        cost = rec["cost"] if "cost" in rec else rec.get("cost_s")
        self.data[route].append((x, bool(rec["correct"]), float(cost or 0.0)))
        self.flip_data.append((self.flip_features(x, route, rec), bool(rec["correct"])))

    def fit(self) -> None:
        self.round += 1
        for r in self.routes:
            d = self.data[r]
            if d:
                X = np.stack([a for a, _, _ in d])
                self.p[r].fit(X, np.array([b for _, b, _ in d], int), self.round)
                self.c[r].fit(X, np.log1p(np.array([c for _, _, c in d])), self.round)
            else:
                self.p[r].fit(np.zeros((0, 1)), np.zeros(0), self.round)
                self.c[r].fit(np.zeros((0, 1)), np.zeros(0), self.round)
        if self.flip_data:
            self.flip.fit(np.stack([a for a, _ in self.flip_data]), np.array([b for _, b in self.flip_data], int),
                          self.round)

    # -------------------------------------------------------------- decisions
    def _draw(self, ens: Ensemble, X: np.ndarray, explore: bool, rng=None) -> tuple[np.ndarray, np.ndarray]:
        """One Thompson draw (a random copy) or the ensemble mean. rng: the question's own generator (the learner
        gives each question one, so concurrent questions draw the same samples as serial ones); default self.rng."""
        a = ens.all(X)
        pick = a[(rng or self.rng).integers(0, len(a))] if explore else a.mean(0)
        return pick, a.mean(0)

    def route_scores(self, x: np.ndarray, routes=None, explore: bool = True, rng=None) -> dict:
        """{route: (sampled p, sampled cost, mean p, mean cost)} for one question (cost in the policy's unit)."""
        X = x[None, :]
        out = {}
        for r in routes or self.routes:
            p, pm = self._draw(self.p[r], X, explore, rng)
            lc, lcm = self._draw(self.c[r], X, explore, rng)
            out[r] = (float(p[0]), float(np.expm1(max(lc[0], 0))), float(pm[0]), float(np.expm1(max(lcm[0], 0))))
        return out

    def pick(self, x: np.ndarray, allowed=None, explore: bool = True, rng=None) -> tuple[str, bool]:
        """Step 1: the route with the highest sampled p - lam * cost; explored = it differs from the greedy pick."""
        s = self.route_scores(x, allowed, explore, rng)
        best = max(s, key=lambda r: s[r][0] - self.lam * s[r][1])
        greedy = max(s, key=lambda r: s[r][2] - self.lam * s[r][3])
        return best, best != greedy

    def p_right(self, x: np.ndarray, route: str, rec: dict, explore: bool = True, rng=None) -> float:
        p, _ = self._draw(self.flip, self.flip_features(x, route, rec)[None, :], explore, rng)
        return float(p[0])

    def escalate(self, x: np.ndarray, route: str, rec: dict, targets: list[str], explore: bool = True,
                 threshold: float | None = None, rng=None) -> tuple[str, float]:
        """Step 2: "stop" or the target with the largest positive sampled gain p_b - p_right - lam * cost_b.
        threshold (stage 2's first window): escalate to targets[0] when P(right) < threshold. Returns
        (decision, P(right))."""
        pr = self.p_right(x, route, rec, explore, rng)
        if threshold is not None:
            return (targets[0] if pr < threshold else "stop"), pr
        s = self.route_scores(x, targets, explore, rng)
        gain = {b: s[b][0] - pr - self.lam * s[b][1] for b in targets if b != route}
        if not gain:
            return "stop", pr
        b = max(gain, key=gain.get)
        return (b if gain[b] > 0 else "stop"), pr
