# Flotilla service

A FastAPI front for Flotilla: the stage 3 router in front of one Qwen server. Step 1 picks one of 7 routes from the
question; step 2 keeps the answer or runs a second route. Nothing is learned while serving, and the pick is the
policy's mean estimate (no exploration).

- `GET /health` returns `{"ok": true}` while the process is alive; `GET /ready` returns 200 only if Qwen's `/v1/models`
  answers, else 503. `GET /metrics`: Prometheus text (requests, latency, routes, escalations, tokens, router time, round trip to Qwen).
- `/answer` returns 503 `Qwen unavailable` if Qwen cannot be reached, 503 `Busy` with `Retry-After` when a copy already
  has `MAX_IN_FLIGHT` questions, and 504 after `ANSWER_TIMEOUT_S`.
- `POST /answer` takes `{"question": str, "task_type": "math" | "code" | "instruction" | "mc" | null}` and returns
  `{"route", "answer", "tokens_out", "seconds", "routes", "escalated", "p_right"}`. Without `task_type` the question is
  treated as general: the policy was calibrated per task type, so send it when you know it. `options` holds the
  choices of a multiple-choice question.

```bash
curl -s localhost:8000/answer -H 'Content-Type: application/json' -d '{"question": "What is six times seven?"}'
```
```json
{"route": "deep", "answer": "42", "tokens_out": 12, "seconds": 0.004, "routes": ["deep"], "escalated": false, "p_right": null}
```

Environment: `QWEN_URL` (OpenAI-compatible base URL, default `http://localhost:8001/v1`) and `QWEN_MODEL` (the
served model name, default `qwen`; the clusters serve `qwen_w4a16`), `POLICY_PATH` (the router policy; without it every
question takes one plain Deep call), `ROUTER_DIR` (the folder with this repo's `flotilla/`, `prompts/` and `configs/`),
`MAX_TOKENS` (0 keeps each route's own limit), `ANSWER_TIMEOUT_S`, `MAX_IN_FLIGHT`.

The `tools`, `forced_code` and `self_check` routes run programs the model wrote, inside this container. Keep secrets out
of its environment and files, and give it no network beyond Qwen.

The policy file comes from a learner checkpoint: `python -m service.export_policy checkpoint.joblib policy.joblib` (keeps
the fitted heads, drops the training rows).

To publish the router, turn that file into plain numbers: `python -m service.policy_file policy.joblib router/` writes
`router.npz` and `router.json`. `POLICY_PATH` takes either the folder or the joblib file; the folder runs no code when loaded.

Run locally from the repo root against flotilla-deploy's fake Qwen (`dev/fake_qwen/app.py`):

```bash
pip install -r service/requirements.txt
uvicorn --app-dir ../flotilla-deploy/dev/fake_qwen app:app --port 8001 &
QWEN_URL=http://localhost:8001/v1 uvicorn service.app:app --port 8000
```

Tests (no network, a local fake in `service/tests/fake_qwen.py`): `python -m pytest service/tests`.
