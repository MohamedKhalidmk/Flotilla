"""Make the served policy file from a learner checkpoint: the fitted heads only, without the training rows, plus its
expected decisions on fixed vectors so a loaded copy can be checked.

    python -m service.export_policy checkpoint.joblib policy.joblib"""
import sys

from service.router import add_router_dir


def slim(checkpoint: str, out: str) -> dict:
    add_router_dir()
    import joblib
    import numpy as np
    blob = joblib.load(checkpoint)
    pol = blob["policy"]
    X = np.random.default_rng(0).normal(size=(64, 384))
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    picks = [pol.pick(x, explore=False, task="math")[0] for x in X]
    pol.data = {r: [] for r in pol.routes}
    pol.flip_data = []
    for ens in [*pol.p.values(), *pol.c.values(), pol.flip]:
        ens.oob = []
    assert [pol.pick(x, explore=False, task="math")[0] for x in X] == picks
    joblib.dump({"policy": pol, "check": {"seed": 0, "task": "math", "picks": picks}}, out, compress=3)
    return {"routes": pol.routes, "lam": pol.lam, "cost_unit": pol.cost_unit, "fit_round": pol.round}


if __name__ == "__main__":
    print(slim(sys.argv[1], sys.argv[2]))
