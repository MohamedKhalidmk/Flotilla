"""The service against the local fake Qwen (service/tests/fake_qwen.py), served in-process through the OpenAI client's
http_client: no network, no GPU, nothing outside this repo."""
import importlib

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


def test_final_answer_falls_back_to_raw_text():
    """Checks that a reply with no JSON block comes back as its own text, and the last final_answer block wins.
    Guards against: an empty answer when the model skips the JSON."""
    assert svc.final_answer("  just 42  ") == "just 42"
    assert svc.final_answer('a {"x": 1} then {"final_answer": 7}') == "7"
