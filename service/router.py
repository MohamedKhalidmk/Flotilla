"""The stage 3 router behind /answer: step 1 picks a route from the question, step 2 keeps the answer or runs a second
route, as flotilla/rl/learner.py does in stage 3. Decisions use the ensemble mean (no exploration) and nothing is
learned while serving.

ROUTER_DIR holds this repo's flotilla/, prompts/ and configs/; the policy is the file the
release step registers in MLflow (service/export_policy.py)."""
import asyncio
import json
import logging
import os
import sys
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("flotilla")
ROUTER_DIR = Path(os.environ.get("ROUTER_DIR", "/opt/flotilla"))
TASK_TYPES = {"math", "code", "instruction", "science_mc", "general"}
ALIASES = {"mc": "science_mc", "science": "science_mc"}


open_clients: ContextVar[list] = ContextVar("open_clients")   # the model clients of the question being answered


class QwenUnavailable(RuntimeError):
    """The first route got no reply from the model server."""


@dataclass
class Result:
    answer: str
    route: str                      # the route whose answer is returned
    steps: list[dict] = field(default_factory=list)   # one per route run: route, seconds, tokens
    p_right: float | None = None    # the router's estimate that step 1 was right
    decide_seconds: float = 0.0     # embedding and both decisions

    @property
    def escalated(self) -> bool:
        return len(self.steps) > 1


def track_clients() -> None:
    """The research code opens a client per route and never closes it; keep them, so each question closes its own."""
    from flotilla.core import system
    make = system.client_for
    if getattr(make, "tracked", False):
        return

    def client_for(srv):
        client = make(srv)
        open_clients.get().append(client)
        return client
    client_for.tracked = True
    system.client_for = client_for


def norm_task(task_type: str | None) -> str:
    t = ALIASES.get((task_type or "").lower(), (task_type or "").lower())
    return t if t in TASK_TYPES else "general"


def signals(d: dict, calls: int) -> dict:
    """The run signals the step-2 head reads (policy.signal_vector), from Trace.finish()."""
    every = [s for m in d["models"] for s in m["samples"]]
    ver, checks = d.get("verifier") or {}, d.get("self_check") or []
    ans = str(d.get("final_answer") or "").strip()
    return {
        "verifier_verdict": ver.get("verdict"),
        "verifier_attempts": len(ver["attempts"]) if ver.get("attempts") is not None else None,
        "hit_length": any(c.get("finish_reason") == "length" for c in d.get("call_log") or []),
        "tokens_in": sum(int(s.get("tokens_in") or 0) for s in every),
        "tokens_out": sum(int(s.get("tokens_out") or 0) for s in every),
        "model_calls": calls, "tool_calls": len(d.get("tools") or []),
        "self_check_rounds": len(checks),
        "self_check_failed": any(c.get("passed") is False for c in checks) if checks else None,
        "self_check_revised": any(c.get("revised") is not None and str(c["revised"]).strip() != ans for c in checks)
        if checks else None,
    }


