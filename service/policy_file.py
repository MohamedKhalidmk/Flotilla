"""The served router as plain numbers: router.npz (the heads' weights) and router.json (routes, cost weight, calibration
and a check). Loading it runs no code from the file, unlike a joblib file.

    python -m service.policy_file policy.joblib router/        # joblib from service/export_policy.py -> router/"""
import json
import sys
from pathlib import Path

import numpy as np

from service.router import add_router_dir

ENCODER = "BAAI/bge-small-en-v1.5"
FORMAT = 1


class Linear:
    """One fitted head: x @ w + b, as a probability for a classifier."""

    def __init__(self, w, b):
        self.w, self.b = np.asarray(w, float), float(b)

    def predict(self, X):
        return np.asarray(X, float) @ self.w + self.b

    def predict_proba(self, X):
        p = 1.0 / (1.0 + np.exp(-self.predict(X)))
        return np.column_stack([1.0 - p, p])


def _heads(pol) -> dict:
    return {**{f"p_{r}": pol.p[r] for r in pol.routes}, **{f"c_{r}": pol.c[r] for r in pol.routes}, "flip": pol.flip}


def _numbers(model, kind: str, dim: int) -> tuple[np.ndarray, float]:
    if hasattr(model, "v"):         # a constant head
        b = np.log(model.v / (1.0 - model.v)) if kind == "clf" else model.v
        return np.zeros(dim), float(b)
    if hasattr(model, "w"):
        return model.w, model.b
    return np.ravel(model.coef_).astype(float), float(np.ravel(model.intercept_)[0])


def check_questions(n_flip: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(0)
    X = rng.normal(size=(256, 384))
    return X / np.linalg.norm(X, axis=1, keepdims=True), rng.random((256, n_flip))


def decisions(pol) -> dict:
    """The mean-estimate decisions on fixed vectors: step 1's pick per task type and the step-2 head's estimate."""
    n_flip = 384 + 12 + len(pol.routes)
    X, F = check_questions(n_flip)
    picks = {t: [pol.pick(x, explore=False, task=t)[0] for x in X] for t in ("math", "code", "instruction", "science_mc")}
    return {"picks": picks, "p_right": [float(v) for v in pol.flip.all(F).mean(0)]}


def save(pol, out: str) -> dict:
    d = Path(out)
    d.mkdir(parents=True, exist_ok=True)
    arrays, n = {}, 0
    for name, ens in _heads(pol).items():
        dim = 384 + 12 + len(pol.routes) if name == "flip" else 384
        pairs = [_numbers(m, ens.kind, dim) for m in ens.models]
        if not pairs:
            raise ValueError(f"head {name} was never fitted")
        arrays[f"{name}.w"], arrays[f"{name}.b"] = np.stack([w for w, _ in pairs]), np.array([b for _, b in pairs])
        n += arrays[f"{name}.w"].size + arrays[f"{name}.b"].size
    np.savez_compressed(d / "router.npz", **arrays)
    meta = {"format": FORMAT, "encoder": ENCODER, "routes": pol.routes, "copies": pol.k, "weights": n,
            "cost_unit": pol.cost_unit, "cost_weight": pol.lam, "calibrate": bool(getattr(pol, "calibrate", False)),
            "calibration": getattr(pol, "cal", {}), "calibration_step2": getattr(pol, "flip_cal", {}),
            "check": decisions(pol)}
    (d / "router.json").write_text(json.dumps(meta, indent=1) + "\n")
    load(out)
    return {"weights": n, "routes": pol.routes}


def load(folder: str):
    """The policy from router.npz and router.json; refuses a file whose decisions differ from the recorded ones."""
    add_router_dir()
    from flotilla.rl.policy import Policy
    d = Path(folder)
    meta = json.loads((d / "router.json").read_text())
    if meta["format"] != FORMAT:
        raise ValueError(f"unknown router format {meta['format']}")
    pol = Policy(meta["routes"], lam=meta["cost_weight"], k=meta["copies"], cost_unit=meta["cost_unit"])
    pol.calibrate, pol.cal, pol.flip_cal = meta["calibrate"], meta["calibration"], meta["calibration_step2"]
    with np.load(d / "router.npz", allow_pickle=False) as z:
        for name, ens in _heads(pol).items():
            ens.models = [Linear(w, b) for w, b in zip(z[f"{name}.w"], z[f"{name}.b"])]
    got, want = decisions(pol), meta["check"]
    if got["picks"] != want["picks"] or not np.allclose(got["p_right"], want["p_right"], atol=1e-9):
        raise ValueError("the loaded router decides differently from the saved one")
    return pol


if __name__ == "__main__":
    add_router_dir()
    import joblib
    blob = joblib.load(sys.argv[1])
    print(save(blob["policy"] if isinstance(blob, dict) else blob, sys.argv[2]))
