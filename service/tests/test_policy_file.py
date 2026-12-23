"""The router's plain-number files decide exactly as the fitted policy they were made from."""
import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")
from service import policy_file as pf  # noqa: E402
from service import router as rt  # noqa: E402

rt.add_router_dir()
Policy = pytest.importorskip("flotilla.rl.policy", reason="set ROUTER_DIR to this repo").Policy
ROUTES = ["fast", "tools", "deep", "vote", "forced_code", "forced_rules", "self_check"]
TASKS = ["math", "code", "instruction", "science_mc"]


@pytest.fixture(scope="module")
def fitted():
    """A policy fitted on made-up questions, calibrated on live rows, with one route that was always right (constant heads)."""
    rng = np.random.default_rng(3)
    pol = Policy(ROUTES, lam=1.1e-5, cost_unit="tokens")
    pol.live_weighting = pol.calibrate = True
    truth = rng.normal(size=(len(ROUTES), 384))
    for i in range(700):
        x = rng.normal(size=384)
        x /= np.linalg.norm(x)
        k = i % len(ROUTES)
        right = ROUTES[k] == "fast" or bool(x @ truth[k] + rng.normal() * 0.3 > -0.2)
        pol.observe(x, ROUTES[k], {"correct": right, "cost": float(rng.integers(100, 60000)), "tokens_in": 200,
                                   "tokens_out": int(rng.integers(5, 9000)), "verifier_verdict": "accept" if right else None, "task_type": TASKS[i % 4]},
                    live=i % 2 == 0)
    pol.fit()
    return pol


def test_loaded_router_decides_the_same(fitted, tmp_path):
    out = pf.save(fitted, tmp_path / "router")
    assert out["weights"] == 5 * (2 * 7 * 385 + 404)
    got = pf.load(tmp_path / "router")
    rng = np.random.default_rng(9)
    for i in range(300):
        x = rng.normal(size=384)
        x /= np.linalg.norm(x)
        t, r = TASKS[i % 4], ROUTES[i % 7]
        a, b = (p.route_scores(x, explore=False, task=t) for p in (fitted, got))
        assert all(np.allclose(a[k], b[k], rtol=1e-9) for k in ROUTES)
        assert fitted.pick(x, explore=False, task=t) == got.pick(x, explore=False, task=t)
        rec = {"tokens_out": i, "tokens_in": 10, "verifier_verdict": "reject"}
        assert np.isclose(fitted.p_right(x, r, rec, explore=False, task=t), got.p_right(x, r, rec, explore=False, task=t))


def test_files_hold_no_python_objects(fitted, tmp_path):
    pf.save(fitted, tmp_path / "r")
    with np.load(tmp_path / "r/router.npz", allow_pickle=False) as z:
        assert all(z[k].dtype == float for k in z.files)
    assert {p.name for p in (tmp_path / "r").iterdir()} == {"router.npz", "router.json"}


def test_changed_file_is_refused(fitted, tmp_path):
    pf.save(fitted, tmp_path / "r")
    p = tmp_path / "r/router.json"
    meta = json.loads(p.read_text())
    meta["cost_weight"] *= 1000
    p.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="differently"):
        pf.load(tmp_path / "r")


def test_service_takes_the_folder(fitted, tmp_path, monkeypatch):
    pytest.importorskip("torch")
    from flotilla.rl import learner
    monkeypatch.setattr(learner, "Embedder", lambda: None)
    pf.save(fitted, tmp_path / "r")
    assert rt.Stage3Router.load(str(tmp_path / "r"), "http://localhost:1/v1", "m").policy.routes == ROUTES