class Stage3Router:
    def __init__(self, policy, embed, qwen_url: str, model: str, max_tokens: int = 0):
        """policy: flotilla.rl.policy.Policy; embed: rows -> (n, 384); max_tokens 0 keeps each route's own limit."""
        self.policy, self.embed, self.url, self.model, self.max_tokens = policy, embed, qwen_url, model, max_tokens
        track_clients()

    @classmethod
    def load(cls, policy_path: str, qwen_url: str, model: str, max_tokens: int = 0) -> "Stage3Router":
        add_router_dir()
        import torch
        torch.set_num_threads(1)    # small inputs, and the tools' process limit counts threads
        from flotilla.rl.learner import Embedder
        if Path(policy_path).is_dir():      # router.npz and router.json (service/policy_file.py)
            from service.policy_file import load
            return cls(load(policy_path), Embedder(), qwen_url, model, max_tokens)
        import joblib
        blob = joblib.load(policy_path)
        return cls(blob["policy"] if isinstance(blob, dict) else blob, Embedder(), qwen_url, model, max_tokens)

    def config(self, route: str):
        from flotilla.core import system
        conf = json.loads((ROUTER_DIR / f"configs/systems/qwen_strategy_{route}.json").read_text())
        (name, srv), = conf["servers"].items()
        # retry only "too many requests", quickly: an unreachable model server must fail in seconds, not minutes
        conf["servers"] = {name: {**srv, "url": self.url, "model": self.model,
                                  "retry_policy": {"first_s": 1, "max_s": 5, "tries": 3}}}
        if self.max_tokens:
            conf["max_tokens"] = min(conf.get("max_tokens", self.max_tokens), self.max_tokens)
        return system.SystemConfig(**{k: v for k, v in conf.items() if k not in ("name", "notes")})

    async def run_route(self, question: str, task: str, route: str, options: list[str] | None) -> dict:
        """One route on one question: {route, answer, seconds, failed, **signals}."""
        from flotilla.core import system
        from flotilla.core.trace import Trace
        from flotilla.legacy.router_a import DEFAULT_TABLE
        cfg, n, errors = self.config(route), {"ok": 0}, []

        def after(_server, reply):
            if isinstance(reply, Exception):
                errors.append(reply)
            else:
                n["ok"] += 1
        cfg.after_call = after
        rid = uuid.uuid4().hex[:12]
        tr = Trace(run_id=rid, protocol_version=cfg.protocol_version, benchmark="live", item_id=rid, split="live",
                   prompt_versions={"solver": cfg.prompt_version, "verifier": cfg.verifier_version})
        item = {"item_id": rid, "task": question, "task_type": task, **({"options": options} if options else {})}
        base = DEFAULT_TABLE[task]
        t0 = time.time()
        await system.answer(item, {"router": "stage3", "task_type": task, "models": base["models"],
                                   "tools": base["tools"]}, cfg, tr)
        return {"route": route, "answer": tr.final_answer, "seconds": round(time.time() - t0, 3),
                "failed": n["ok"] == 0 and bool(errors), **signals(tr.finish(), n["ok"])}

    async def _chain(self, question: str, task: str, options: list[str] | None) -> Result:
        t0 = time.time()
        x = self.embed([{"question": question}])[0]
        a, _ = self.policy.pick(x, explore=False, task=task)
        decide = time.time() - t0
        ra = await self.run_route(question, task, a, options)
        if ra["failed"]:
            raise QwenUnavailable(a)
        t0 = time.time()
        targets = [r for r in self.policy.routes if r != a]
        b, p = self.policy.escalate(x, a, ra, targets, explore=False, task=task)
        res = Result(str(ra["answer"] or ""), a, [ra], round(p, 4), decide + time.time() - t0)
        if b != "stop":
            try:
                rb = await self.run_route(question, task, b, options)
            except Exception:  # noqa: BLE001 - there is an answer already; a broken second route must not lose it
                log.exception("second route %s failed", b)
                rb = {"route": b, "answer": None, "seconds": 0.0, "failed": True, "tokens_in": 0, "tokens_out": 0}
            res.steps.append(rb)
            if not rb["failed"] and rb["answer"] not in (None, ""):   # a lost second route keeps the first answer
                res.answer, res.route = str(rb["answer"]), b
        return res

    def answer(self, question: str, task_type: str | None = None, options: list[str] | None = None,
               timeout_s: float = 1800) -> Result:
        """Blocking, one event loop per call: a tool that runs a program must not stall the health checks. Past
        timeout_s the open model calls are cancelled, so the model server stops working on them."""
        async def limited():
            clients = []
            open_clients.set(clients)
            try:
                return await asyncio.wait_for(self._chain(question, norm_task(task_type), options), timeout_s)
            finally:
                await asyncio.gather(*(c.close() for c in clients), return_exceptions=True)
        return asyncio.run(limited())


def add_router_dir() -> None:
    if str(ROUTER_DIR) not in sys.path:
        sys.path.insert(0, str(ROUTER_DIR))
