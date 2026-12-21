"""Flotilla as a web service: the stage 3 router in front of one Qwen server.

    QWEN_URL=http://localhost:8001/v1 POLICY_PATH=policy.joblib uvicorn service.app:app --port 8000

Without POLICY_PATH every question takes one plain Deep call (local development without the router's packages).
"""
import asyncio
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, HTTPException, Request, Response
from openai import APIConnectionError, APIError, OpenAI
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest

from service.schemas import AnswerIn, AnswerOut

QWEN_URL = os.environ.get("QWEN_URL", "http://localhost:8001/v1")
MODEL = os.environ.get("QWEN_MODEL", "qwen")   # the served model name (vLLM --served-model-name)
POLICY_PATH = os.environ.get("POLICY_PATH", "")
POLICY_VERSION = os.environ.get("POLICY_VERSION", "none")
MAX_TOKENS = int(os.environ.get("MAX_TOKENS", "0"))              # per model call; 0 keeps each route's own (32,768)
ANSWER_TIMEOUT_S = float(os.environ.get("ANSWER_TIMEOUT_S", "1800"))   # the whole question, both steps
MAX_IN_FLIGHT = int(os.environ.get("MAX_IN_FLIGHT", "64"))       # per copy; more get 503 with Retry-After

app = FastAPI(title="Flotilla")

# Prometheus metrics, served on GET /metrics (scraped by the monitoring stack); their own registry, one per app.
REGISTRY = CollectorRegistry()
REQUESTS = Counter("flotilla_requests_total", "HTTP requests", ["path", "status"], registry=REGISTRY)
LATENCY = Histogram("flotilla_request_seconds", "HTTP request time", ["path"], registry=REGISTRY,
                    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30, 45, 60, 90, 120, 180, 300, 600, 1200, 1800))
ROUTES = Counter("flotilla_route_total", "Questions answered, by the route picked", ["route"], registry=REGISTRY)
STEP1 = Counter("flotilla_step1_route_total", "First route picked", ["route"], registry=REGISTRY)
ESCALATED = Counter("flotilla_escalations_total", "Questions sent to a second route", ["first", "second"], registry=REGISTRY)
NO_ANSWER = Counter("flotilla_no_answer_total", "Questions that ended without a final answer", registry=REGISTRY)
TOKENS = Counter("flotilla_tokens_total", "Model tokens used by /answer", ["direction"], registry=REGISTRY)
DECIDE = Histogram("flotilla_decide_seconds", "Router time per question (embedding and decisions)", registry=REGISTRY,
                   buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5))
PING = Histogram("flotilla_qwen_ping_seconds", "Round trip of a small request to the model server", registry=REGISTRY,
                 buckets=(0.002, 0.005, 0.01, 0.02, 0.03, 0.05, 0.075, 0.1, 0.15, 0.25, 0.5, 1, 2.5, 5))
IN_FLIGHT = Gauge("flotilla_in_flight", "Questions being answered now", registry=REGISTRY)
INFO = Gauge("flotilla_policy_info", "The router policy in use", ["version"], registry=REGISTRY)
INFO.labels(POLICY_VERSION).set(1)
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
TIMEOUT_S = 60.0   # per call of the plain Deep path
client = OpenAI(base_url=QWEN_URL, api_key="none", timeout=TIMEOUT_S, max_retries=1)
workers = ThreadPoolExecutor(MAX_IN_FLIGHT, "answer")   # apart from the pool that serves the health checks
router = None
if POLICY_PATH:
    from service.router import QwenUnavailable, Stage3Router
    router = Stage3Router.load(POLICY_PATH, QWEN_URL, MODEL, MAX_TOKENS)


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
    t0 = time.time()
    try:
        client.with_options(timeout=4, max_retries=0).models.list()
    except APIError:
        raise HTTPException(503, "Qwen unavailable")
    PING.observe(time.time() - t0)
    return {"ready": True}


def plain(q: AnswerIn) -> AnswerOut:
    """One Deep call, no router."""
    t0 = time.time()
    try:
        r = client.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": q.question}])
    except APIConnectionError:   # includes APITimeoutError
        raise HTTPException(503, "Qwen unavailable")
    STEP1.labels("deep").inc()
    ROUTES.labels("deep").inc()
    return AnswerOut(route="deep", answer=final_answer(r.choices[0].message.content or ""), routes=["deep"],
                     tokens_out=r.usage.completion_tokens, seconds=round(time.time() - t0, 3))


def routed(q: AnswerIn) -> AnswerOut:
    t0 = time.time()
    try:
        r = router.answer(q.question, q.task_type, q.options, ANSWER_TIMEOUT_S)
    except QwenUnavailable:
        raise HTTPException(503, "Qwen unavailable")
    except TimeoutError:
        raise HTTPException(504, "No answer in time")
    names = [s["route"] for s in r.steps]
    STEP1.labels(names[0]).inc()
    ROUTES.labels(r.route).inc()
    DECIDE.observe(r.decide_seconds)
    if r.escalated:
        ESCALATED.labels(*names).inc()
    if not r.answer:
        NO_ANSWER.inc()
    tokens_out = sum(s["tokens_out"] for s in r.steps)
    TOKENS.labels("out").inc(tokens_out)
    TOKENS.labels("in").inc(sum(s["tokens_in"] for s in r.steps))
    return AnswerOut(route=r.route, answer=r.answer, tokens_out=tokens_out, seconds=round(time.time() - t0, 3),
                     routes=names, escalated=r.escalated, p_right=r.p_right)


in_flight = 0


@app.post("/answer", response_model=AnswerOut)
async def answer(q: AnswerIn) -> AnswerOut:
    global in_flight
    if in_flight >= MAX_IN_FLIGHT:
        raise HTTPException(503, "Busy", headers={"Retry-After": "5"})
    in_flight += 1
    IN_FLIGHT.set(in_flight)
    try:
        return await asyncio.get_running_loop().run_in_executor(workers, routed if router else plain, q)
    finally:
        in_flight -= 1
        IN_FLIGHT.set(in_flight)
