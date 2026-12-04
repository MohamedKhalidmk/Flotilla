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

This module makes no model call by itself; `openrouter_call` builds the call and `answer_question` uses it.
"""
import gzip
import json
import statistics
from collections import Counter, defaultdict

from flotilla.core import system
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
