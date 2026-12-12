"""flotilla/routers/route_picker.py: the supervised route picker v1 on a tiny fake cost table, with a fake embedder."""
import numpy as np
import pandas as pd
import pytest

from flotilla.routers import route_picker as rp

ROUTES = ["fast", "tools", "deep", "vote", "forced_code", "forced_rules", "self_check"]
COST = {"fast": 10, "tools": 20, "deep": 100, "vote": 500, "forced_code": 300, "forced_rules": 50, "self_check": 80}
SRC = [("math", "math", "fast"), ("mmlu_pro", "science_mc", "deep"), ("lcb", "code", "forced_code"),
       ("ifeval_like", "instruction", "forced_rules")]
WORD = {"math": "sum", "mmlu_pro": "element", "lcb": "program", "ifeval_like": "lowercase"}


def _table(n=96):
    rng = np.random.default_rng(0)
    rows = []
    for i in range(n):
        src, tt, good = SRC[i % 4]
        r = {"id": f"q{i}", "source": src, "task_type": tt, "split": "train" if i < 72 else "dev"}
        for k in ROUTES:
            r[f"{k}_correct"] = k == good or (k == "vote" and src != "lcb")
            r[f"{k}_cost_s"] = float(COST[k] * (1 + 0.1 * rng.random()))
        rows.append(r)
    rows[0]["self_check_correct"], rows[0]["self_check_cost_s"] = None, float("nan")   # no API record
    return pd.DataFrame(rows)


TEXTS = {f"q{i}": f"Question {i}: the {WORD[SRC[i % 4][0]]} task" for i in range(96)}
TEST = [f"q{i}" for i in range(72, 96)] + ["q0", "q1", "q2", "q3"]


def _embed(texts):
    rng = np.random.default_rng(1)
    return np.array([[float(w in t) for w in WORD.values()] + list(0.01 * rng.standard_normal(4)) for t in texts])


def _fake_make(kind, params, seed=0):
    """TabPFN stand-in: logistic and ridge heads."""
    return rp.make_heads("lr", {"C": 1.0}, seed) if kind == "tabpfn" else rp.make_heads(kind, params, seed)


def test_pick_scores_p_minus_lam_cost_and_respects_availability():
    """Checks pick_routes: argmax of P(correct) - lam * cost, ties to the cheaper route, only available routes when given.
    Guards against: a picker that ignores cost at lam > 0 or picks a route with no verdict on that question."""
    P = np.array([[0.9, 0.95], [0.5, 0.5]])
    C = np.array([[10.0, 500.0], [20.0, 10.0]])
    assert rp.pick_routes(P, C, 0, ["fast", "vote"]) == ["vote", "vote"]
    assert rp.pick_routes(P, C, 0.001, ["fast", "vote"]) == ["fast", "vote"]
    assert rp.pick_routes(P, C, 0, ["fast", "vote"], [{"fast"}, {"fast", "vote"}]) == ["fast", "vote"]


def test_race_trains_on_train_minus_test_and_reports_everything(monkeypatch, capsys):
    """Checks race on the fake table: question text only, train split minus test ids, three models (TabPFN faked) scored on test ids per lam, a chosen model by out-of-fold utility, calibration, leave-one-dataset-out for the four sources, cost sensitivity flags and baselines.
    Guards against: test questions in training, a model chosen on test300, or a missing part of the report."""
    res = rp.race(_table(), TEXTS, TEST, embed_fn=_embed, folds=3, make=_fake_make)
    assert set(res["models"]) == {"mlp", "lr", "tabpfn"} and res["chosen"] in res["models"]
    assert not set(res["train_ids"]) & set(TEST) and len(res["train_ids"]) == 68
    lr = res["models"]["lr"]["curve"]
    assert list(lr) == rp.LAMS and lr[0]["accuracy"] >= 95.0
    assert lr[0.1]["mean_cost_s"] < res["baselines"]["always_vote"]["mean_cost_s"]
    assert res["baselines"]["oracle"]["accuracy"] == 100.0 and set(res["calibration"]) == set(ROUTES)
    assert set(res["lodo"]) == {"math", "lcb", "mmlu_pro", "ifeval_like"}
    assert len(res["sensitivity"]) == 2 * (len(ROUTES) + 1)
    out = capsys.readouterr().out
    for s in ("baselines on test300", "accuracy/cost curve", "chosen:", "calibration on test300", "leave out lcb",
              "cost sensitivity", "by task_type (reported only"):
        assert s in out


