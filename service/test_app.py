"""The service against the fake Qwen from MohamedKhalidmk/flotilla-deploy (dev/fake_qwen/app.py), served in-process:
no network, no GPU. Path from FAKE_QWEN_APP, default ../flotilla-deploy/dev/fake_qwen/app.py next to this repo."""
import importlib.util
import os
from pathlib import Path

import pytest

pytest.importorskip("fastapi")   # the service's own requirements; the research venvs may not have them
from fastapi.testclient import TestClient  # noqa: E402
from openai import OpenAI  # noqa: E402

import service.app as svc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FAKE = Path(os.environ.get("FAKE_QWEN_APP", ROOT.parent / "flotilla-deploy" / "dev" / "fake_qwen" / "app.py"))


@pytest.fixture
def api(monkeypatch):
    if not FAKE.exists():
        pytest.skip(f"fake Qwen not found at {FAKE}; set FAKE_QWEN_APP")
    spec = importlib.util.spec_from_file_location("fake_qwen", FAKE)
    fake = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fake)
    qwen = OpenAI(base_url="http://fake-qwen/v1", api_key="none", http_client=TestClient(fake.app, base_url="http://fake-qwen"))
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


def test_final_answer_falls_back_to_raw_text():
    """Checks that a reply with no JSON block comes back as its own text.
    Guards against: an empty answer when the model skips the JSON."""
    assert svc.final_answer("  just 42  ") == "just 42"
    assert svc.final_answer('a {"x": 1} then {"final_answer": 7}') == "7"
