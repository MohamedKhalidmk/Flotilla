"""API overlap check: run-03's Fast and Deep through an OpenAI-compatible API (OpenRouter), graded as run-03 was.

Everything that decides a run-03 answer comes from Flotilla's own code, not a copy: the solver prompt
(prompts/solver.v1.md through flotilla.core.system.solver_messages and the no-tool wording), the answer parser
(parse_final), the deterministic verifier and its one retry (verify, retry_message, the last 8,000 characters of the
previous turn), and the router-label grader (flotilla.routers.label_loop.grade, instruction rows by RLVR-IFeval's
ground truth as in run-03's graded_pilot labels). Run it from the repo root on the restructure branch:

    pip install -r scripts/colab/requirements.txt
    python scripts/colab/colab_setup.py                 # grader sanity cases first

    import sys; sys.path.insert(0, "scripts/colab")
    import overlap_check as oc
    rows = oc.load_rows("/content/hf/pool/overlap150.parquet")
    tests = oc.load_lcb_tests("/content/hf/pool/lcb_tests.jsonl.gz", rows)
    oc.regrade_run03(rows, tests)                       # gate 0: must reproduce run-03's 300 verdicts exactly
    call = oc.openrouter_call(api_key, oc.ROUTES["fast"])
    rec = oc.answer_question(call, rows[0], "fast")     # one question, one route: the run-03 loop
    rec["correct"] = oc.grade(rows[0], rec["final_answer"], tests)
    print(oc.check_pass(records, rows))                 # the pass rule (PASS_RULE below)

Forced routes (forced_code, forced_sympy, forced_rules, self_check) as the forced-route pilot ran them (2026-11-23):
Flotilla's own `system.answer` with the pilot's config files (configs/systems/qwen_strategy_<route>.json, the same as
the pilot's system.resolved.json), the pilot's items (task and task type only) and the pilot's route dict; only the
server changes (OpenRouter, thinking switch moved to reasoning.enabled by system.openrouter_request). Notebook cell:

    os.environ["OPENROUTER_API_KEY"] = api_key          # read by flotilla.core.system.client_for, never written
    rows = oc.load_rows("/content/hf/pool/forced_pilot153.parquet")
    tests = oc.load_lcb_tests("/content/hf/pool/lcb_tests.jsonl.gz", rows)
    oc.regrade_pilot(rows, tests)                       # gate 0: the pilot's 1,224 stored verdicts reproduce
    recs = await oc.run_forced(rows, "forced_code", tests, out="/content/drive/MyDrive/forced_api.jsonl")
    print(oc.compare_to_pilot(recs, rows))

Whole pool (user, 2026-12-05): `run_pool` runs the 153 pilot questions first on all four routes (printing each
route's agreement with the pilot), then the other 1,297, one resumable jsonl per route, under one total max_cost;
`pool_rows` checks the pool against the pilot first and `check_first` reads the first answer.

This module makes no model call by itself; `openrouter_call` builds the call and `answer_question` uses it.
"""
import asyncio
import contextvars
import gzip
import json
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

from flotilla.core import system
from flotilla.core.trace import Trace
from flotilla.routers.label_loop import assert_grader_sane, grade as label_grade

PROMPT_VERSION = "v1"
VERIFIER_VERSION = "v2"

# run-03's routes (configs/systems/qwen_strategy_fast.json and qwen_strategy_deep.json; test 04 config.yaml).
# n_samples 1 means greedy: flotilla.core.system.answer sends temperature 0.0, not the config's 0.6. No top_p, top_k or
# stop sequences were sent; vLLM's sampling defaults do not change a greedy pick. tools false: no tool schemas, the
# no-tool wording in the system prompt. Verifier v2 with one retry, no LLM check.
ROUTES = {
    "fast": {"temperature": 0.0, "top_p": None, "max_tokens": 32768, "thinking": False, "stop": None, "n_samples": 1,
             "tools": False, "verifier": "v2, deterministic checks only, one retry", "llm_verify": False,
             "run03_request": {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}},
             "openrouter_request": {"reasoning": {"enabled": False}}},
    "deep": {"temperature": 0.0, "top_p": None, "max_tokens": 32768, "thinking": True, "stop": None, "n_samples": 1,
             "tools": False, "verifier": "v2, deterministic checks only, one retry", "llm_verify": False,
             "run03_request": {},
             "openrouter_request": {"reasoning": {"enabled": True}}},
}

# OpenRouter provider pin (user, 2026-12-04: Qwen3.8-27B FP8 via Wafer). Check the provider slug on the model page
# before the first call; require_parameters keeps the request off providers that would drop a parameter.
OPENROUTER = {"base_url": "https://openrouter.ai/api/v1", "model": "qwen/qwen3.8-27b",
              "provider": {"order": ["wafer"], "allow_fallbacks": False, "require_parameters": True,
                           "quantizations": ["fp8"], "data_collection": "deny"}}


# ------------------------------------------------------------------ prompts

def system_prompt(task_type: str) -> str:
    """run-03's system message for a no-tool route: solver.v1 System section, the task-type line, and the TOOL-line
    sentence swapped for the no-tool wording (flotilla.core.system._solve_once with tools false, native tools)."""
    msgs = system.solver_messages("x", task_type, PROMPT_VERSION)
    return system.native_tool_prompt(msgs[0]["content"], PROMPT_VERSION, "No-tool wording")


def messages(row: dict) -> list[dict]:
    """The first call's messages: the system prompt above, then the question text alone as the user turn."""
    return [{"role": "system", "content": system_prompt(row["task_type"])}, {"role": "user", "content": row["question"]}]


# ------------------------------------------------------------------ data

def load_rows(parquet: str) -> list[dict]:
    """overlap150.parquet as a list of dicts; JSON-string columns (options, ground_truth) decoded."""
    import pyarrow.parquet as pq
    rows = pq.read_table(parquet).to_pylist()
    for r in rows:
        for k in ("options", "ground_truth"):
            if isinstance(r.get(k), str) and r[k]:
                r[k] = json.loads(r[k])
    return rows


def load_lcb_tests(path: str, rows: list[dict]) -> dict:
    """{id: tests} for the code questions in rows, from flotilla-pool's lcb_tests.jsonl.gz (all public and private
    LiveCodeBench tests, as run-03 graded them)."""
    want = {r["id"] for r in rows if r["task_type"] == "code"}
    out = {}
    with gzip.open(path, "rt") as f:
        for line in f:
            d = json.loads(line)
            if d["id"] in want:
                out[d["id"]] = d["tests"]
    missing = want - set(out)
    if missing:
        raise ValueError(f"no tests for {sorted(missing)}")
    return out


def item(row: dict, tests: dict | None = None) -> dict:
    """The grader's item: what label_loop.grade reads."""
    it = {"id": row["id"], "task_type": row["task_type"], "task": row["question"], "gold": row.get("gold"),
          "ground_truth": row.get("ground_truth")}
    if row["task_type"] == "code":
        it["tests"] = (tests or {})[row["id"]]
    return it


def grade(row: dict, answer: str | None, tests: dict | None = None) -> bool:
    """run-03's verdict on an answer (pilot grader: math by sympy and format match, science_mc by letter, code by
    every LiveCodeBench test, instruction by RLVR-IFeval's ground truth)."""
    return label_grade(item(row, tests), answer)


def regrade_run03(rows: list[dict], tests: dict | None = None) -> int:
    """Gate 0, before any API call: the grader sanity cases, then run-03's stored Fast and Deep answers regraded here
    must give run-03's verdicts on every row. Raises on any difference; returns the number of verdicts checked."""
    assert_grader_sane()
    bad = []
    for r in rows:
        for route in ROUTES:
            got = grade(r, r[f"run03_{route}_answer"], tests)
            if got is not bool(r[f"run03_{route}_correct"]):
                bad.append(f"{r['id']} {route}: run-03 {r[f'run03_{route}_correct']}, here {got}")
    if bad:
        raise RuntimeError("regrade differs from run-03; fix the environment before any API call:\n  " + "\n  ".join(bad))
    return 2 * len(rows)


# ------------------------------------------------------------------ the run-03 loop for one question

def openrouter_call(api_key: str, route: dict, seed: int | None = None, timeout_s: float = 3600):
    """call(msgs) -> {"content", "reasoning", "finish_reason", "usage", "provider"} for one route through OpenRouter."""
    from openai import OpenAI
    client = OpenAI(base_url=OPENROUTER["base_url"], api_key=api_key, timeout=timeout_s, max_retries=2)
    extra = {"provider": OPENROUTER["provider"], **route["openrouter_request"]}

    def call(msgs: list[dict]) -> dict:
        kw = {"seed": seed} if seed is not None else {}
        r = client.chat.completions.create(model=OPENROUTER["model"], messages=msgs, temperature=route["temperature"],
                                           max_tokens=route["max_tokens"], extra_body=extra, **kw)
        m = r.choices[0].message
        return {"content": m.content or "", "reasoning": getattr(m, "reasoning", None) or "",
                "finish_reason": r.choices[0].finish_reason, "usage": r.usage.model_dump() if r.usage else {},
                "provider": getattr(r, "provider", None)}
    return call


