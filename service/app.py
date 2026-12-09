"""Flotilla as a web service, first version: one placeholder route (deep), one Qwen server.

    QWEN_URL=http://localhost:8001/v1 uvicorn service.app:app --port 8000
"""
import json
import os
import re
import time

from fastapi import FastAPI, HTTPException, Request, Response
from openai import APIConnectionError, APIError, OpenAI
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest

from service.schemas import AnswerIn, AnswerOut

QWEN_URL = os.environ.get("QWEN_URL", "http://localhost:8001/v1")
MODEL = os.environ.get("QWEN_MODEL", "qwen")   # the served model name (vLLM --served-model-name)

app = FastAPI(title="Flotilla")

# Prometheus metrics, served on GET /metrics (scraped by the monitoring stack); their own registry, one per app.
REGISTRY = CollectorRegistry()
REQUESTS = Counter("flotilla_requests_total", "HTTP requests", ["path", "status"], registry=REGISTRY)
LATENCY = Histogram("flotilla_request_seconds", "HTTP request time", ["path"], registry=REGISTRY,
                    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120))
ROUTES = Counter("flotilla_route_total", "Questions answered, by the route picked", ["route"], registry=REGISTRY)
PATHS = {"/answer", "/health", "/ready"}   # known paths only, so a scan of random URLs cannot add labels


@app.middleware("http")
async def measure(request: Request, call_next):
    path = request.url.path
    if path == "/metrics":
        return await call_next(request)
    label = path if path in PATHS else "other"
    t0 = time.time()
    response = await call_next(request)
    LATENCY.labels(label).observe(time.time() - t0)
    REQUESTS.labels(label, str(response.status_code)).inc()
    return response


@app.get("/metrics")
def metrics():
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
TIMEOUT_S = 60.0   # per Qwen call; a long Deep answer at 32,768 tokens may need more
client = OpenAI(base_url=QWEN_URL, api_key="none", timeout=TIMEOUT_S, max_retries=1)


def pick_route(question: str, task_type: str | None) -> str:
    """Placeholder until the router is wired in: always Deep."""
    return "deep"


def final_answer(text: str) -> str:
    """The final_answer of the last {...} block in the reply; the raw text if there is none."""
    for block in reversed(re.findall(r"\{[^{}]*\}", text)):
        try:
            return str(json.loads(block)["final_answer"])
        except (ValueError, KeyError):
            continue
    return text.strip()


@app.get("/health")
def health():
    """The process is alive (says nothing about Qwen)."""
    return {"ok": True}


@app.get("/ready")
def ready():
    """Ready to answer: Qwen's /v1/models answers."""
    try:
        client.models.list()
    except APIError:
        raise HTTPException(503, "Qwen unavailable")
    return {"ready": True}


@app.post("/answer", response_model=AnswerOut)
def answer(q: AnswerIn) -> AnswerOut:
    t0 = time.time()
    route = pick_route(q.question, q.task_type)
    try:
        r = client.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": q.question}])
    except APIConnectionError:   # includes APITimeoutError
        raise HTTPException(503, "Qwen unavailable")
    text = r.choices[0].message.content or ""
    ROUTES.labels(route).inc()
    return AnswerOut(route=route, answer=final_answer(text), tokens_out=r.usage.completion_tokens,
                     seconds=round(time.time() - t0, 3))
