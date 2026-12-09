# Flotilla service

A FastAPI front for Flotilla. First version: every question takes the Deep route on one Qwen server.

- `GET /health` returns `{"ok": true}` while the process is alive; `GET /ready` returns 200 only if Qwen's `/v1/models`
  answers, else 503. `GET /metrics`: Prometheus text (requests, latency, route picked). `/answer` returns 503 `{"detail": "Qwen unavailable"}` if Qwen cannot be reached (60 s timeout).
- `POST /answer` takes `{"question": str, "task_type": "math" | "code" | "instruction" | "mc" | null}` and returns
  `{"route": str, "answer": str, "tokens_out": int, "seconds": float}`.

```bash
curl -s localhost:8000/answer -H 'Content-Type: application/json' -d '{"question": "What is six times seven?"}'
```
```json
{"route": "deep", "answer": "42", "tokens_out": 12, "seconds": 0.004}
```

Environment: `QWEN_URL` (OpenAI-compatible base URL, default `http://localhost:8001/v1`) and `QWEN_MODEL` (the
served model name, default `qwen`; the clusters serve `qwen_w4a16`).

Run locally from the repo root against flotilla-deploy's fake Qwen (`dev/fake_qwen/app.py`):

```bash
pip install -r service/requirements.txt
uvicorn --app-dir ../flotilla-deploy/dev/fake_qwen app:app --port 8001 &
QWEN_URL=http://localhost:8001/v1 uvicorn service.app:app --port 8000
```

Tests (no network, a local fake in `service/tests/fake_qwen.py`): `python -m pytest service/tests`.