def answer_question(call, row: dict, route: str) -> dict:
    """One question on one route, as run-03 ran it: one solver call, parse the last final_answer JSON block, the
    deterministic verifier (math parses, one valid option letter, the instruction constraint checker; code had no
    public tests in run-03's items, so no code check), and on reject one retry with the previous turn's last 8,000
    characters and verifier.v2's retry message; the retry's answer is kept whatever its verdict."""
    msgs = messages(row)
    task, tt = row["question"], row["task_type"]
    first = call(msgs)
    final, _ = system.parse_final(first["content"])
    v = system.verify(task, tt, final, None, None, None)
    calls, attempts = [first], [{"attempt": 1, "final_answer": final, **v}]
    if v["verdict"] == "reject":
        prev = first["content"][-system.RETRY_PREV_CHARS:] or "(no output)"
        retry_msgs = msgs + [{"role": "assistant", "content": prev},
                             {"role": "user", "content": system.retry_message(VERIFIER_VERSION, final, v)}]
        second = call(retry_msgs)
        final, _ = system.parse_final(second["content"])
        calls.append(second)
        attempts.append({"attempt": 2, "final_answer": final, **system.verify(task, tt, final, None, None, None)})
    usage = [c["usage"] for c in calls]
    return {"id": row["id"], "route": route, "final_answer": final, "calls": len(calls), "attempts": attempts,
            "tokens_in": sum(u.get("prompt_tokens", 0) for u in usage),
            "tokens_out": sum(u.get("completion_tokens", 0) for u in usage),
            "reasoning_tokens": sum((u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0 for u in usage),
            "cost": sum(u.get("cost") or 0 for u in usage), "hit_length": any(c["finish_reason"] == "length" for c in calls),
            "providers": sorted({str(c["provider"]) for c in calls}), "text": [c["content"] for c in calls]}


# ------------------------------------------------------------------ pass rule

# Same-model run-to-run spread: the 153 pilot questions ran Fast, Tools, Deep and Deep+Tools twice with the same W4A16
# model (run-03 on 2026-11-20, the forced-route pilot on 2026-11-23), graded by the same pilot grader. Largest gap in
# right answers between the two runs, over those four routes, per source (of n): AIME 2/17, GSM8K 0/24,
# instructions 6/36, LiveCodeBench 1/12, MATH 2/29, MMLU-Pro 3/35; total 9/153 (Fast). Run-03 itself ran each route
# once, so this is the only same-model repeat. Scaled to 25 questions per source, rounded, at least 1:
PASS_RULE = {
    "max_gap_per_source": {"aime": 3, "gsm8k": 1, "ifeval_like": 4, "lcb": 2, "math": 2, "mmlu_pro": 2},
    "max_gap_total": 9,               # 9 of 153 scaled to 150
    "deep_median_tokens_ratio": (0.7, 1.3),   # API Deep's median output tokens over run-03's: catches capped thinking
    "max_extra_empty_or_cut": 2,      # no final answer or finish_reason length, over run-03's count, per route
    "fast_reasoning_tokens": 0,       # thinking really off on Fast
}


def check_pass(records: list[dict], rows: list[dict]) -> dict:
    """records: answer_question outputs with "correct" added. Applies PASS_RULE to Fast and Deep separately; a route
    passes only if every line passes. Returns the per-source table and the verdict per route."""
    by_id = {r["id"]: r for r in rows}
    out = {}
    for route in ROUTES:
        recs = [x for x in records if x["route"] == route]
        api, ref, n = Counter(), Counter(), Counter()
        for x in recs:
            s = by_id[x["id"]]["source"]
            api[s] += bool(x["correct"])
            ref[s] += bool(by_id[x["id"]][f"run03_{route}_correct"])
            n[s] += 1
        table = {s: {"n": n[s], "api": api[s], "run03": ref[s], "gap": api[s] - ref[s],
                     "allowed": PASS_RULE["max_gap_per_source"][s],
                     "ok": abs(api[s] - ref[s]) <= PASS_RULE["max_gap_per_source"][s]} for s in sorted(n)}
        gap_total = sum(api.values()) - sum(ref.values())
        empty_api = sum(x["final_answer"] is None or x["hit_length"] for x in recs)
        empty_ref = sum(by_id[x["id"]][f"run03_{route}_answer"] is None or by_id[x["id"]][f"run03_{route}_hit_length"]
                        for x in recs)
        checks = {"every_source_within_spread": all(t["ok"] for t in table.values()),
                  "total_within_spread": abs(gap_total) <= PASS_RULE["max_gap_total"],
                  "empty_or_cut": empty_api - empty_ref <= PASS_RULE["max_extra_empty_or_cut"]}
        extra = {"gap_total": gap_total, "empty_or_cut_api": empty_api, "empty_or_cut_run03": empty_ref}
        if route == "deep":
            ratio = (statistics.median(x["tokens_out"] for x in recs)
                     / statistics.median(by_id[x["id"]]["run03_deep_tokens_out"] for x in recs))
            lo, hi = PASS_RULE["deep_median_tokens_ratio"]
            checks["deep_tokens_ratio"] = lo <= ratio <= hi
            extra["deep_median_tokens_ratio"] = round(ratio, 3)
        else:
            rt = sum(x["reasoning_tokens"] for x in recs)
            checks["thinking_off"] = rt == PASS_RULE["fast_reasoning_tokens"]
            extra["fast_reasoning_tokens"] = rt
        out[route] = {"pass": all(checks.values()), "checks": checks, **extra, "by_source": table}
    return out


def summary_by_source(records: list[dict], rows: list[dict]) -> dict:
    """Right answers per source and route, API against run-03, for the report."""
    by_id = {r["id"]: r for r in rows}
    t = defaultdict(lambda: [0, 0, 0])
    for x in records:
        s = by_id[x["id"]]["source"]
        t[(x["route"], s)][0] += bool(x["correct"])
        t[(x["route"], s)][1] += bool(by_id[x["id"]][f"run03_{x['route']}_correct"])
        t[(x["route"], s)][2] += 1
    return {f"{k[0]}/{k[1]}": {"api": v[0], "run03": v[1], "n": v[2]} for k, v in sorted(t.items())}


# ------------------------------------------------------------------ forced routes (the forced-route pilot, 2026-11-23)

FORCED = ("forced_code", "forced_sympy", "forced_rules", "self_check")
PILOT_ROUTES = ("fast", "tools", "deep", "deep_tools") + FORCED
CONFIGS = Path(__file__).resolve().parents[2] / "configs" / "systems"
# Wafer's price for Qwen3.8-27B FP8 on OpenRouter (USD per million tokens, 2026-12-04), for the cost line only.
PRICE_PER_M = {"input": 0.06, "output": 1.96}
# HTTP 429 only: 3, 6, 12, 24, 48, 60, 60 s between 8 tries (user, 2026-12-05); any other error raises at once.
RETRY_429 = {"first_s": 3, "max_s": 60, "tries": 8}
_CALLS = contextvars.ContextVar("forced_calls")


async def _gate(name: str) -> None:
    """Before every call: after a failed call in this question, send nothing more (Flotilla's loop would go on)."""
    acc = _CALLS.get(None)
    if acc is not None and acc["failed"]:
        raise CallFailed(f"not sent after an earlier failure: {acc['failed']}")


class CallFailed(RuntimeError):
    """A model call failed (any error but a 429, or a 429 after every retry): the run stops; nothing is saved for
    the question."""


def _after_call(name: str, r) -> None:
    """Every successful call of the current question: OpenRouter's billed cost and the provider that served it."""
    acc = _CALLS.get(None)
    if acc is None:
        return
    if isinstance(r, BaseException):
        acc["failed"] = acc["failed"] or f"{type(r).__name__}: {r}"[:300]
        return
    u = getattr(r, "usage", None)
    cost = getattr(u, "cost", None)
    if cost is None and hasattr(u, "model_dump"):
        cost = (u.model_dump() or {}).get("cost")
    acc["calls"] += 1
    acc["cost"] += float(cost or 0)
    acc["cost_reported"] += cost is not None
    acc["providers"].add(str(getattr(r, "provider", None)))


def forced_config(route: str, api_key_env: str = "OPENROUTER_API_KEY") -> system.SystemConfig:
    """The pilot's SystemConfig for one forced route, read from the repo's config file (identical to the pilot's
    system.resolved.json apart from the vLLM URL). The one server keeps its name and settings; only where it points
    changes: OpenRouter's URL and model, the Wafer FP8 pin, the key from the environment, and thinking on or off as
    the config sets it (chat_template_kwargs.enable_thinking becomes reasoning.enabled on every call)."""
    if route not in FORCED:
        raise ValueError(f"{route} is not a forced route: {FORCED}")
    conf = json.loads((CONFIGS / f"qwen_strategy_{route}.json").read_text())
    (name, srv), = conf["servers"].items()
    req = dict(srv.get("request") or {})
    req["extra_body"] = {**(req.get("extra_body") or {}), "provider": OPENROUTER["provider"]}
    conf["servers"] = {name: {**srv, "url": OPENROUTER["base_url"], "model": OPENROUTER["model"],
                              "api_key_env": api_key_env, "thinking_switch": "openrouter", "request": req,
                              "retry_policy": RETRY_429}}
    return system.SystemConfig(**{k: v for k, v in conf.items() if k not in ("name", "notes")})


def pilot_item(row: dict) -> dict:
    """What the pilot's items held (forced_tools/items/pilot_pool.jsonl): the task and its type, no options and no
    public tests (so no public-test check in the verifier and no test-based vote), as in run-03."""
    return {"item_id": row["id"], "task": row["question"], "task_type": row["task_type"]}


def pilot_route(task_type: str) -> dict:
    """The route dict smalltest passed to system.answer in the pilot (known task type, the legacy decision table)."""
    from flotilla.legacy.router_a import DEFAULT_TABLE
    r = DEFAULT_TABLE.get(task_type, DEFAULT_TABLE["general"])
    return {"router": "known-task-type", "task_type": task_type, "models": r["models"], "tools": r["tools"]}


def trace_record(d: dict, route: str, acc: dict) -> dict:
    """One finished trace as a record: the final answer and what it cost over every call (answer, tool rounds, rule
    listing, self-check, retry). cost is OpenRouter's billed cost when every call reported one, else the token
    estimate at PRICE_PER_M (cost_source says which)."""
    samples = [s for m in d["models"] for s in m["samples"]]
    ti = sum(s["tokens_in"] for s in samples)
    to = sum(s["tokens_out"] for s in samples)
    est = round(ti / 1e6 * PRICE_PER_M["input"] + to / 1e6 * PRICE_PER_M["output"], 6)
    billed = acc["calls"] > 0 and acc["cost_reported"] == acc["calls"]
    return {"id": d["item_id"], "route": route, "final_answer": d["final_answer"], "tokens_in": ti, "tokens_out": to,
            "model_calls": acc["calls"], "calls": len(d["call_log"]), "tool_calls": len(d["tools"]),
            "hit_length": any(c.get("finish_reason") == "length" for c in d["call_log"]),
            "verifier_verdict": (d.get("verifier") or {}).get("verdict"), "self_check_rounds": len(d["self_check"]),
            "wall_seconds": d["wall_seconds"], "providers": sorted(acc["providers"]),
            "cost": round(acc["cost"], 6) if billed else est, "cost_source": "billed" if billed else "estimate",
            "cost_estimate": est, "trace": d}


async def answer_forced(row: dict, route: str, cfg: system.SystemConfig | None = None) -> dict:
    """One question on one forced route, through flotilla.core.system.answer exactly as the pilot ran it. Flotilla's
    loop records a failed call as an ERROR sample and goes on; here any such sample raises CallFailed, so a failed
    call is never kept as an answer."""
    cfg = cfg or forced_config(route)
    cfg.after_call, cfg.before_call = _after_call, _gate
    acc = {"calls": 0, "cost": 0.0, "cost_reported": 0, "providers": set(), "failed": None}
    tok = _CALLS.set(acc)
    try:
        tr = Trace(run_id=f"api-{route}", protocol_version=cfg.protocol_version,
                   prompt_versions={"solver": cfg.prompt_version, "verifier": cfg.verifier_version},
                   benchmark="pilot_pool", item_id=row["id"], split="dev")
        await system.answer(pilot_item(row), pilot_route(row["task_type"]), cfg, tr)
    finally:
        _CALLS.reset(tok)
    d = tr.finish()
    errors = [s["text"][:300] for m in d["models"] for s in m["samples"] if str(s["text"]).startswith("ERROR")]
    if acc["failed"] or errors:
        raise CallFailed(f"{row['id']} {route}: call failed: {acc['failed'] or errors[0]}")
    return trace_record(d, route, acc)


def load_records(out: str, route: str | None = None) -> list[dict]:
    """Records already written to out (all routes, or one)."""
    p = Path(out)
    if not p.exists():
        return []
    recs = [json.loads(l) for l in open(p) if l.strip()]
    return [r for r in recs if route is None or r["route"] == route]


async def run_forced(rows: list[dict], route: str, tests: dict | None, out: str, concurrency: int = 1,
                     max_cost: float | None = None) -> list[dict]:
    """Every row on one forced route, graded as the pilot labels are (label_loop.grade).
    - out: jsonl path; each finished question is appended and flushed; (id, route) pairs already there are skipped,
      so a rerun resumes.
    - A failed call (any error but a 429, or a 429 after 8 tries with backoff) raises CallFailed and stops the run;
      the question is not written. Finished questions stay in out.
    - max_cost: once the cost of this route's records in out (earlier runs included) reaches it, no new question
      starts; questions already running finish and are written.
    - concurrency: questions at once (default 1; a question's own calls run as Flotilla runs them).
    Prints one line per question: route, id, correct, tokens_out, tool_calls, cost, provider. Returns this route's records."""
    assert_fresh_code()
    cfg = forced_config(route)
    done = {r["id"] for r in load_records(out, route)}
    spent = sum(r.get("cost") or 0 for r in load_records(out, route))
    todo = iter([r for r in rows if r["id"] not in done])
    print(f"{route}: {len(done)} already in {out}, {len(rows) - len(done)} to run, spent so far ${spent:.4f}", flush=True)
    state = {"spent": spent, "stop": False}
    f = open(out, "a")

    async def worker() -> None:
        while not state["stop"]:
            if max_cost is not None and state["spent"] >= max_cost:
                if not state["stop"]:
                    print(f"{route}: max_cost ${max_cost} reached (${state['spent']:.4f}); stopping", flush=True)
                state["stop"] = True
                return
            r = next(todo, None)
            if r is None:
                return
            rec = await answer_forced(r, route, cfg)
            rec["correct"] = grade(r, rec["final_answer"], tests)
            f.write(json.dumps(rec) + "\n")
            f.flush()
            state["spent"] += rec["cost"]
            print(f"{route}  {rec['id']}  correct={rec['correct']}  tokens_out={rec['tokens_out']}  tool_calls={rec['tool_calls']}"
                  f"  cost=${rec['cost']:.4f} ({rec['cost_source']})  provider={','.join(rec['providers'])}", flush=True)

    tasks = [asyncio.create_task(worker()) for _ in range(max(1, concurrency))]
    try:
        await asyncio.gather(*tasks)
    except BaseException:
        state["stop"] = True
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
    finally:
        f.close()
    return load_records(out, route)


def regrade_pilot(rows: list[dict], tests: dict | None = None) -> int:
    """Gate 0 for forced_pilot153: the grader sanity cases, then the pilot's stored answers on all 8 routes regraded
    here must give the stored (regraded 2026-12-05) verdicts. Raises on any difference; returns the count checked."""
    assert_grader_sane()
    bad = []
    for r in rows:
        for route in PILOT_ROUTES:
            got = grade(r, r[f"pilot_{route}_answer"], tests)
            if got is not bool(r[f"pilot_{route}_correct"]):
                bad.append(f"{r['id']} {route}: pilot {r[f'pilot_{route}_correct']}, here {got}")
    if bad:
        raise RuntimeError("regrade differs from the pilot; fix the environment before any API call:\n  " + "\n  ".join(bad))
    return len(PILOT_ROUTES) * len(rows)


def compare_to_pilot(records: list[dict], rows: list[dict]) -> dict:
    """Right answers per route and source, API against the pilot, with tokens and the estimated cost."""
    by_id = {r["id"]: r for r in rows}
    t = defaultdict(lambda: {"api": 0, "pilot": 0, "n": 0})
    tok = defaultdict(lambda: {"api_tokens_out": 0, "pilot_tokens_out": 0, "cost": 0.0})
    for x in records:
        row, rt = by_id[x["id"]], x["route"]
        for key in (f"{rt}/{row['source']}", f"{rt}/all"):
            t[key]["api"] += bool(x["correct"])
            t[key]["pilot"] += bool(row[f"pilot_{rt}_correct"])
            t[key]["n"] += 1
        tok[rt]["api_tokens_out"] += x.get("tokens_out") or 0
        tok[rt]["pilot_tokens_out"] += row[f"pilot_{rt}_tokens_out"] or 0
        tok[rt]["cost"] = round(tok[rt]["cost"] + (x.get("cost") or 0), 4)
    return {"right": dict(sorted(t.items())), "tokens": dict(tok)}


def pilot_cost_estimate(rows: list[dict], routes=FORCED) -> dict:
    """Estimated API cost per route on these rows from the pilot's own token counts (every call it made) at
    PRICE_PER_M; no model call."""
    out = {}
    for rt in routes:
        ti = sum(r[f"pilot_{rt}_tokens_in"] or 0 for r in rows)
        to = sum(r[f"pilot_{rt}_tokens_out"] or 0 for r in rows)
        out[rt] = {"tokens_in": ti, "tokens_out": to,
                   "usd": round(ti / 1e6 * PRICE_PER_M["input"] + to / 1e6 * PRICE_PER_M["output"], 2)}
    out["total_usd"] = round(sum(v["usd"] for v in out.values()), 2)
    return out


# ------------------------------------------------------------------ forced routes on the whole pool (user, 2026-12-05)

POOL_SIZE = 1450
SEED = 20261205


def pool_rows(pool: list[dict], pilot_rows: list[dict]) -> list[dict]:
    """The pool (pool_1450.parquet) checked against the pilot rows before any API call: 1,450 unique ids, no GPQA,
    every pilot id present with the same question, task type, gold and ground truth. Returns the pool rows with a
    'question' field (pool files may call it 'task')."""
    rows = [{**r, "question": r.get("question", r.get("task"))} for r in pool]
    ids = [r["id"] for r in rows]
    bad = []
    if len(ids) != POOL_SIZE or len(set(ids)) != POOL_SIZE:
        bad.append(f"{len(ids)} rows, {len(set(ids))} unique ids; expected {POOL_SIZE}")
    if any("gpqa" in str(r.get("source", "")).lower() or "gpqa" in r["id"].lower() for r in rows):
        bad.append("GPQA rows in the pool")
    by_id = {r["id"]: r for r in rows}
    for p in pilot_rows:
        q = by_id.get(p["id"])
        if q is None:
            bad.append(f"{p['id']}: pilot id not in the pool")
            continue
        for k in ("question", "task_type", "gold", "ground_truth"):
            if (q.get(k) or None) != (p.get(k) or None):
                bad.append(f"{p['id']}: {k} differs between the pool and the pilot")
    if bad:
        raise RuntimeError("pool check failed; no API call made:\n  " + "\n  ".join(bad[:20]))
    return rows


def check_first(rec: dict) -> list[str]:
    """What looks wrong in the first API answer (an empty list means go on): no answer, cut at the cap, a provider
    other than Wafer, no billed cost, and for forced_code no tool call or no model call after the tool round (the
    round where Flotilla sends the reasoning back)."""
    odd = []
    if not (rec.get("final_answer") or "").strip():
        odd.append("no final answer")
    if rec.get("hit_length"):
        odd.append("a call hit the token cap")
    if not rec.get("providers") or any("wafer" not in p.lower() for p in rec["providers"]):
        odd.append(f"provider is not Wafer: {rec.get('providers')}")
    if rec.get("cost_source") != "billed":
        odd.append("OpenRouter reported no cost on some call")
    if rec["route"] == "forced_code" and (rec.get("tool_calls", 0) < 1 or rec.get("model_calls", 0) < 2):
        odd.append(f"forced_code made {rec.get('tool_calls')} tool calls and {rec.get('model_calls')} model calls; "
                   "expected a tool round and a call after it")
    return odd


def _kappa(a: list[bool], b: list[bool]) -> float | None:
    n = len(a)
    if not n:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return None if pe == 1 else round((po - pe) / (1 - pe), 3)


def _median_ci(xs: list[float], b: int = 1000, seed: int = SEED) -> tuple:
    import random
    if not xs:
        return None, None, None
    rng = random.Random(seed)
    meds = sorted(statistics.median(rng.choices(xs, k=len(xs))) for _ in range(b))
    return round(statistics.median(xs), 3), round(meds[int(0.025 * b)], 3), round(meds[int(0.975 * b) - 1], 3)


def pilot_agreement(records: list[dict], pilot_rows: list[dict], route: str, min_n: int = 15) -> dict:
    """One route's API records on the pilot questions against the pilot (GPU, W4A16): verdict agreement and Cohen's
    kappa; API/GPU output-token ratio per question (median, bootstrap 95% CI, 1,000 resamples, fixed seed), overall and
    by task type (types with fewer than min_n questions flagged); tool-call ratio (API total / GPU total)."""
    by_id = {r["id"]: r for r in pilot_rows}
    recs = [x for x in records if x["route"] == route and x["id"] in by_id]

    def block(rs):
        api = [bool(x["correct"]) for x in rs]
        gpu = [bool(by_id[x["id"]][f"pilot_{route}_correct"]) for x in rs]
        ratio = [x["tokens_out"] / by_id[x["id"]][f"pilot_{route}_tokens_out"] for x in rs
                 if by_id[x["id"]][f"pilot_{route}_tokens_out"]]
        tg = sum(by_id[x["id"]][f"pilot_{route}_tool_calls"] or 0 for x in rs)
        ta = sum(x.get("tool_calls") or 0 for x in rs)
        med, lo, hi = _median_ci(ratio)
        out = {"n": len(rs), "api_right": sum(api), "gpu_right": sum(gpu),
               "agree": round(sum(x == y for x, y in zip(api, gpu)) / len(rs), 3) if rs else None,
               "kappa": _kappa(api, gpu), "token_ratio_median": med, "token_ratio_ci": [lo, hi],
               "tool_calls_api": ta, "tool_calls_gpu": tg, "tool_call_ratio": round(ta / tg, 3) if tg else None}
        if len(rs) < min_n:
            out["small_n"] = True
        return out

    types = sorted({by_id[x["id"]]["task_type"] for x in recs})
    return {"route": route, "all": block(recs),
            "by_task_type": {t: block([x for x in recs if by_id[x["id"]]["task_type"] == t]) for t in types}}


def print_agreement(a: dict) -> None:
    def line(name, b):
        flag = "  (n<15)" if b.get("small_n") else ""
        return (f"  {name:<12} n={b['n']:<4} API {b['api_right']} / GPU {b['gpu_right']}  agree={b['agree']}  "
                f"kappa={b['kappa']}  tokens API/GPU median={b['token_ratio_median']} CI={b['token_ratio_ci']}  "
                f"tool calls {b['tool_calls_api']}/{b['tool_calls_gpu']} ratio={b['tool_call_ratio']}{flag}")
    print(f"{a['route']} on the pilot 153 (API vs GPU pilot):")
    print(line("all", a["all"]))
    for t, b in a["by_task_type"].items():
        print(line(t, b))


def route_out(out_dir: str, route: str) -> str:
    return str(Path(out_dir) / f"forced_api_{route}.jsonl")


def spent(out_dir: str, routes=FORCED) -> float:
    return sum(r.get("cost") or 0 for rt in routes for r in load_records(route_out(out_dir, rt), rt))


async def run_pool(pool: list[dict], pilot_rows: list[dict], tests: dict | None, out_dir: str, max_cost: float,
                   routes=FORCED) -> dict:
    """All forced routes on the whole pool: the pilot's 153 first for every route (then that route's agreement with
    the pilot), then the remaining questions for every route. One jsonl per route in out_dir (resumable). max_cost
    caps the total over all routes and files (earlier runs included); the run stops cleanly once it is reached."""
    pilot_ids = {r["id"] for r in pilot_rows}
    rest = [r for r in pool if r["id"] not in pilot_ids]
    stats = {}
    for phase, rows in (("pilot", pilot_rows), ("rest", rest)):
        for rt in routes:
            left = max_cost - spent(out_dir, [x for x in routes if x != rt])
            recs = await run_forced(rows, rt, tests, route_out(out_dir, rt), concurrency=1, max_cost=left)
            if phase == "pilot":
                stats[rt] = pilot_agreement(recs, pilot_rows, rt)
                print_agreement(stats[rt])
            if spent(out_dir, routes) >= max_cost:
                print(f"total max_cost ${max_cost} reached (${spent(out_dir, routes):.2f}); stopped in phase {phase}")
                return {"stopped": True, "phase": phase, "route": rt, "pilot_stats": stats}
    return {"stopped": False, "pilot_stats": stats, "spent": round(spent(out_dir, routes), 4)}


# ------------------------------------------------------------------ stale code check (2026-12-11)
def stale_modules() -> list[str]:
    """Loaded flotilla modules (and this one) whose functions differ from their files on disk. Python imports a
    module once: a git pull in a running Colab kernel changes the files but not the code that runs, and reloading
    overlap_check alone leaves flotilla.core.* as it was. That is how the forced_rules rerun of 2026-12-11 ran the
    rules step without its multiple-choice drop. A function replaced on purpose (a notebook patch from another module)
    is not counted."""
    import inspect
    import sys
    bad = []
    for name, mod in list(sys.modules.items()):
        if not (name == "flotilla" or name.startswith("flotilla.") or name == __name__):
            continue
        f = getattr(mod, "__file__", None)
        if not f or not f.endswith(".py") or not Path(f).exists():
            continue
        try:
            disk = compile(Path(f).read_text(), f, "exec")
        except SyntaxError:
            bad.append(name)
            continue
        want = {c.co_name: c.co_code for c in disk.co_consts if hasattr(c, "co_code")}
        for fn_name, code in want.items():
            if fn_name.startswith("<") or fn_name.startswith("__"):   # <lambda>, __annotate__ (Python 3.14)
                continue
            have = getattr(mod, fn_name, None)
            if have is None:
                bad.append(f"{name}.{fn_name} (missing)")
                continue
            have = inspect.unwrap(have) if callable(have) else have   # decorators (contextmanager, no_grad) wrap it
            if (inspect.isfunction(have) and have.__module__ == name and have.__code__.co_name == fn_name
                    and have.__code__.co_code != code):
                bad.append(f"{name}.{fn_name}")
    return bad


def assert_fresh_code() -> None:
    """Stops before any API call when stale_modules() finds code that differs from disk."""
    bad = stale_modules()
    if bad:
        raise RuntimeError("the code running is not the code on disk (pulled after import?); restart the runtime and "
                           "import again. Stale: " + ", ".join(bad[:10]))


# ------------------------------------------------------------------ fixed runner (from the Colab notebook, 2026-12-08)
# Fix 1: "ERROR None" is not a failed call: when self_check's check step returns no program, Flotilla writes that text
#        and carries on (the GPU pilot did the same). Only real errors count as failures.
# Fix 2: a failed question is retried 3 times (waits 10, 30, 60 s); if it still fails it goes to
#        forced_api_<route>_failed.jsonl and the run moves on. 5 failures in a row = a setup problem: the run stops.
RETRY_WAITS = (0, 10, 30, 60)
MAX_FAILED_IN_A_ROW = 5


async def answer_forced_fixed(row: dict, route: str, cfg: system.SystemConfig | None = None) -> dict:
    """answer_forced with fix 1: an "ERROR None" sample is not a failure."""
    cfg = cfg or forced_config(route)
    cfg.after_call, cfg.before_call = _after_call, _gate
    acc = {"calls": 0, "cost": 0.0, "cost_reported": 0, "providers": set(), "failed": None}
    tok = _CALLS.set(acc)
    try:
        tr = Trace(run_id=f"api-{route}", protocol_version=cfg.protocol_version,
                   prompt_versions={"solver": cfg.prompt_version, "verifier": cfg.verifier_version},
                   benchmark="pilot_pool", item_id=row["id"], split="dev")
        await system.answer(pilot_item(row), pilot_route(row["task_type"]), cfg, tr)
    finally:
        _CALLS.reset(tok)
    d = tr.finish()
    errors = [s["text"][:300] for m in d["models"] for s in m["samples"]
              if str(s["text"]).startswith("ERROR") and str(s["text"]).strip() != "ERROR None"]
    if acc["failed"] or errors:
        raise CallFailed(f"{row['id']} {route}: call failed: {acc['failed'] or errors[0]}")
    return trace_record(d, route, acc)


async def answer_with_retries(row: dict, route: str, cfg: system.SystemConfig, waits=None) -> dict:
    """answer_forced_fixed, tried len(waits) times with those waits (seconds) before each try (RETRY_WAITS)."""
    waits, last = waits or RETRY_WAITS, None
    for i, wait in enumerate(waits):
        if wait:
            await asyncio.sleep(wait)
        try:
            return await answer_forced_fixed(row, route, cfg)
        except CallFailed as e:
            last = e
            print(f"  {route} {row['id']}: try {i + 1}/{len(waits)} failed: {str(e)[:150]}", flush=True)
    raise last


async def run_forced_fixed(rows: list[dict], route: str, tests: dict | None, out: str, concurrency: int = 1,
                           max_cost: float | None = None) -> list[dict]:
    """run_forced with fixes 1 and 2, one question at a time (concurrency is accepted and ignored): resumable, a
    question that fails every try goes to <out>_failed.jsonl, 5 in a row stop the run, max_cost caps this route's
    total in out (earlier runs included). Returns this route's records."""
    assert_fresh_code()
    cfg = forced_config(route)
    done = {r["id"] for r in load_records(out, route)}
    spent_now = sum(r.get("cost") or 0 for r in load_records(out, route))
    todo = [r for r in rows if r["id"] not in done]
    failed_path = out.replace(".jsonl", "_failed.jsonl")
    print(f"{route}: {len(done)} already done, {len(todo)} to run, spent so far ${spent_now:.4f}", flush=True)
    skipped, in_a_row = 0, 0
    with open(out, "a") as f, open(failed_path, "a") as ff:
        for r in todo:
            if max_cost is not None and spent_now >= max_cost:
                print(f"{route}: max_cost ${max_cost:.2f} reached (${spent_now:.4f}); stopping", flush=True)
                break
            try:
                rec = await answer_with_retries(r, route, cfg)
            except CallFailed as e:
                skipped += 1
                in_a_row += 1
                ff.write(json.dumps({"id": r["id"], "route": route, "error": str(e)[:500]}) + "\n")
                ff.flush()
                print(f"{route}  {r['id']}  SKIPPED after {len(RETRY_WAITS)} tries (saved to {Path(failed_path).name})",
                      flush=True)
                if in_a_row >= MAX_FAILED_IN_A_ROW:
                    raise RuntimeError(f"{route}: {in_a_row} questions failed in a row, looks like a setup problem; "
                                       f"last error: {e}")
                continue
            in_a_row = 0
            rec["correct"] = grade(r, rec["final_answer"], tests)
            f.write(json.dumps(rec) + "\n")
            f.flush()
            spent_now += rec["cost"]
            print(f"{route}  {rec['id']}  correct={rec['correct']}  tokens_out={rec['tokens_out']}  "
                  f"tool_calls={rec['tool_calls']}  cost=${rec['cost']:.4f}", flush=True)
    print(f"{route}: finished this pass, {skipped} skipped as failed", flush=True)
    return load_records(out, route)


def _accuracy(recs: list[dict]) -> str:
    n = len(recs)
    k = sum(str(r.get("correct")) == "True" for r in recs)
    return f"{k}/{n} ({100 * k / n:.1f}%)" if n else "0/0"


async def rerun_ids(route: str, ids, out_dir: str, tests: dict | None, max_cost: float,
                    rows: list[dict] | None = None) -> dict:
    """Reruns some questions of one route with the current code (e.g. after the forced_rules multiple-choice fix of
    2026-12-11), through run_forced_fixed:
    1. backs up the route's answers file to <out_dir>/backups/forced_api_<route>.<UTC time>.jsonl;
    2. removes those ids' records from the file (written to a temp file, then swapped in);
    3. reruns just those ids, graded as they are written; max_cost caps the rerun's own cost (not the file's);
    4. prints accuracy on the rerun ids before and after, and how many failed.
    Refuses to start (nothing backed up or removed) if the loaded flotilla code differs from disk (assert_fresh_code).
    rows: the pool rows; read from the private HF pool (pool_1450.parquet) when omitted. Every id must be a pool row.
    Returns {"backup", "ids", "before", "after", "failed", "cost"}."""
    import shutil
    import time
    assert_fresh_code()
    ids = list(dict.fromkeys(ids))
    if rows is None:
        from huggingface_hub import hf_hub_download
        rows = load_rows(hf_hub_download("mohamedkhaledmk7/flotilla-pool", "pool_1450.parquet", repo_type="dataset"))
        rows = [{**r, "question": r.get("question", r.get("task"))} for r in rows]
    by_id = {r["id"]: r for r in rows}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise ValueError(f"{len(missing)} ids are not pool rows, nothing changed: {missing[:5]}")
    out = route_out(out_dir, route)
    if not Path(out).exists():
        raise FileNotFoundError(f"{out}: no answers file for {route}")
    backup = Path(out_dir) / "backups" / f"forced_api_{route}.{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.jsonl"
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(out, backup)
    want = set(ids)
    lines = [l for l in open(out) if l.strip()]
    keep = [l for l in lines if json.loads(l).get("route") != route or json.loads(l)["id"] not in want]
    before = [json.loads(l) for l in lines if json.loads(l).get("route") == route and json.loads(l)["id"] in want]
    tmp = Path(out + ".tmp")
    tmp.write_text("".join(keep))
    tmp.replace(out)
    print(f"{route}: backed up to {backup}; removed {len(before)} records of {len(ids)} ids", flush=True)
    base = sum(r.get("cost") or 0 for r in load_records(out, route))
    await run_forced_fixed([by_id[i] for i in ids], route, tests, out, max_cost=base + max_cost)
    after = [r for r in load_records(out, route) if r["id"] in want]
    cost = round(sum(r.get("cost") or 0 for r in after), 4)
    res = {"backup": str(backup), "ids": len(ids), "before": _accuracy(before), "after": _accuracy(after),
           "rerun": len(after), "not_rerun": len(ids) - len(after), "cost": cost}
    print(f"{route} on the {len(ids)} rerun ids: before {res['before']}, after {res['after']} "
          f"({res['not_rerun']} not rerun: failed or max_cost), rerun cost ${cost:.4f}", flush=True)
    return res


# ------------------------------------------------------------------ cost labels for the 7-route set (2026-12-11)
# The forced-route cost cells' features (Colab notebook, 2026-12-05): 8 numeric columns (5 of them as log1p), log1p of
# the question length, and one-hot task_type and source over the 1,450 pool (4 + 6): 19 in all.
COST_NUMERIC = ["tok", "tok_in", "model_calls", "calls", "tool_calls", "hit_length", "retried", "correct"]
COST_LOG = {"tok", "tok_in", "model_calls", "calls", "tool_calls"}


def _cost_frame(recs) -> "pd.DataFrame":
    """Records (pilot rows or API records) as the cost model's raw columns, indexed by id; the last record of an id
    wins."""
    import pandas as pd
    rows = {}
    for r in recs:
        rows[r["id"]] = {"tok": r.get("tokens_out"), "tok_in": r.get("tokens_in"), "model_calls": r.get("model_calls"),
                         "calls": r.get("calls"), "tool_calls": r.get("tool_calls"),
                         "hit_length": float(str(r.get("hit_length")) == "True"),
                         "retried": float(str(r.get("verifier_verdict")) == "reject"),
                         "correct": float(str(r.get("correct")) == "True"), "sec": r.get("wall_seconds")}
    return pd.DataFrame.from_dict(rows, orient="index")


def cost_design(d, base) -> "pd.DataFrame":
    """The 19 features for rows d (indexed by id); base: task_type, source and qlen for all 1,450 ids (the one-hot
    columns come from base, so every frame gets the same columns in the same order)."""
    import numpy as np
    import pandas as pd
    dummies = pd.get_dummies(base[["task_type", "source"]].astype(str), dtype=float).columns
    d = d.join(base, how="left")
    X = pd.DataFrame(index=d.index)
    for c in COST_NUMERIC:
        v = pd.to_numeric(d[c], errors="coerce").astype(float).fillna(0)
        X["log_" + c if c in COST_LOG else c] = np.log1p(v.clip(lower=0)) if c in COST_LOG else v
    X["log_qlen"] = np.log1p(d.qlen.fillna(base.qlen.median()))
    return X.join(pd.get_dummies(d[["task_type", "source"]].astype(str), dtype=float).reindex(columns=dummies,
                                                                                            fill_value=0))


def fit_predict_seconds(make_model, X_train, sec_train, X_new):
    """The cost cells' recipe: fit on log seconds, predict, and scale back with the mean ratio of real to predicted
    seconds on the training rows (smearing)."""
    import numpy as np
    ly = np.log(np.asarray(sec_train, float))
    m = make_model()
    m.fit(X_train.values, ly)
    fitted = np.asarray(m.predict(X_train.values), float)
    smear = float(np.mean(np.exp(ly - fitted)))
    return np.exp(np.asarray(m.predict(X_new.values), float)) * smear


def _tabpfn():
    import os
    if not os.environ.get("TABPFN_TOKEN"):
        raise RuntimeError('TABPFN_TOKEN is not set: os.environ["TABPFN_TOKEN"] = userdata.get("tf") in Colab first')
    import torch
    from tabpfn import TabPFNRegressor
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    return lambda: TabPFNRegressor(random_state=0, device=dev)


def _is_true(v) -> bool:
    """A verdict cell: True or numpy True; None, NaN and False are not."""
    return v is not None and v == v and bool(v)


def oracle_cost(table, routes) -> dict:
    """Cheapest-correct oracle over routes: questions with a right route, and the mean cost of the cheapest right
    route over them (routes with no cost on a row are skipped there)."""
    import numpy as np
    best = []
    for _, r in table.iterrows():
        c = [r[f"{x}_cost_s"] for x in routes if _is_true(r[f"{x}_correct"]) and not np.isnan(r[f"{x}_cost_s"])]
        best.append(min(c) if c else np.nan)
    best = np.array(best, float)
    ok = ~np.isnan(best)
    return {"routes": list(routes), "right": int(ok.sum()), "of": len(table),
            "oracle_pct": round(100 * ok.mean(), 1), "mean_cost_s": round(float(best[ok].mean()), 2) if ok.any() else None}


GRADER2_TABLE = "grader2/router_table.parquet"


def _read_parquet(path) -> "pd.DataFrame":
    """Reads the whole file first: a parquet on the Google Drive mount can fail random-access reads (seen 2026-12-12)."""
    import io
    import pandas as pd
    return pd.read_parquet(io.BytesIO(Path(path).read_bytes()))


def regrade_router_train(out_dir: str, router_table: str | None = None, route_set: str = "router_7",
                         name: str = "router_train_7.parquet") -> "pd.DataFrame":
    """Swaps the gpu_wall routes' verdicts in <out_dir>/<name> for grader 2's (grader2/router_table.parquet), so every
    route uses the grader the forced records use (2026-12-12). Costs and the other routes stay as they are; the old
    file goes to <out_dir>/backups/<stem>.<UTC>.parquet first. Refuses when the ids differ or the GPU wall seconds
    behind the costs differ. Prints each route's right answers before and after and the flips. Returns the table."""
    import shutil
    from datetime import datetime, timezone
    import numpy as np
    import pandas as pd
    from flotilla.routers import route_set as rs_mod
    path = Path(out_dir) / name
    old = _read_parquet(path)
    if router_table is None:
        from huggingface_hub import hf_hub_download
        router_table = hf_hub_download("mohamedkhaledmk7/flotilla-router-data", GRADER2_TABLE, repo_type="dataset")
    g2 = pd.read_parquet(router_table).set_index("id")
    if set(old["id"]) != set(g2.index):
        raise ValueError(f"ids differ: {len(set(old['id']) - set(g2.index))} only in {name}, "
                         f"{len(set(g2.index) - set(old['id']))} only in the grader-2 table")
    new = old.copy()
    gpu = [r["route"] for r in rs_mod.load(route_set)["routes"] if r["cost"] == "gpu_wall"]
    for r in gpu:
        w = g2.loc[old["id"], f"{r}_wall_seconds"].astype(float).values
        if not np.allclose(w, old[f"{r}_cost_s"].astype(float).values, equal_nan=True):
            raise ValueError(f"{r}: grader-2 wall seconds differ from the costs in {name}")
        new[f"{r}_correct"] = [None if v is None or v != v else bool(v) for v in g2.loc[old["id"], f"{r}_correct"]]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (Path(out_dir) / "backups").mkdir(exist_ok=True)
    backup = Path(out_dir) / "backups" / f"{path.stem}.{stamp}.parquet"
    shutil.copy2(path, backup)
    new.to_parquet(path, index=False)
    print(f"backed up {path} to {backup}; saved grader-2 verdicts for {gpu}")
    print("route | right before | right after | flips (wrong to right, right to wrong)")
    for r in rs_mod.routes(route_set):
        a, b = old[f"{r}_correct"].map(_is_true), new[f"{r}_correct"].map(_is_true)
        n = int(new[f"{r}_correct"].notna().sum())
        print(f"{r} | {int(a.sum())}/{n} ({100 * a.sum() / n:.1f}%) | {int(b.sum())}/{n} ({100 * b.sum() / n:.1f}%) "
              f"| {int((~a & b).sum())}, {int((a & ~b).sum())}")
    return new


def build_cost_labels(out_dir: str, route_set: str = "router_7", router_table: str | None = None,
                      pilot: str | None = None, pool: str | None = None, make_model=None,
                      out_name: str = "router_train_7.parquet"):
    """One training table for the router's route set (configs/route_sets/<route_set>.json): one row per pool question
    with id, task_type, source, split, and per route <route>_correct and <route>_cost_s (seconds of GPU per question).
    - gpu_wall routes (fast, tools, deep, vote): run-03's real GPU wall seconds and grader-2 verdicts
      (grader2/router_table.parquet, the grader the forced records use; 2026-12-12).
    - tabpfn_pilot routes (forced_code, forced_rules, self_check): verdicts from the API records in out_dir
      (forced_api_<route>.jsonl); cost from TabPFN trained on the route's 153 GPU pilot wall seconds
      (forced_pilot_answers.jsonl.gz) on the cost cells' 19 features, applied to the API records' features as they
      are (no API-to-GPU token correction). A question with no API record has no verdict and no cost.
    - forced_rules_cost_uncertain: True on forced_rules science_mc rows (the pilot times predate the
      multiple-choice fix, 2026-12-11).
    router_table, pilot, pool: local paths; read from the private HF datasets when omitted. make_model: a factory for
    the regressor (TabPFN by default; needs TABPFN_TOKEN). Saves <out_dir>/<out_name>, prints each route's accuracy
    and mean cost and the cheapest-correct oracle for the set and for the set without fast. Returns the table."""
    import gzip
    import numpy as np
    import pandas as pd
    from flotilla.routers import route_set as rs_mod
    rs = rs_mod.load(route_set)
    if router_table is None or pilot is None or pool is None:
        from huggingface_hub import hf_hub_download
        get = lambda repo, f: hf_hub_download(f"mohamedkhaledmk7/{repo}", f, repo_type="dataset")
        router_table = router_table or get("flotilla-router-data", GRADER2_TABLE)
        pilot = pilot or get("flotilla-router-data", "forced_pilot_answers.jsonl.gz")
        pool = pool or get("flotilla-pool", "pool_1450.parquet")
    rt = pd.read_parquet(router_table).set_index("id")
    qlen = {r["id"]: len(str(r.get("question", r.get("task")) or "")) for r in load_rows(pool)}
    base = rt[["task_type", "source"]].copy()
    base["qlen"] = [qlen.get(i, np.nan) for i in base.index]
    opener = gzip.open if str(pilot).endswith(".gz") else open
    with opener(pilot, "rt") as f:
        prow = [json.loads(l) for l in f if l.strip()]
    out = pd.DataFrame(index=rt.index)
    out["task_type"], out["source"] = rt["task_type"], rt["source"]
    if "split" in rt:
        out["split"] = rt["split"]
    make_model = make_model or (_tabpfn() if any(r["cost"] == "tabpfn_pilot" for r in rs["routes"]) else None)
    for spec in rs["routes"]:
        r = spec["route"]
        if spec["cost"] == "gpu_wall":
            out[f"{r}_correct"] = rt[f"{r}_correct"].map(lambda v: bool(v) if v is not None and v == v else None)
            out[f"{r}_cost_s"] = rt[f"{r}_wall_seconds"].astype(float)
            continue
        tr = _cost_frame([p for p in prow if p["route"] == r])
        tr = tr[(pd.to_numeric(tr.sec, errors="coerce") > 0) & (pd.to_numeric(tr.tok, errors="coerce") > 0)]
        if len(tr) < 10:
            raise ValueError(f"{r}: only {len(tr)} pilot rows with GPU times")
        api = _cost_frame(load_records(route_out(out_dir, r), r))
        api = api[api.index.isin(out.index)]
        pred = fit_predict_seconds(make_model, cost_design(tr, base), tr.sec.astype(float), cost_design(api, base))
        out[f"{r}_correct"] = pd.Series({i: c == 1.0 for i, c in api.correct.items()}, dtype=object).reindex(out.index)
        out[f"{r}_cost_s"] = pd.Series(pred, index=api.index).reindex(out.index).astype(float)
        print(f"{r}: TabPFN on {len(tr)} pilot GPU times, applied to {len(api)} API records "
              f"({len(out) - len(api)} questions have none)", flush=True)
    if "forced_rules" in rs_mod.routes(route_set):
        out["forced_rules_cost_uncertain"] = out.task_type == "science_mc"
    out = out.reset_index().rename(columns={"index": "id"})
    path = Path(out_dir) / out_name
    out.to_parquet(path, index=False)
    names = rs_mod.routes(route_set)
    print(f"\nsaved {path}: {len(out)} rows, routes {names}")
    print("route | right | mean cost_s")
    for r in names:
        ok = out[f"{r}_correct"].dropna()
        print(f"{r} | {sum(map(_is_true, ok))}/{len(ok)} | {out[f'{r}_cost_s'].mean():.2f}")
    for label, rr in ((f"{len(names)} routes", names), (f"{len([x for x in names if x != 'fast'])} routes without fast",
                                                       [x for x in names if x != "fast"])):
        o = oracle_cost(out, rr)
        print(f"oracle, {label}: {o['right']}/{o['of']} ({o['oracle_pct']}%), cheapest-correct mean cost "
              f"{o['mean_cost_s']} s")
    return out


# ------------------------------------------------------------------ supervised route picker v1 (2026-12-11)
def _emb_cache(out_dir: str, ids: list[str], encoder: str) -> Path:
    import hashlib
    key = hashlib.sha256(("\n".join(ids) + encoder).encode()).hexdigest()[:12]
    return Path(out_dir) / "embeddings" / f"{encoder.replace('/', '_')}-{key}.npy"


def router_data(out_dir: str, table: str | None = None, encoder: str | None = None, pool: str | None = None,
                router_table: str | None = None, forced500: str | None = None) -> dict:
    """What a router needs, nothing more: {"ids", "texts" (id -> question), "table" (router_train_7.parquet: per route
    <route>_correct and <route>_cost_s), "task_type" (id -> task type), "train_ids" (train split minus test300),
    "test_ids" (test300, the race's test set), "X" (id -> bge-small embedding from <out_dir>/embeddings/ when cached
    there by race_routers, else None), "embeddings_file"}. pool, router_table, forced500: local paths; read from the
    private HF datasets when omitted. Refuses a table with GPQA rows."""
    import numpy as np
    import pandas as pd
    from flotilla.routers import route_picker as rp
    t = _read_parquet(table or str(Path(out_dir) / "router_train_7.parquet"))
    rp.gpqa_check(t)
    if pool is None or router_table is None or forced500 is None:
        from huggingface_hub import hf_hub_download
        get = lambda repo, f: hf_hub_download(f"mohamedkhaledmk7/{repo}", f, repo_type="dataset")
        pool = pool or get("flotilla-pool", "pool_1450.parquet")
        router_table = router_table or get("flotilla-router-data", "router_table.parquet")
        forced500 = forced500 or get("flotilla-pool", "forced500_ids.json")
    texts = {r["id"]: r.get("question", r.get("task")) for r in load_rows(pool)}
    ids = list(t["id"])
    test = rp.test300_ids(router_table, json.load(open(forced500))["pilot_153"])
    missing = [i for i in ids if i not in texts] + [i for i in test if i not in set(ids)]
    if missing:
        raise ValueError(f"{len(missing)} ids have no question or are not in the table, e.g. {missing[:3]}")
    ts = set(test)
    split = dict(zip(t["id"], t["split"]))
    cache = _emb_cache(out_dir, ids, encoder or rp.ENCODER)
    X = dict(zip(ids, np.load(cache))) if cache.exists() else None
    return {"ids": ids, "texts": {i: texts[i] for i in ids}, "table": t, "task_type": dict(zip(t["id"], t["task_type"])),
            "train_ids": [i for i in ids if split[i] == "train" and i not in ts], "test_ids": test, "X": X,
            "embeddings_file": str(cache) if X is not None else None}


def eval_router(picks, test_ids, table, route_set: str = "router_7") -> dict:
    """Scores a route per test question exactly as race does (route_picker.evaluate and baselines): accuracy, mean
    real cost_s, pick share, and always_vote, always_deep and the oracle on the same questions. picks: a list aligned
    with test_ids, or a dict id -> route. A pick of a route with no verdict or cost on that question counts as wrong
    and is reported. Returns {"router", "always_vote", "always_deep", "oracle", "unavailable"}."""
    from flotilla.routers import route_picker as rp
    from flotilla.routers import route_set as rs_mod
    routes = rs_mod.routes(route_set)
    test_ids = list(test_ids)
    picks = [picks[i] for i in test_ids] if isinstance(picks, dict) else list(picks)
    if len(picks) != len(test_ids):
        raise ValueError(f"{len(picks)} picks for {len(test_ids)} test questions")
    bad = sorted({p for p in picks if p not in routes})
    if bad:
        raise ValueError(f"picks name routes not in {route_set}: {bad}")
    rows = {r["id"]: r for r in table.to_dict("records")}
    trow = [rows[i] for i in test_ids]
    av = rp.available(trow, routes)
    unavailable = [i for i, p, a in zip(test_ids, picks, av) if p not in a]
    res = {"router": rp.evaluate(trow, picks, routes), **rp.baselines(trow, routes), "unavailable": unavailable}
    print(f"{len(trow)} test questions")
    print("policy | accuracy % | mean cost_s | pick share %")
    for k in ("router", "always_vote", "always_deep", "oracle"):
        if k in res:
            e = res[k]
            print(f"{k} | {e['accuracy']} | {e['mean_cost_s']} | {e['share']}")
    if unavailable:
        print(f"{len(unavailable)} picks name a route with no verdict or cost on that question (counted wrong): "
              f"{unavailable[:5]}")
    return res


# ------------------------------------------------------------------ offline chain environment (2026-12-12)
CHAIN_SIGNALS = ["verifier_verdict", "verifier_attempts", "hit_length", "tokens_out", "tokens_in", "model_calls",
                 "tool_calls", "self_check_rounds", "self_check_failed", "self_check_revised"]


def norm_answer(task_type: str, answer, question: str = "") -> str | None:
    """A final answer in a form comparable across routes: math through the grader's canonical form (an option letter
    becomes that option's value), science_mc its letter ("(B)" and "b) ..." are B), code the fenced program with blank lines and
    trailing spaces dropped, instruction lower case with spaces collapsed. None for no answer."""
    import re
    from flotilla.core.scoring import strip_fence
    from flotilla.routers import label_loop as ll
    if answer is None or answer != answer or not str(answer).strip():
        return None
    a = str(answer).strip()
    if task_type == "science_mc":
        m = re.match(r"[\W_]*([A-Za-z])", a)
        return m.group(1).upper() if m else a.upper()[:1]
    if task_type == "code":
        return "\n".join(l.rstrip() for l in strip_fence(a).splitlines() if l.strip())
    if task_type == "math":
        letter = a.strip("()").upper()
        opts = ll._options(question or "")
        if len(letter) == 1 and letter in opts:
            a = opts[letter]
        return ll._plain(ll._canon(a))
    return re.sub(r"\s+", " ", a.lower())


def answers_agree(task_type: str, a: str | None, b: str | None, sympy: bool = True) -> bool:
    """Two normalized answers name the same answer: equal, or (math, sympy=True, both under 300 characters) sympy
    finds them equivalent, as vote groups math answers. False when either is missing."""
    if a is None or b is None:
        return False
    if a == b:
        return True
    if sympy and task_type == "math" and len(a) < 300 and len(b) < 300:
        from flotilla.core import tools
        try:
            return bool(tools.sympy_check(a, b)["ok"])
        except Exception:
            return False
    return False


def _forced_signals(rec: dict) -> dict:
    t = rec.get("trace") or {}
    ver = t.get("verifier") or {}
    sc = t.get("self_check") or []
    ans = str(rec.get("final_answer") or "").strip()
    return {"verifier_verdict": rec.get("verifier_verdict"),
            "verifier_attempts": len(ver["attempts"]) if ver.get("attempts") is not None else None,
            "hit_length": bool(rec.get("hit_length")), "tokens_out": rec.get("tokens_out"),
            "tokens_in": rec.get("tokens_in"), "model_calls": rec.get("model_calls"),
            "tool_calls": rec.get("tool_calls"), "self_check_rounds": rec.get("self_check_rounds", len(sc)),
            "self_check_failed": any(x.get("passed") is False for x in sc) if sc else None,
            "self_check_revised": any(x.get("revised") is not None and str(x["revised"]).strip() != ans for x in sc)
            if sc else None}


def chain_env(out_dir: str, table: str | None = None, route_set: str = "router_7", traces: str | None = None,
              pool: str | None = None, router_table: str | None = None, forced500: str | None = None,
              sympy: bool = True) -> dict:
    """Saved runs as an offline environment for a step-1 route then a "stop or escalate" step 2. Same ids, train ids
    and test300 as router_data. Returns {"ids", "train_ids", "test_ids", "routes", "task_type", "table" (as
    router_data), "runs", "agree"}:
    - runs: one row per (id, route), indexed by (id, route): correct and cost_s exactly as router_train_7, answer
      (the final answer as given), norm_answer (comparable across routes, see norm_answer), has_run, and the signals
      known when that route finishes (CHAIN_SIGNALS): verifier_verdict, verifier_attempts, hit_length, tokens_out,
      tokens_in, model_calls, tool_calls, and for self_check its rounds, whether a round failed its check and whether
      a round revised the answer (None on other routes).
    - agree: one row per (id, route_a, route_b), every pair in route-set order: answers_agree (normalized final
      answers equal; math also by sympy equivalence unless sympy=False), None when a route has no saved run.
    Regular routes (fast, tools, deep, vote): signals from regular_route_traces.parquet, answers from router_table
    (<route>_answer); forced routes: the API records in out_dir (forced_api_<route>.jsonl, the last record per id, the
    ones router_train_7 was built from). traces, pool, router_table, forced500: local paths; read from the private HF
    datasets when omitted. Refuses GPQA."""
    import pandas as pd
    from itertools import combinations
    from flotilla.routers import route_picker as rp
    from flotilla.routers import route_set as rs_mod
    rs = rs_mod.load(route_set)
    routes = [r["route"] for r in rs["routes"]]
    if pool is None or router_table is None or forced500 is None or traces is None:
        from huggingface_hub import hf_hub_download
        get = lambda repo, f: hf_hub_download(f"mohamedkhaledmk7/{repo}", f, repo_type="dataset")
        pool = pool or get("flotilla-pool", "pool_1450.parquet")
        router_table = router_table or get("flotilla-router-data", "router_table.parquet")
        forced500 = forced500 or get("flotilla-pool", "forced500_ids.json")
        traces = traces or get("flotilla-router-data", "regular_route_traces.parquet")
    d = router_data(out_dir, table=table, pool=pool, router_table=router_table, forced500=forced500)
    ids, t, texts, tt = d["ids"], d["table"].set_index("id"), d["texts"], d["task_type"]
    rt = pd.read_parquet(router_table).set_index("id")
    tr = pd.read_parquet(traces)
    rp.gpqa_check(tr)
    tr = {(r["id"], r["route"]): r for r in tr.to_dict("records")}
    rows, mismatch = [], {}
    for spec in rs["routes"]:
        r = spec["route"]
        if spec["cost"] == "gpu_wall":
            got = {}
            for i in ids:
                x = tr.get((i, r))
                if x is not None:
                    got[i] = ({k: x.get(k) for k in CHAIN_SIGNALS[:7]} | {k: None for k in CHAIN_SIGNALS[7:]},
                              rt.at[i, f"{r}_answer"] if f"{r}_answer" in rt and i in rt.index else None, x.get("correct"))
        else:
            recs = {x["id"]: x for x in load_records(route_out(out_dir, r), r)}
            got = {i: (_forced_signals(x), x.get("final_answer"), x.get("correct")) for i, x in recs.items()}
        for i in ids:
            sig, ans, c_run = got.get(i, ({k: None for k in CHAIN_SIGNALS}, None, None))
            c = t.at[i, f"{r}_correct"]
            c = None if c is None or c != c else bool(c)
            if i in got and c is not None and c_run is not None and bool(c_run) != c:
                mismatch[r] = mismatch.get(r, 0) + 1
            cost = t.at[i, f"{r}_cost_s"]
            rows.append({"id": i, "route": r, "correct": c, "cost_s": None if cost != cost else float(cost),
                         "has_run": i in got, "answer": ans, "norm_answer": norm_answer(tt[i], ans, texts[i]), **sig})
    runs = pd.DataFrame(rows).set_index(["id", "route"])
    na = runs["norm_answer"].to_dict()
    has = runs["has_run"].to_dict()
    agree = [{"id": i, "route_a": a, "route_b": b,
              "answers_agree": answers_agree(tt[i], na[(i, a)], na[(i, b)], sympy) if has[(i, a)] and has[(i, b)]
              else None} for i in ids for a, b in combinations(routes, 2)]
    agree = pd.DataFrame(agree)
    print(f"chain_env: {len(ids)} questions x {len(routes)} routes; saved runs per route: "
          + ", ".join(f"{r} {int(runs.xs(r, level='route').has_run.sum())}" for r in routes))
    print(f"saved runs whose own verdict differs from router_train_7: {sum(mismatch.values())} {mismatch or ''}"
          "(correct is router_train_7's)")
    return {"ids": ids, "train_ids": d["train_ids"], "test_ids": d["test_ids"], "routes": routes, "task_type": tt,
            "table": d["table"], "runs": runs, "agree": agree}


def eval_chain(step1, step2, test_ids, env: dict) -> dict:
    """Scores a two-step chain on the test questions as eval_router scores one pick: step1 a route per question,
    step2 per question "stop" or a route to escalate to (its answer replaces step 1's). Accuracy is the final
    route's verdict (no verdict counts wrong, listed under "unavailable"); cost is step 1's cost_s plus the
    escalation route's when it escalates (a missing cost adds nothing, as in the race). step1, step2: lists aligned
    with test_ids or dicts id -> value. Prints and returns {"chain": accuracy, mean_cost_s, escalation_rate %, share
    of final routes, "escalated_to" share %}, "always_vote", "always_deep", "oracle" (route_picker.baselines on the
    same questions) and "unavailable"."""
    from flotilla.routers import route_picker as rp
    routes = env["routes"]
    test_ids = list(test_ids)
    as_list = lambda v: [v[i] for i in test_ids] if isinstance(v, dict) else list(v)
    s1, s2 = as_list(step1), as_list(step2)
    if len(s1) != len(test_ids) or len(s2) != len(test_ids):
        raise ValueError(f"{len(s1)} step1 and {len(s2)} step2 values for {len(test_ids)} test questions")
    bad = sorted({p for p in s1 if p not in routes} | {p for p in s2 if p != "stop" and p not in routes})
    if bad:
        raise ValueError(f"routes not in the route set {routes}: {bad} (step2 takes 'stop' or a route)")
    same = [i for i, a, b in zip(test_ids, s1, s2) if a == b]
    if same:
        raise ValueError(f"step2 escalates to the step-1 route on {len(same)} questions (e.g. {same[:3]}): "
                         "a saved run cannot be rerun")
    rows = {r["id"]: r for r in env["table"].to_dict("records")}
    trow = [rows[i] for i in test_ids]
    final = [a if b == "stop" else b for a, b in zip(s1, s2)]
    n = len(trow)
    right = sum(rp._true(r.get(f"{f}_correct")) for r, f in zip(trow, final))
    cost = []
    for r, a, b in zip(trow, s1, s2):
        c = [float(r[f"{x}_cost_s"]) for x in ([a] if b == "stop" else [a, b]) if rp._ok(r.get(f"{x}_cost_s"))]
        cost.append(sum(c) if c else None)
    cost = [c for c in cost if c is not None]
    esc = [b for b in s2 if b != "stop"]
    av = rp.available(trow, routes)
    unavailable = [i for i, f, a in zip(test_ids, final, av) if f not in a]
    chain = {"n": n, "accuracy": round(100 * right / n, 1) if n else None,
             "mean_cost_s": round(sum(cost) / len(cost), 1) if cost else None,
             "escalation_rate": round(100 * len(esc) / n, 1) if n else None,
             "share": {r: round(100 * sum(f == r for f in final) / n, 1) for r in routes if n and r in final},
             "escalated_to": {r: round(100 * esc.count(r) / n, 1) for r in routes if r in esc}}
    res = {"chain": chain, **rp.baselines(trow, routes), "unavailable": unavailable}
    print(f"{n} test questions; escalated {chain['escalation_rate']}% {chain['escalated_to']}")
    print("policy | accuracy % | mean cost_s | final route share %")
    for k in ("chain", "always_vote", "always_deep", "oracle"):
        if k in res:
            e = res[k]
            print(f"{k} | {e['accuracy']} | {e['mean_cost_s']} | {e['share']}")
    if unavailable:
        print(f"{len(unavailable)} final routes have no verdict or cost on that question (counted wrong): "
              f"{unavailable[:5]}")
    return res


def race_routers(out_dir: str, table: str | None = None, kinds=("mlp", "lr", "tabpfn"), save: bool = True, **kw) -> dict:
    """flotilla/routers/route_picker.race on router_train_7.parquet in out_dir (or table): pool questions and test300
    from the private HF datasets, question embeddings cached in <out_dir>/embeddings/ (keyed by encoder and ids).
    Saves the chosen router to <out_dir>/router_7_<kind>/ (heads.joblib, router.json) unless save=False.
    TabPFN needs TABPFN_TOKEN (Colab secret "tf"); without it, that model is skipped. Returns race's result."""
    import numpy as np
    import pandas as pd
    from huggingface_hub import hf_hub_download
    from flotilla.routers import route_picker as rp
    t = pd.read_parquet(table or str(Path(out_dir) / "router_train_7.parquet"))
    get = lambda repo, f: hf_hub_download(f"mohamedkhaledmk7/{repo}", f, repo_type="dataset")
    texts = {r["id"]: r.get("question", r.get("task")) for r in load_rows(get("flotilla-pool", "pool_1450.parquet"))}
    pilot153 = json.load(open(get("flotilla-pool", "forced500_ids.json")))["pilot_153"]
    test = rp.test300_ids(get("flotilla-router-data", "router_table.parquet"), pilot153)
    enc = kw.pop("encoder", rp.ENCODER)
    ids = list(t["id"])
    cache = _emb_cache(out_dir, ids, enc)
    if cache.exists():
        X = np.load(cache)
    else:
        X = rp.embed_texts([texts[i] for i in ids], enc)
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.save(cache, X)
    res = rp.race(t, texts, test, kinds=kinds, X_by_id=dict(zip(ids, X)), encoder=enc, **kw)
    if save:
        d = rp.save_router(res["router"], str(Path(out_dir) / f"router_7_{res['chosen']}"))
        print(f"saved the chosen router ({res['chosen']}, lam {res['router'].meta['lam']}) to {d}")
    return res
