"""Flotilla as a web service, first version: one placeholder route (deep), one Qwen server.

    QWEN_URL=http://localhost:8001/v1 uvicorn service.app:app --port 8000
"""
import json
import os
import re
import time

from fastapi import FastAPI
from openai import OpenAI

from service.schemas import AnswerIn, AnswerOut

QWEN_URL = os.environ.get("QWEN_URL", "http://localhost:8001/v1")
MODEL = os.environ.get("QWEN_MODEL", "qwen")   # the served model name (vLLM --served-model-name)

app = FastAPI(title="Flotilla")
client = OpenAI(base_url=QWEN_URL, api_key="none")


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
    return {"ok": True}


@app.post("/answer", response_model=AnswerOut)
def answer(q: AnswerIn) -> AnswerOut:
    t0 = time.time()
    route = pick_route(q.question, q.task_type)
    r = client.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": q.question}])
    text = r.choices[0].message.content or ""
    return AnswerOut(route=route, answer=final_answer(text), tokens_out=r.usage.completion_tokens,
                     seconds=round(time.time() - t0, 3))
