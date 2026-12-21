"""The service against the local fake Qwen (service/tests/fake_qwen.py), served in-process through the OpenAI client's
http_client: no network, no GPU, nothing outside this repo."""
import importlib

import httpx
import pytest

pytest.importorskip("fastapi")   # the service's own requirements; the research venvs may not have them
from fastapi.testclient import TestClient  # noqa: E402
from openai import OpenAI  # noqa: E402

import service.app as svc  # noqa: E402
from service.tests import fake_qwen  # noqa: E402


@pytest.fixture
def api(monkeypatch):
    qwen = OpenAI(base_url="http://fake-qwen/v1", api_key="none",
                  http_client=TestClient(fake_qwen.app, base_url="http://fake-qwen"))
    monkeypatch.setattr(svc, "client", qwen)
    return TestClient(svc.app)


def test_health(api):
    """Checks that GET /health answers ok.
    Guards against: a service that starts but cannot report itself up."""
    r = api.get("/health")
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_answer_routes_deep_and_reads_final_answer(api):
    """Checks that POST /answer goes to Qwen, takes route deep, and returns the final_answer from the reply's JSON.
    Guards against: the raw reply returned as the answer, or the route or token count lost."""
    r = api.post("/answer", json={"question": "What is six times seven?", "task_type": "math"})
    assert r.status_code == 200
    d = r.json()
    assert d["route"] == "deep" and d["answer"] == "42" and d["tokens_out"] == 12 and d["seconds"] >= 0


@pytest.fixture
def api_down(monkeypatch):
    """The service with Qwen unreachable: every request to it fails to connect (no retry, so no wait)."""
    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)
    qwen = OpenAI(base_url="http://fake-qwen/v1", api_key="none", max_retries=0,
                  http_client=httpx.Client(transport=httpx.MockTransport(refuse)))
    monkeypatch.setattr(svc, "client", qwen)
    return TestClient(svc.app)


def test_answer_is_503_when_qwen_is_unreachable(api_down):
    """Checks that /answer returns 503 "Qwen unavailable" when Qwen cannot be reached.
    Guards against: a 500 traceback sent to the caller when the model server is down."""
    r = api_down.post("/answer", json={"question": "What is six times seven?"})
    assert r.status_code == 503 and r.json() == {"detail": "Qwen unavailable"}


def test_ready_is_503_without_qwen_while_health_stays_ok(api_down):
    """Checks that /ready is 503 when Qwen cannot be reached, while /health stays 200.
    Guards against: a health check that reports ready when no model can answer."""
    r = api_down.get("/ready")
    assert r.status_code == 503 and r.json() == {"detail": "Qwen unavailable"}
    assert api_down.get("/health").status_code == 200


def test_ready_is_200_with_qwen_up(api):
    """Checks that /ready answers 200 when Qwen's /v1/models answers.
    Guards against: a readiness check that never turns ready."""
    r = api.get("/ready")
    assert r.status_code == 200 and r.json() == {"ready": True}


def test_model_name_comes_from_qwen_model(monkeypatch):
    """Checks that QWEN_MODEL sets the model name the service sends to Qwen.
    Guards against: a hard-coded name that a real vLLM server (served as qwen_w4a16) rejects."""
    monkeypatch.setenv("QWEN_MODEL", "qwen_w4a16")
    importlib.reload(svc)
    try:
        monkeypatch.setattr(svc, "client", OpenAI(base_url="http://fake-qwen/v1", api_key="none",
                                                  http_client=TestClient(fake_qwen.app, base_url="http://fake-qwen")))
        fake_qwen.received.clear()
        r = TestClient(svc.app).post("/answer", json={"question": "What is six times seven?"})
        assert r.status_code == 200 and fake_qwen.received[-1]["model"] == "qwen_w4a16"
    finally:
        monkeypatch.delenv("QWEN_MODEL")
        importlib.reload(svc)


def test_metrics_count_requests_latency_and_routes(api):
    """Checks that /metrics reports the request count, the latency histogram and the route picked, by path.
    Guards against: a dashboard with no data because /answer is not counted or the route label is missing."""
    def value(text, name):
        line = next((l for l in text.splitlines() if l.startswith(name + " ")), None)
        return float(line.split()[-1]) if line else 0.0
    before = api.get("/metrics").text
    api.post("/answer", json={"question": "What is six times seven?"})
    r = api.get("/metrics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    after = r.text
    for name in ('flotilla_requests_total{path="/answer",status="200"}', 'flotilla_route_total{route="deep"}',
                 'flotilla_request_seconds_count{path="/answer"}'):
        assert value(after, name) == value(before, name) + 1, name
    assert 'path="/metrics"' not in after


def test_final_answer_falls_back_to_raw_text():
    """Checks that a reply with no JSON block comes back as its own text, and the last final_answer block wins.
    Guards against: an empty answer when the model skips the JSON."""
    assert svc.final_answer("  just 42  ") == "just 42"
    assert svc.final_answer('a {"x": 1} then {"final_answer": 7}') == "7"
