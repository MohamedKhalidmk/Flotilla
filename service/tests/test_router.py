"""The stage 3 router against the fake Qwen over HTTP, with the research code at the pinned commit (ROUTER_DIR) and a
small policy fitted here on made-up rows; the real policy is private and is checked when it is released."""
import socket
import threading
import time

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")
from service import router as rt  # noqa: E402

rt.add_router_dir()
Policy = pytest.importorskip("flotilla.rl.policy", reason="set ROUTER_DIR to the pinned research code").Policy

import uvicorn  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import service.app as svc  # noqa: E402
from service.tests import fake_qwen  # noqa: E402

ROUTES = ["fast", "tools", "deep", "vote", "forced_code", "forced_rules", "self_check"]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def qwen_url():
    port = free_port()
    srv = uvicorn.Server(uvicorn.Config(fake_qwen.app, port=port, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}/v1"
    srv.should_exit = True


def embed(rows):
    return np.ones((len(rows), 8)) / np.sqrt(8)


def policy(first: str, second: str | None) -> Policy:
    """Picks `first`; escalates to `second`, or stops when it is None."""
    pol, x = Policy(ROUTES, lam=1.1e-5, cost_unit="tokens"), embed([0])[0]
    good = {first: 0.75 if second else 1.0}
    if second:
        good[second] = 0.7
    for r in ROUTES:
        for i in range(40):
            pol.data[r].append((x, i < 40 * good.get(r, 0.0), 100.0, False, "math"))
    rec = {"tokens_out": 12, "tokens_in": 9}
    pol.flip_data = [(pol.flip_features(x, first, rec), second is None, False, "math", first) for _ in range(40)]
    pol.fit()
    return pol


@pytest.mark.parametrize("task", sorted(rt.TASK_TYPES))
@pytest.mark.parametrize("route", ROUTES)
def test_every_route_answers(qwen_url, route, task):
    """Checks that each of the 7 routes runs its real flow on every task type and reads the final answer.
    Guards against: a config, prompt or package one of them needs missing from the image (lm-eval was, and only
    instruction questions showed it)."""
    r = rt.Stage3Router(policy(route, None), embed, qwen_url, "qwen").answer("What is six times seven?", task)
    assert (r.answer, r.route, r.escalated) == ("42", route, False)
    assert r.steps[0]["tokens_out"] >= 12 and r.steps[0]["model_calls"] >= 1


def test_escalates_to_a_second_route(qwen_url):
    """Checks that a doubtful first answer is followed by the best other route, whose answer is returned.
    Guards against: serving step 1 only, which is stage 1's behaviour under stage 3's name."""
    r = rt.Stage3Router(policy("fast", "deep"), embed, qwen_url, "qwen").answer("What is six times seven?", "math")
    assert [s["route"] for s in r.steps] == ["fast", "deep"] and r.route == "deep" and r.p_right < 0.5


def test_broken_second_route_keeps_the_first_answer(qwen_url, monkeypatch):
    """Checks that an exception in step 2 returns step 1's answer.
    Guards against: a 500 for a question that already had an answer."""
    r = rt.Stage3Router(policy("fast", "deep"), embed, qwen_url, "qwen")
    run = r.run_route

    async def broken(question, task, route, options):
        if route == "deep":
            raise ModuleNotFoundError("lm_eval")
        return await run(question, task, route, options)
    monkeypatch.setattr(r, "run_route", broken)
    out = r.answer("What is six times seven?", "math")
    assert (out.answer, out.route, [s["route"] for s in out.steps]) == ("42", "fast", ["fast", "deep"])


def test_unreachable_model_server_fails_fast():
    """Checks that a dead model server raises QwenUnavailable within seconds.
    Guards against: the research client's minutes of backoff, or an empty answer sent as a success."""
    t0 = time.time()
    with pytest.raises(rt.QwenUnavailable):
        rt.Stage3Router(policy("deep", None), embed, f"http://127.0.0.1:{free_port()}/v1", "qwen").answer("hi")
    assert time.time() - t0 < 10


def test_max_tokens_caps_every_route(qwen_url):
    """Checks that MAX_TOKENS lowers the limit sent to the model and 0 leaves the route's own.
    Guards against: a load test that says it is capped and is not."""
    for cap, want in ((8192, 8192), (0, 32768)):
        fake_qwen.received.clear()
        rt.Stage3Router(policy("deep", None), embed, qwen_url, "qwen", cap).answer("hi", "math")
        assert {b["max_tokens"] for b in fake_qwen.received} == {want}


def test_model_connections_are_closed(qwen_url, monkeypatch):
    """Checks that every client a question opened is closed when it ends.
    Guards against: sockets left open per question, and errors logged when they are collected later."""
    seen, make = [], rt.open_clients
    r = rt.Stage3Router(policy("fast", "deep"), embed, qwen_url, "qwen")
    chain = r._chain

    async def spy(*a):
        out = await chain(*a)
        seen.extend(make.get())
        return out
    monkeypatch.setattr(r, "_chain", spy)
    r.answer("What is six times seven?", "math")
    assert len(seen) >= 2 and all(c.is_closed() for c in seen)


def test_task_type_names():
    """Checks the accepted task types, their short names, and that anything else is general.
    Guards against: an unknown name reaching the policy's calibration table."""
    assert [rt.norm_task(t) for t in ("mc", "Math", None, "poetry")] == ["science_mc", "math", "general", "general"]


def test_api_reports_both_steps(qwen_url, monkeypatch):
    """Checks /answer and /metrics through the API when the router escalates.
    Guards against: a dashboard that counts one route per question when two ran."""
    monkeypatch.setattr(svc, "router", rt.Stage3Router(policy("fast", "deep"), embed, qwen_url, "qwen"))
    monkeypatch.setattr(svc, "QwenUnavailable", rt.QwenUnavailable, raising=False)
    api = TestClient(svc.app)
    d = api.post("/answer", json={"question": "What is six times seven?", "task_type": "math"}).json()
    assert d["routes"] == ["fast", "deep"] and d["escalated"] and d["route"] == "deep" and d["answer"] == "42"
    text = api.get("/metrics").text
    assert 'flotilla_escalations_total{first="fast",second="deep"} 1.0' in text and "flotilla_in_flight 0.0" in text


def test_busy_copy_says_so(monkeypatch):
    """Checks that a copy at its limit answers 503 with Retry-After at once.
    Guards against: an unbounded queue that hides overload as latency."""
    monkeypatch.setattr(svc, "in_flight", svc.MAX_IN_FLIGHT)
    r = TestClient(svc.app).post("/answer", json={"question": "hi"})
    assert r.status_code == 503 and r.headers["retry-after"] == "5"