def test_tabpfn_is_skipped_without_its_token(monkeypatch, capsys):
    """Checks that the TabPFN model is skipped with a message when TABPFN_TOKEN is not set, and the race goes on.
    Guards against: a Colab run that dies on a missing secret after the other models trained."""
    monkeypatch.delenv("TABPFN_TOKEN", raising=False)
    res = rp.race(_table(), TEXTS, TEST, kinds=("lr", "tabpfn"), embed_fn=_embed, folds=3, lodo=[])
    assert set(res["models"]) == {"lr"} and "tabpfn: skipped (TABPFN_TOKEN is not set" in capsys.readouterr().out


def test_heads_add_drop_and_save_load_pick_the_same(tmp_path):
    """Checks that dropping and adding one route's head leaves the other heads and the encoder alone, and that save_router / load_router give the same picks and the route config.
    Guards against: a new route needing a full retrain, or a saved router the service cannot load or that routes differently."""
    t = _table()
    rows = t.to_dict("records")
    X = _embed([TEXTS[r["id"]] for r in rows])
    rt = rp.fit_router("lr", X, rows, ROUTES)
    before = rt.heads["deep"]
    rt.drop_head("self_check")
    assert rt.routes == ROUTES[:-1] and rt.predict(X[:3])[0].shape == (3, 6) and rt.heads["deep"] is before
    m, y, c = rp.route_target(rows, "self_check")
    rt.add_head("self_check", X[m], y[m], c[m])
    assert rt.routes == ROUTES and rt.heads["deep"] is before
    rt.meta["lam"] = 0.001
    d = rp.save_router(rt, str(tmp_path / "r"))
    back = rp.load_router(str(d))
    q = [TEXTS["q4"], TEXTS["q5"], TEXTS["q6"], TEXTS["q7"]]
    assert back.pick(q, embed_fn=_embed) == rt.pick(q, embed_fn=_embed) == ["fast", "deep", "forced_code", "forced_rules"]
    assert back.routes == ROUTES and back.encoder == rp.ENCODER and back.meta["lam"] == 0.001


def test_gpqa_rows_are_refused():
    """Checks that a table with a GPQA row (by id or source) is refused before any training.
    Guards against: GPQA questions reaching the router's training data."""
    t = _table()
    t.loc[5, "source"] = "gpqa_diamond"
    with pytest.raises(ValueError, match="GPQA"):
        rp.race(t, TEXTS, TEST, embed_fn=_embed)


def test_test300_ids_reproduce_the_cost_notebook_draw():
    """Checks test300_ids: rows with deep tokens and seconds > 0, pilot questions excluded, 300 drawn with default_rng(20261205) in router-table order.
    Guards against: a different test set than the cost models used, or pilot questions in it."""
    ids = [f"q{i}" for i in range(500)]
    rt = pd.DataFrame({"id": ids, "deep_output_tokens": [0 if i == 7 else 100 for i in range(500)],
                       "deep_wall_seconds": [5.0] * 500})
    pilot = [f"q{i}" for i in range(10, 160)]
    got = rp.test300_ids(rt, pilot)
    keep = [i for i in ids if i != "q7"]
    pool = np.where(~pd.Index(keep).isin(pilot))[0]
    want = [keep[k] for k in np.random.default_rng(20261205).choice(pool, 300, replace=False)]
    assert got == want and len(set(got)) == 300 and not set(got) & set(pilot) and "q7" not in got
