"""A tiny vLLM-shaped stand-in for Qwen: the same address and reply shape, always final_answer "42"."""
from fastapi import FastAPI

app = FastAPI()
received: list[dict] = []   # every request body, for tests


@app.get("/v1/models")
def models():
    return {"object": "list", "data": [{"id": "qwen", "object": "model", "owned_by": "fake"}]}


@app.post("/v1/chat/completions")
def chat(body: dict):
    received.append(body)
    question = body["messages"][-1]["content"]
    text = 'Thinking... {"final_answer": "42", "confidence": 0.9}'
    return {
        "id": "fake-1", "object": "chat.completion", "created": 0, "model": body.get("model", "qwen"),
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": len(question.split()), "completion_tokens": 12,
                  "total_tokens": len(question.split()) + 12},
    }
