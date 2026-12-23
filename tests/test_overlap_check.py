"""scripts/colab/overlap_check.py: run-03's prompts, retry loop and the overlap pass rule, with a fake model call."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "colab"))
import overlap_check as oc  # noqa: E402

HEAD = ("You solve one task. Think step by step in plain text first. No tools are available for this task: work it out "
        "yourself.\n\nWhen you are done, end with exactly one JSON block and nothing after it:\n```json\n"
        '{"final_answer": "...", "confidence": 0.0, "sources": [], "tool_calls": []}\n```\n'
        "- final_answer: only the answer, in the format the task asks for (a number, a letter, code, or text).\n"
        "- confidence: your probability that final_answer is correct.\n"
        "- sources: retrieved facts or documents you used, by id; empty if none.\n- tool_calls: the tools you used.\n")
TAIL = {"math": "Give the final answer as a single number or expression. Use sympy to check any arithmetic or algebra "
                "you are unsure of.",
        "code": "final_answer is the complete program in one code block's text. You may run it against the public tests "
                "with python_exec.",
        "instruction": "Follow every formatting instruction exactly. Check them with constraint_check before answering.",
        "science_mc": "final_answer is one letter."}


def test_system_prompts_are_run03s():
    """Checks that the overlap check's system prompt per task type is run-03's text, character for character.
    Guards against: a prompt edit or a wording swap that makes API answers incomparable with run-03's labels."""
    for tt, tail in TAIL.items():
        assert oc.system_prompt(tt) == HEAD + tail


def test_routes_match_run03_configs():
    """Checks that the Fast and Deep settings (one greedy sample, 32,768 cap, no tools, thinking) match run-03's configs.
    Guards against: an API run with a different cap, sampling or thinking switch than the labels it is compared to."""
    import json
    root = Path(__file__).resolve().parents[1] / "configs" / "systems"
    for route in ("fast", "deep"):
        cfg = json.loads((root / f"qwen_strategy_{route}.json").read_text())
        assert cfg["n_samples"] == oc.ROUTES[route]["n_samples"] == 1      # greedy: temperature 0.0 in system.answer
        assert cfg["max_tokens"] == oc.ROUTES[route]["max_tokens"] == 32768
        assert cfg["tools"] is oc.ROUTES[route]["tools"] is False
        think = cfg["servers"]["qwen_w4a16"].get("request", {}).get("extra_body", {}).get("chat_template_kwargs", {})
        assert think.get("enable_thinking", True) is oc.ROUTES[route]["thinking"]


ROW = {"id": "mmlupro-1", "source": "mmlu_pro", "task_type": "science_mc", "gold": "C",
       "question": "Pick one.\nA. one\nB. two\nC. three\nD. four"}


def fake(replies):
    seen = []

    def call(msgs):
        seen.append(msgs)
        return {"content": replies[len(seen) - 1], "reasoning": "", "finish_reason": "stop", "provider": "Wafer",
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.001,
                          "completion_tokens_details": {"reasoning_tokens": 0}}}
    return call, seen


def test_accepted_answer_makes_one_call():
    """Checks that an answer the verifier accepts takes one call with the system prompt and the bare question.
    Guards against: extra calls or a changed user turn on the API run."""
    call, seen = fake(['ok {"final_answer": "C", "confidence": 0.9}'])
    rec = oc.answer_question(call, ROW, "fast")
    assert rec["final_answer"] == "C" and rec["calls"] == 1 and len(seen) == 1
    assert seen[0][0]["content"] == oc.system_prompt("science_mc") and seen[0][1] == {"role": "user", "content": ROW["question"]}
    assert oc.grade(ROW, rec["final_answer"]) is True


def test_reject_gets_one_retry_with_the_previous_turn():
    """Checks that a rejected answer gets one retry with the previous turn and verifier.v2's message, and the retry's answer stands.
    Guards against: a retry loop that differs from run-03 (no retry, two retries, or the first answer kept)."""
    call, seen = fake(["no json block here", 'again {"final_answer": "Z"}'])
    rec = oc.answer_question(call, ROW, "deep")
    assert rec["calls"] == 2 and rec["final_answer"] == "Z"          # the retry's answer stands, whatever its verdict
    retry = seen[1]
    assert retry[2] == {"role": "assistant", "content": "no json block here"}
    assert retry[3]["content"].startswith("Your previous answer was wrong.")
    assert "(no parseable final answer)" in retry[3]["content"]
    assert rec["tokens_out"] == 10 and abs(rec["cost"] - 0.002) < 1e-9
    assert oc.grade(ROW, rec["final_answer"]) is False


def _rows_and_records(api_right):
    rows, recs = [], []
    for s in oc.PASS_RULE["max_gap_per_source"]:
        for k in range(25):
            rid = f"{s}-{k}"
            rows.append({"id": rid, "source": s, "run03_fast_correct": k < 20, "run03_deep_correct": k < 20,
                         "run03_fast_answer": "x", "run03_deep_answer": "x", "run03_fast_hit_length": False,
                         "run03_deep_hit_length": False, "run03_deep_tokens_out": 1000})
            for route in ("fast", "deep"):
                recs.append({"id": rid, "route": route, "correct": k < api_right.get(s, 20), "final_answer": "x",
                             "hit_length": False, "tokens_out": 1000, "reasoning_tokens": 0})
    return rows, recs


def test_pass_rule_within_spread():
    """Checks that gaps inside the per-source spread (instructions -4, AIME +3) pass.
    Guards against: a pass rule stricter than the measured run-to-run spread."""
    rows, recs = _rows_and_records({"ifeval_like": 16, "aime": 23})       # gaps -4 and +3: both allowed
    res = oc.check_pass(recs, rows)
    assert res["fast"]["pass"] and res["deep"]["pass"]


def test_pass_rule_fails_outside_spread():
    """Checks that a GSM8K gap of 2 (allowed 1) fails the route.
    Guards against: a pass rule that lets a real accuracy drop through."""
    rows, recs = _rows_and_records({"gsm8k": 18})                         # gap -2, allowed 1
    res = oc.check_pass(recs, rows)
    assert not res["fast"]["pass"] and not res["fast"]["checks"]["every_source_within_spread"]
    assert res["fast"]["by_source"]["gsm8k"]["gap"] == -2


def test_pass_rule_catches_capped_thinking_and_thinking_left_on():
    """Checks that Deep at half run-03's tokens and Fast with reasoning tokens both fail.
    Guards against: a provider that caps Deep's thinking or ignores the thinking-off switch."""
    rows, recs = _rows_and_records({})
    for x in recs:
        x["tokens_out"] = 500 if x["route"] == "deep" else 1000
        x["reasoning_tokens"] = 7 if x["route"] == "fast" else 0
    res = oc.check_pass(recs, rows)
    assert not res["deep"]["checks"]["deep_tokens_ratio"] and not res["fast"]["checks"]["thinking_off"]


# ------------------------------------------------------------------ forced routes through flotilla's own system.answer

class _Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeAsyncClient:
    """Stands in for AsyncOpenAI: returns scripted replies in order and records every request."""
    def __init__(self, replies, seen):
        self.chat = _Obj(completions=_Obj(create=self._create))
        self.replies, self.seen = replies, seen

    async def _create(self, **kw):
        self.seen.append(kw)
        reply = self.replies[len(self.seen) - 1]
        if isinstance(reply, Exception):
            raise reply
        content, calls = reply
        tcs = [_Obj(id=f"c{i}", type="function", function=_Obj(name=n, arguments=json.dumps({"input": a})))
               for i, (n, a) in enumerate(calls)] or None
        msg = _Obj(content=content, tool_calls=tcs, reasoning="")
        return _Obj(choices=[_Obj(message=msg, finish_reason="tool_calls" if tcs else "stop")],
                    usage=_Obj(prompt_tokens=100, completion_tokens=10))



def _patch_client(monkeypatch, replies):
    seen = []
    monkeypatch.setattr(oc.system, "client_for", lambda srv: FakeAsyncClient(replies, seen))
    return seen


def test_forced_config_is_the_pilots_config_with_only_the_server_moved():
    """Checks that each forced route keeps its config file's settings and only the server moves (thinking to reasoning.enabled).
    Guards against: an API forced route that differs from the pilot in anything but the provider."""
    root = Path(__file__).resolve().parents[1] / "configs" / "systems"
    for route, think in (("forced_code", True), ("forced_sympy", False), ("forced_rules", False), ("self_check", False)):
        conf = json.loads((root / f"qwen_strategy_{route}.json").read_text())
        cfg = oc.forced_config(route)
        for k in ("forced_tool", "tool_rounds", "self_check_rounds", "constraint_v2", "tools", "n_samples", "max_tokens"):
            assert getattr(cfg, k) == conf.get(k, getattr(oc.system.SystemConfig, k, None)), (route, k)
        (name, srv), = cfg.servers.items()
        assert name == "qwen_w4a16" and srv["native_tools"] is True and srv["model"] == oc.OPENROUTER["model"]
        req = oc.system.openrouter_request(srv["request"])
        assert req["extra_body"]["reasoning"] == {"enabled": think}
        assert "chat_template_kwargs" not in req["extra_body"]
        assert req["extra_body"]["provider"] == oc.OPENROUTER["provider"]


def test_forced_code_first_call_names_python_exec_and_runs_it(monkeypatch):
    """Checks that forced_code's first call names python_exec (thinking on, temperature 0, 32,768 cap) and flotilla runs it.
    Guards against: a forced route whose tool is optional, not executed, or run elsewhere."""
    seen = _patch_client(monkeypatch, [("", [("python_exec", "print('C')")]), ('{"final_answer": "C"}', [])])
    rec = asyncio.run(oc.answer_forced(ROW, "forced_code"))
    first, second = seen
    assert first["tool_choice"] == {"type": "function", "function": {"name": "python_exec"}}
    assert {t["function"]["name"] for t in first["tools"]} == {"sympy", "python_exec", "constraint_check"}
    assert first["extra_body"]["reasoning"] == {"enabled": True} and first["temperature"] == 0.0
    assert first["max_tokens"] == 32768 and first["model"] == oc.OPENROUTER["model"]
    assert oc.system.forced_tool_note("python_exec") in first["messages"][0]["content"]
    tool_turn = second["messages"][-1]
    assert tool_turn["role"] == "tool" and json.loads(tool_turn["content"])["output"] == "C\n"
    assert "tool_choice" not in second
    assert rec["final_answer"] == "C" and rec["tool_calls"] == 1 and rec["calls"] == 2 and rec["tokens_out"] == 20


def test_self_check_runs_the_check_program_and_stops_on_pass(monkeypatch):
    """Checks that self_check makes a check call forced to python_exec, runs it here and stops on CHECK PASS.
    Guards against: a self-check that is skipped, unforced or judged by the model."""
    seen = _patch_client(monkeypatch, [('{"final_answer": "C"}', []), ("", [("python_exec", "print('CHECK PASS')")])])
    rec = asyncio.run(oc.answer_forced(ROW, "self_check"))
    assert len(seen) == 2 and all(k["extra_body"]["reasoning"] == {"enabled": False} for k in seen)
    assert "tools" not in seen[0] and seen[1]["tool_choice"]["function"]["name"] == "python_exec"
    assert rec["final_answer"] == "C" and rec["self_check_rounds"] == 1
    assert rec["trace"]["self_check"][0]["passed"] is True


def test_pilot_cost_estimate_from_token_counts():
    """Checks the cost line: tokens in and out at Wafer's per-million prices.
    Guards against: a cost estimate off by the million or with input and output prices swapped."""
    rows = [{f"pilot_{r}_{k}": 1_000_000 for r in oc.FORCED for k in ("tokens_in", "tokens_out")}]
    est = oc.pilot_cost_estimate(rows)
    assert est["forced_code"]["usd"] == round(oc.PRICE_PER_M["input"] + oc.PRICE_PER_M["output"], 2)
    assert est["total_usd"] == round(4 * est["forced_code"]["usd"], 2)


def _rate_limited():
    from openai import RateLimitError
    e = RateLimitError.__new__(RateLimitError)   # a 429 without building an HTTP response
    Exception.__init__(e, "rate limited")
    return e


def _row(i):
    return {**ROW, "id": f"mmlupro-{i}"}


def test_run_forced_retries_429_with_backoff_then_writes_the_question(monkeypatch, tmp_path, capsys):
    """Checks that a 429 is retried after 3 s, then 6 s, and the question is then answered, written and printed.
    Guards against: a rate limit that kills the run, or retries without the backoff that was set."""
    seen = _patch_client(monkeypatch, [_rate_limited(), _rate_limited(), ('{"final_answer": "C"}', []),
                                       ("", [("python_exec", "print('CHECK PASS')")])])
    waits = []

    async def no_wait(s):
        waits.append(s)
    monkeypatch.setattr(oc.system.asyncio, "sleep", no_wait)
    out = tmp_path / "api.jsonl"
    recs = asyncio.run(oc.run_forced([_row(1)], "self_check", None, str(out)))
    assert waits == [3, 6] and len(seen) == 4
    assert [r["id"] for r in recs] == ["mmlupro-1"] and recs[0]["correct"] is True
    assert len(out.read_text().splitlines()) == 1
    assert "mmlupro-1  correct=True" in capsys.readouterr().out


def test_run_forced_stops_on_any_other_error_and_saves_nothing(monkeypatch, tmp_path):
    """Checks that a non-429 error raises CallFailed, sends no further call (no verifier retry) and writes nothing.
    Guards against: a failed call saved as an empty answer, or a run that keeps spending after a failure."""
    seen = _patch_client(monkeypatch, [RuntimeError("provider returned 500"), ('{"final_answer": "C"}', [])])
    out = tmp_path / "api.jsonl"
    import pytest
    with pytest.raises(oc.CallFailed):
        asyncio.run(oc.run_forced([_row(1), _row(2)], "self_check", None, str(out)))
    assert len(seen) == 1 and (not out.exists() or out.read_text() == "")


def test_run_forced_resumes_and_stops_at_max_cost(monkeypatch, tmp_path):
    """Checks that ids already in out are skipped on a rerun, and that max_cost stops before the next question.
    Guards against: paying twice for finished questions, or a cost cap that is ignored."""
    out = tmp_path / "api.jsonl"
    out.write_text(json.dumps({"id": "mmlupro-1", "route": "self_check", "cost": 0.5, "correct": True}) + "\n")
    seen = _patch_client(monkeypatch, [('{"final_answer": "C"}', []), ("", [("python_exec", "print('CHECK PASS')")])])
    recs = asyncio.run(oc.run_forced([_row(1), _row(2), _row(3)], "self_check", None, str(out), max_cost=0.5000001))
    assert len(seen) == 2 and [r["id"] for r in recs] == ["mmlupro-1", "mmlupro-2"]
    seen.clear()
    recs = asyncio.run(oc.run_forced([_row(1), _row(2), _row(3)], "self_check", None, str(out), max_cost=0.5))
    assert seen == [] and len(recs) == 2


def _pilot_row(i, ok=True, tok=100, tools=1, tt="science_mc"):
    r = {**_row(i), "task_type": tt}
    for rt in oc.FORCED:
        r.update({f"pilot_{rt}_correct": ok, f"pilot_{rt}_tokens_out": tok, f"pilot_{rt}_tool_calls": tools})
    return r


def test_pool_rows_checks_the_pool_against_the_pilot(monkeypatch):
    """Checks that the pool must hold 1,450 unique ids, no GPQA, and every pilot question unchanged, and 'task' becomes 'question'.
    Guards against: labelling a pool whose pilot questions or gold differ from the ones gate 0 checked."""
    import pytest
    monkeypatch.setattr(oc, "POOL_SIZE", 3)
    pool = [{"id": f"mmlupro-{i}", "task": ROW["question"], "task_type": "science_mc", "gold": "C"} for i in (1, 2, 3)]
    rows = oc.pool_rows(pool, [_pilot_row(1)])
    assert [r["question"] for r in rows] == [ROW["question"]] * 3
    with pytest.raises(RuntimeError, match="gold differs"):
        oc.pool_rows([{**pool[0], "gold": "D"}] + pool[1:], [_pilot_row(1)])
    with pytest.raises(RuntimeError, match="GPQA"):
        oc.pool_rows(pool[:2] + [{**pool[2], "source": "gpqa"}], [_pilot_row(1)])


def test_check_first_flags_a_forced_code_answer_without_a_tool_round():
    """Checks that the first answer is flagged when forced_code made no tool round, the provider is not Wafer or the cost is unbilled.
    Guards against: starting the full run after a first answer that did not go through the tool loop on Wafer."""
    good = {"route": "forced_code", "final_answer": "C", "providers": ["Wafer"], "cost_source": "billed",
            "tool_calls": 1, "model_calls": 2, "hit_length": False}
    assert oc.check_first(good) == []
    odd = oc.check_first({**good, "tool_calls": 0, "model_calls": 1, "providers": ["Other"], "cost_source": "estimate"})
    assert len(odd) == 3


def test_pilot_agreement_counts_kappa_token_ratio_and_tool_calls():
    """Checks agreement, Cohen's kappa, the median API/GPU token ratio with its interval, the tool-call ratio and the n<15 flag.
    Guards against: an agreement table that compares the wrong columns or hides small task types."""
    pilot = [_pilot_row(i, ok=i % 2 == 0, tok=100) for i in range(20)]
    recs = [{"id": f"mmlupro-{i}", "route": "forced_code", "correct": i % 2 == 0 if i < 18 else i % 2 == 1,
             "tokens_out": 200, "tool_calls": 2} for i in range(20)]
    a = oc.pilot_agreement(recs, pilot, "forced_code")["all"]
    assert a["n"] == 20 and a["agree"] == 0.9 and a["kappa"] == 0.8
    assert a["token_ratio_median"] == 2.0 and a["token_ratio_ci"] == [2.0, 2.0] and a["tool_call_ratio"] == 2.0
    assert "small_n" not in a
    small = oc.pilot_agreement(recs[:5], pilot, "forced_code")["by_task_type"]["science_mc"]
    assert small["small_n"] is True


def test_run_pool_runs_the_pilot_first_for_every_route_and_caps_the_total(monkeypatch, tmp_path):
    """Checks the order (pilot questions for all routes, then the rest) and that max_cost caps the total over all routes.
    Guards against: spending on the remaining pool before the pilot comparison, or a cap applied per route only."""
    order = []

    async def fake_answer(row, route, cfg=None):
        order.append((route, row["id"]))
        return {"id": row["id"], "route": route, "final_answer": "C", "tokens_out": 10, "tool_calls": 0,
                "cost": 1.0, "cost_source": "billed", "providers": ["Wafer"]}
    monkeypatch.setattr(oc, "answer_forced", fake_answer)
    monkeypatch.setattr(oc, "forced_config", lambda route: None)
    pilot = [_pilot_row(1)]
    pool = [_row(1), _row(2)]
    res = asyncio.run(oc.run_pool(pool, pilot, None, str(tmp_path), max_cost=100))
    assert order == [(rt, "mmlupro-1") for rt in oc.FORCED] + [(rt, "mmlupro-2") for rt in oc.FORCED]
    assert res["stopped"] is False and res["spent"] == 8.0 and res["pilot_stats"]["forced_code"]["all"]["agree"] == 1.0
    order.clear()
    for f in tmp_path.iterdir():
        f.unlink()
    res = asyncio.run(oc.run_pool(pool, pilot, None, str(tmp_path), max_cost=3))
    assert order == [(rt, "mmlupro-1") for rt in oc.FORCED[:3]] and res["stopped"] is True


def _rec(i, ok, cost=0.1, route="forced_rules"):
    return {"id": f"mmlupro-{i}", "route": route, "final_answer": "C" if ok else "A", "cost": cost, "correct": ok}


def test_run_forced_fixed_skips_failed_questions_and_ignores_error_none(monkeypatch, tmp_path):
    """Checks the fixed runner: ERROR None is not a failure, a question failing all 4 tries goes to the _failed file, and 5 failures in a row stop the run.
    Guards against: self_check's empty check step counted as a failed call, or one bad question killing the whole run."""
    import pytest
    from flotilla.core.trace import Sample
    sleeps = []

    async def no_wait(s):
        sleeps.append(s)
    monkeypatch.setattr(oc.asyncio, "sleep", no_wait)

    async def fake_answer(item, route, cfg, tr):   # the ERROR None sample self_check writes, then an answer
        tr.add_samples("q:check", "fp8", [Sample(text="ERROR None", final_answer=None, confidence=None, tokens_in=0,
                                                 tokens_out=0, latency_s=0)])
        tr.add_samples("q", "fp8", [Sample(text="x", final_answer="C", confidence=None, tokens_in=1, tokens_out=2,
                                           latency_s=0)])
        tr.final_answer = "C"
    monkeypatch.setattr(oc.system, "answer", fake_answer)
    monkeypatch.setattr(oc, "grade", lambda row, a, tests=None: a == "C")
    out = tmp_path / "forced_api_self_check.jsonl"
    recs = asyncio.run(oc.run_forced_fixed([_row(1)], "self_check", None, str(out)))
    assert [r["correct"] for r in recs] == [True]

    async def fail(row, route, cfg=None):
        raise oc.CallFailed(f"{row['id']}: provider returned 500")
    monkeypatch.setattr(oc, "answer_forced_fixed", fail)
    with pytest.raises(RuntimeError, match="5 questions failed in a row"):
        asyncio.run(oc.run_forced_fixed([_row(i) for i in range(2, 9)], "self_check", None, str(out)))
    failed = [json.loads(l) for l in open(tmp_path / "forced_api_self_check_failed.jsonl")]
    assert [f["id"] for f in failed] == [f"mmlupro-{i}" for i in range(2, 7)]
    assert sleeps[:3] == [10, 30, 60] and len(oc.load_records(str(out))) == 1


def test_rerun_ids_backs_up_removes_reruns_and_reports(monkeypatch, tmp_path, capsys):
    """Checks rerun_ids: a timestamped backup, only the given ids of that route removed and rerun, before/after accuracy printed, max_cost capping the rerun only.
    Guards against: losing the old answers, rerunning or deleting the wrong records, or a cap counted against the file's earlier spend."""
    import pytest
    out = tmp_path / "forced_api_forced_rules.jsonl"
    old = [_rec(1, False), _rec(2, False), _rec(3, True, cost=5.0), _rec(1, True, route="self_check")]
    out.write_text("".join(json.dumps(r) + "\n" for r in old))

    async def fake(row, route, cfg=None):
        return {"id": row["id"], "route": route, "final_answer": "C", "cost": 0.2, "tokens_out": 900, "tool_calls": 1}
    monkeypatch.setattr(oc, "answer_forced_fixed", fake)
    monkeypatch.setattr(oc, "grade", lambda row, a, tests=None: a == "C")
    rows = [_row(i) for i in (1, 2, 3)]
    with pytest.raises(ValueError, match="not pool rows"):
        asyncio.run(oc.rerun_ids("forced_rules", ["mmlupro-9"], str(tmp_path), None, 1.0, rows=rows))
    res = asyncio.run(oc.rerun_ids("forced_rules", ["mmlupro-1", "mmlupro-2"], str(tmp_path), None, 1.0, rows=rows))
    assert res["before"] == "0/2 (0.0%)" and res["after"] == "2/2 (100.0%)" and res["cost"] == 0.4
    backups = list((tmp_path / "backups").glob("forced_api_forced_rules.*.jsonl"))
    assert len(backups) == 1 and backups[0].read_text() == "".join(json.dumps(r) + "\n" for r in old)
    now = [json.loads(l) for l in open(out)]
    assert sorted((r["route"], r["id"], r["correct"]) for r in now) == [
        ("forced_rules", "mmlupro-1", True), ("forced_rules", "mmlupro-2", True), ("forced_rules", "mmlupro-3", True),
        ("self_check", "mmlupro-1", True)]
    assert "before 0/2 (0.0%), after 2/2 (100.0%)" in capsys.readouterr().out
    res = asyncio.run(oc.rerun_ids("forced_rules", ["mmlupro-1"], str(tmp_path), None, 0.0, rows=rows))
    assert res["rerun"] == 0 and res["not_rerun"] == 1


def test_forced_rules_mc_question_reaches_constraint_check_without_constrained_response(monkeypatch):
    """Checks a science_mc question through the real forced_rules route (fake model listing constrained_response): constraint_check runs with no rule, the model sees no constrained_response, the drop is logged and stamped.
    Guards against: a rules path that skips the multiple-choice drop, as in the 2026-12-11 rerun (mmlupro-10662 checked "I" three times)."""
    cr = '```json\n{"rules": [{"instruction_id": "detectable_format:constrained_response", "kwargs": {}}]}\n```'
    seen = _patch_client(monkeypatch, [("", [("constraint_check", "C")]), (cr, []), ('{"final_answer": "C"}', [])])
    rec = asyncio.run(oc.answer_forced_fixed(ROW, "forced_rules"))
    (rules,) = rec["trace"]["ifeval_rules"].values()
    assert rules["rules"] == [] and rules["mc_drop"] == "mc-drop-v1"
    assert rules["dropped"][0]["why"] == "question lists answer options (multiple choice)"
    assert rec["trace"]["tools"][0]["detail"] == "0/0 rules met"
    tool_turn = seen[-1]["messages"][-1]
    assert tool_turn["role"] == "tool" and "constrained_response" not in tool_turn["content"]
    assert rec["final_answer"] == "C"


def test_runner_refuses_stale_code(monkeypatch, tmp_path):
    """Checks that stale_modules finds a loaded flotilla module whose file changed after import, that the runner and rerun_ids then stop before writing or backing up anything, and that a notebook patch does not count.
    Guards against: a git pull in a running Colab kernel leaving the old rules step in memory while the run looks up to date."""
    import importlib.util
    import pytest
    import sys as _sys
    src = tmp_path / "fake_stale.py"
    src.write_text("def f():\n    return 1\n")
    spec = importlib.util.spec_from_file_location("flotilla.fake_stale", src)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setitem(_sys.modules, "flotilla.fake_stale", mod)
    monkeypatch.setattr(oc.system.tools, "run_public_tests", lambda *a, **k: None)   # a notebook-style patch
    assert oc.stale_modules() == []
    src.write_text("def f():\n    x = 2\n    return x\n")
    assert oc.stale_modules() == ["flotilla.fake_stale.f"]
    out = tmp_path / "forced_api_forced_rules.jsonl"
    out.write_text(json.dumps({"id": "mmlupro-1", "route": "forced_rules", "cost": 0.1, "correct": False}) + "\n")
    with pytest.raises(RuntimeError, match="restart the runtime"):
        asyncio.run(oc.run_forced_fixed([_row(2)], "forced_rules", None, str(out)))
    with pytest.raises(RuntimeError, match="restart the runtime"):
        asyncio.run(oc.rerun_ids("forced_rules", ["mmlupro-1"], str(tmp_path), None, 1.0, rows=[_row(1)]))
    assert not (tmp_path / "backups").exists() and len(out.read_text().splitlines()) == 1


COST_CATS = [("math", "gsm8k"), ("math", "aime"), ("math", "math"), ("science_mc", "mmlu_pro"),
             ("instruction", "ifeval_like"), ("code", "lcb")]


class FakeTabPFN:
    """Stands in for TabPFNRegressor: predicts the mean of the log seconds it was fitted on; records the features."""
    seen = []

    def fit(self, X, y):
        FakeTabPFN.seen.append(X.shape[1])
        self.m = float(y.mean())
        return self

    def predict(self, X):
        import numpy as np
        return np.full(len(X), self.m)


def _cost_fixture(tmp_path):
    import gzip
    import pandas as pd
    ids = [f"q{i}" for i in range(6)]
    rt = {"id": ids, "task_type": [t for t, _ in COST_CATS], "source": [s for _, s in COST_CATS], "split": ["train"] * 6}
    for k, r in enumerate(("fast", "tools", "deep", "vote")):
        rt[f"{r}_correct"] = [i % 2 == k % 2 for i in range(6)]
        rt[f"{r}_wall_seconds"] = [10.0 * (k + 1) + i for i in range(6)]
    pd.DataFrame(rt).to_parquet(tmp_path / "rt.parquet")
    pd.DataFrame({"id": ids, "task": ["x" * (10 * i + 1) for i in range(6)]}).to_parquet(tmp_path / "pool.parquet")
    pilot = []
    for r, sec in (("forced_code", 100.0), ("forced_rules", 20.0), ("self_check", 40.0), ("forced_sympy", 1.0)):
        for i in range(12):
            pilot.append({"id": f"p{i}", "route": r, "tokens_out": 100 + i, "tokens_in": 50, "model_calls": 2, "calls": 2,
                          "tool_calls": 1, "hit_length": False, "verifier_verdict": "accept", "correct": "True",
                          "wall_seconds": sec * (1 + (i % 2))})
    with gzip.open(tmp_path / "pilot.jsonl.gz", "wt") as f:
        f.write("".join(json.dumps(p) + "\n" for p in pilot))
    for r in ("forced_code", "forced_rules", "self_check"):
        n = 5 if r == "self_check" else 6          # self_check has no API record for q5
        recs = [{"id": ids[i], "route": r, "tokens_out": 300, "tokens_in": 60, "model_calls": 3, "calls": 3,
                 "tool_calls": 2, "hit_length": False, "verifier_verdict": "accept", "correct": i < 3,
                 "wall_seconds": 9.0, "cost": 0.01} for i in range(n)]
        (tmp_path / f"forced_api_{r}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in recs))
    return ids


def test_build_cost_labels_one_row_per_question_with_gpu_and_tabpfn_costs(tmp_path, capsys):
    """Checks build_cost_labels on a fake pool: gpu_wall routes keep run-03's wall seconds and verdicts, forced routes get the fake TabPFN's smeared prediction (the pilot's mean seconds) from 19 features, API verdicts, forced_rules science_mc flagged, a missing API record left empty, parquet saved, oracles printed.
    Guards against: a cost table mixing up routes or units, training on the wrong route's pilot times, or dropping the uncertainty flag."""
    import math
    import pandas as pd
    ids = _cost_fixture(tmp_path)
    FakeTabPFN.seen = []
    t = oc.build_cost_labels(str(tmp_path), router_table=str(tmp_path / "rt.parquet"),
                             pilot=str(tmp_path / "pilot.jsonl.gz"), pool=str(tmp_path / "pool.parquet"),
                             make_model=FakeTabPFN)
    assert list(t.id) == ids and FakeTabPFN.seen == [19, 19, 19]
    for r in ("fast", "tools", "deep", "vote", "forced_code", "forced_rules", "self_check"):
        assert f"{r}_correct" in t and f"{r}_cost_s" in t
    assert not any(c.startswith(("deep_tools", "vote_tools", "forced_sympy")) for c in t.columns)
    assert list(t.deep_cost_s) == [30.0 + i for i in range(6)] and list(t.fast_correct) == [i % 2 == 0 for i in range(6)]
    assert all(abs(c - 150.0) < 1e-6 for c in t.forced_code_cost_s)     # mean of 100 and 200 s
    assert all(abs(c - 30.0) < 1e-6 for c in t.forced_rules_cost_s)
    assert list(t.forced_rules_correct) == [True, True, True, False, False, False]
    assert math.isnan(t.self_check_cost_s[5]) and t.self_check_correct.isna()[5]
    assert list(t.forced_rules_cost_uncertain) == [tt == "science_mc" for tt, _ in COST_CATS]
    saved = pd.read_parquet(tmp_path / "router_train_7.parquet")
    assert len(saved) == 6 and list(saved.id) == ids
    printed = capsys.readouterr().out
    assert "oracle, 7 routes:" in printed and "oracle, 6 routes without fast:" in printed


def test_route_set_config_is_the_decision_and_oracle_cost_takes_the_cheapest_right_route():
    """Checks that configs/route_sets/router_7.json holds the 7 decided routes (fast, tools, deep, vote, forced_code, forced_rules, self_check) and its 3 drops, and that oracle_cost takes the cheapest right route per question.
    Guards against: the router choosing from a route list that drifts from the decision record, or an oracle cost that counts wrong or missing routes."""
    import pandas as pd
    from flotilla.routers import route_set
    assert route_set.routes() == ["fast", "tools", "deep", "vote", "forced_code", "forced_rules", "self_check"]
    assert route_set.routes(cost="tabpfn_pilot") == ["forced_code", "forced_rules", "self_check"]
    assert route_set.load()["dropped"] == ["deep_tools", "vote_tools", "forced_sympy"]
    t = pd.DataFrame({"a_correct": [True, False, None], "a_cost_s": [5.0, 1.0, 1.0],
                      "b_correct": [True, True, False], "b_cost_s": [2.0, 3.0, float("nan")]})
    o = oc.oracle_cost(t, ["a", "b"])
    assert o["right"] == 2 and o["mean_cost_s"] == 2.5 and o["oracle_pct"] == 66.7


def _router_fixture(tmp_path, n=400):
    import numpy as np
    import pandas as pd
    ids = [f"q{i}" for i in range(n)]
    t = {"id": ids, "task_type": ["math" if i % 2 else "science_mc" for i in range(n)],
         "split": ["train" if i < 300 else "dev" for i in range(n)]}
    for r in ("fast", "tools", "deep", "vote", "forced_code", "forced_rules", "self_check"):
        t[f"{r}_correct"] = [r == "vote" or (r == "fast" and i % 2 == 1) for i in range(n)]
        t[f"{r}_cost_s"] = [{"fast": 10.0, "deep": 100.0, "vote": 500.0}.get(r, 50.0)] * n
    t["self_check_correct"][0] = None
    pd.DataFrame(t).to_parquet(tmp_path / "router_train_7.parquet")
    pd.DataFrame({"id": ids, "task": [f"question {i}" for i in ids]}).to_parquet(tmp_path / "pool.parquet")
    pd.DataFrame({"id": ids, "deep_output_tokens": [100] * n, "deep_wall_seconds": [5.0] * n}).to_parquet(tmp_path / "rt.parquet")
    (tmp_path / "f500.json").write_text(json.dumps({"pilot_153": ids[:20]}))
    return ids, np


def test_router_data_returns_the_race_split_and_cached_embeddings(tmp_path):
    """Checks router_data: ids, texts, table, task types, train ids = train split minus test300, test300 as the race draws it, and the embeddings race_routers cached (None when not cached).
    Guards against: a hand-trained router using a different split or test set than the race it is compared with."""
    ids, np = _router_fixture(tmp_path)
    paths = dict(pool=str(tmp_path / "pool.parquet"), router_table=str(tmp_path / "rt.parquet"),
                 forced500=str(tmp_path / "f500.json"))
    d = oc.router_data(str(tmp_path), **paths)
    from flotilla.routers import route_picker as rp
    assert d["test_ids"] == rp.test300_ids(str(tmp_path / "rt.parquet"), ids[:20]) and len(d["test_ids"]) == 300
    assert not set(d["train_ids"]) & set(d["test_ids"]) and set(d["train_ids"]) <= set(ids[:300])
    assert d["ids"] == ids and d["texts"]["q3"] == "question q3" and d["task_type"]["q3"] == "math" and d["X"] is None
    cache = oc._emb_cache(str(tmp_path), ids, rp.ENCODER)
    cache.parent.mkdir()
    np.save(cache, np.eye(len(ids), 4))
    d = oc.router_data(str(tmp_path), **paths)
    assert d["X"]["q1"].tolist() == [0, 1, 0, 0] and d["embeddings_file"] == str(cache)


def test_eval_router_scores_like_the_race(tmp_path, capsys):
    """Checks eval_router: accuracy, mean cost and pick share of the given picks (list or dict), always_vote, always_deep and the oracle on the same questions, an unknown route refused, a pick with no verdict counted wrong and listed.
    Guards against: hand-trained routers scored differently from race_routers' numbers."""
    import pandas as pd
    import pytest
    _router_fixture(tmp_path)
    t = pd.read_parquet(tmp_path / "router_train_7.parquet")
    test = ["q0", "q1", "q2", "q3"]
    res = oc.eval_router(["self_check", "fast", "vote", "fast"], test, t)
    assert res["router"] == {"n": 4, "accuracy": 75.0, "mean_cost_s": 142.5, "share": {"fast": 50.0, "vote": 25.0, "self_check": 25.0}}
    assert res["unavailable"] == ["q0"] and res["always_vote"]["accuracy"] == 100.0
    assert res["always_deep"]["accuracy"] == 0.0 and res["oracle"]["mean_cost_s"] == 255.0
    assert oc.eval_router({i: "vote" for i in test}, test, t)["router"]["mean_cost_s"] == 500.0
    with pytest.raises(ValueError, match="not in router_7"):
        oc.eval_router(["deep_tools"] * 4, test, t)
    assert "router | 75.0 | 142.5" in capsys.readouterr().out


def _chain_fixture(tmp_path):
    import pandas as pd
    ids, np = _router_fixture(tmp_path)
    rt = pd.read_parquet(tmp_path / "rt.parquet")
    ans = {"fast": "1/2", "tools": "0.6", "deep": "\\frac{1}{2}", "vote": "0.5"}
    for r, a in ans.items():
        rt[f"{r}_answer"] = [a if i % 2 else ("B" if r != "tools" else "C") for i in range(len(ids))]
    rt.loc[rt.id == "q0", "vote_answer"] = "b) the second option"
    rt.to_parquet(tmp_path / "rt.parquet")
    t = pd.read_parquet(tmp_path / "router_train_7.parquet")
    tr = [{"id": i, "route": r, "correct": bool(t.at[k, f"{r}_correct"]), "verifier_verdict": "accept",
           "verifier_attempts": 1, "hit_length": False, "tokens_out": 100, "tokens_in": 50, "model_calls": 1,
           "tool_calls": 0} for k, i in enumerate(ids) for r in ans if not (r == "tools" and i == "q5")]
    tr[[k for k, x in enumerate(tr) if x["id"] == "q2" and x["route"] == "deep"][0]]["correct"] = True
    tr[[k for k, x in enumerate(tr) if x["id"] == "q1" and x["route"] == "fast"][0]] |= {
        "verifier_verdict": "reject", "verifier_attempts": 2, "hit_length": True}
    pd.DataFrame(tr).to_parquet(tmp_path / "traces.parquet")
    for r in ("forced_code", "forced_rules", "self_check"):
        with open(tmp_path / f"forced_api_{r}.jsonl", "w") as f:
            for i in ids[:4]:
                sc = [{"round": 1, "answer": "7", "passed": False, "revised": "8"}] if r == "self_check" else []
                trace = {"verifier": {"attempts": [{"attempt": 1}, {"attempt": 2}], "verdict": "reject"},
                         "self_check": sc}
                f.write(json.dumps({"id": i, "route": r, "final_answer": "1/2" if i != "q0" else "(B)",
                                    "correct": r == "vote", "tokens_out": 7, "tokens_in": 3, "model_calls": 2,
                                    "tool_calls": 1, "hit_length": False, "verifier_verdict": "reject",
                                    "self_check_rounds": len(sc), "trace": trace}) + "\n")
    return ids, dict(pool=str(tmp_path / "pool.parquet"), router_table=str(tmp_path / "rt.parquet"),
                     forced500=str(tmp_path / "f500.json"), traces=str(tmp_path / "traces.parquet"))


def test_chain_env_joins_runs_signals_and_agreement(tmp_path, capsys):
    """Checks chain_env: one row per (id, route) with router_train_7's correct and cost_s, normalized answers, regular-route signals from the traces and forced-route signals from the API records (verifier attempts, self_check flags), every route pair's agreement (sympy for math, None without a saved run), and router_data's split.
    Guards against: an offline chain policy trained on verdicts, costs or splits that differ from the router's, or on answers compared as raw strings."""
    ids, paths = _chain_fixture(tmp_path)
    env = oc.chain_env(str(tmp_path), **paths)
    d = oc.router_data(str(tmp_path), **{k: v for k, v in paths.items() if k != "traces"})
    assert env["ids"] == d["ids"] and env["test_ids"] == d["test_ids"] and env["train_ids"] == d["train_ids"]
    runs, ag = env["runs"], env["agree"]
    assert len(runs) == 400 * 7 and len(ag) == 400 * 21 and env["routes"][0] == "fast"
    f1 = runs.loc[("q1", "fast")]
    assert f1.correct is True and f1.cost_s == 10.0 and f1.verifier_attempts == 2 and f1.hit_length
    assert f1.norm_answer == "1/2" and f1.self_check_rounds != f1.self_check_rounds   # NaN: not self_check
    assert runs.loc[("q2", "deep")].correct is False          # router_train_7's verdict, not the trace's
    sc = runs.loc[("q1", "self_check")]
    assert sc.has_run and sc.verifier_attempts == 2 and sc.self_check_failed and sc.self_check_revised
    assert not runs.loc[("q9", "self_check")].has_run and runs.loc[("q0", "forced_code")].norm_answer == "B"
    a = ag.set_index(["id", "route_a", "route_b"]).answers_agree
    assert a[("q1", "fast", "deep")] is True and a[("q1", "fast", "tools")] is False   # 1/2 vs \frac{1}{2}; 0.6
    assert a[("q0", "fast", "vote")] is True and a[("q0", "fast", "tools")] is False   # B vs "b) ..."; C
    assert a[("q5", "fast", "tools")] is None and a[("q9", "fast", "self_check")] is None
    assert a[("q0", "fast", "forced_code")] is True
    out = capsys.readouterr().out
    assert "self_check 4" in out and "'deep': 1" in out


def test_eval_chain_scores_stop_or_escalate_like_eval_router(tmp_path, capsys):
    """Checks eval_chain: the final route's verdict, step 1 cost plus the escalation's, escalation rate, the same baselines as eval_router, and refusals (unknown route, escalating to the step-1 route).
    Guards against: chain results scored on another scale than the router race, or a chain that 'escalates' to the run it already has."""
    import pytest
    ids, paths = _chain_fixture(tmp_path)
    env = oc.chain_env(str(tmp_path), sympy=False, **paths)
    test = ["q0", "q1", "q2", "q3"]
    res = oc.eval_chain(["fast"] * 4, ["vote", "stop", "self_check", "stop"], test, env)
    c = res["chain"]
    assert c["accuracy"] == 75.0 and c["escalation_rate"] == 50.0 and c["mean_cost_s"] == (510 + 10 + 60 + 10) / 4
    assert c["escalated_to"] == {"vote": 25.0, "self_check": 25.0} and res["unavailable"] == []
    assert res["always_vote"]["accuracy"] == 100.0 and res["always_deep"]["accuracy"] == 0.0
    assert oc.eval_chain({i: "fast" for i in test}, {i: "stop" for i in test}, test, env)["chain"]["accuracy"] == 50.0
    with pytest.raises(ValueError, match="cannot be rerun"):
        oc.eval_chain(["deep"] * 4, ["deep"] * 4, test, env)
    with pytest.raises(ValueError, match="not in the route set"):
        oc.eval_chain(["fast"] * 4, ["deep_tools"] * 4, test, env)
    assert "chain | 75.0" in capsys.readouterr().out


def test_norm_answer_makes_answers_comparable_across_routes():
    """Checks norm_answer: math option letters become the option's value, LaTeX and plain forms meet, science_mc keeps the letter, code drops fences and blank lines, empty answers are None.
    Guards against: agreement signals that call equal answers different because of formatting."""
    q = "Pick.\nA. 0.10\nB. 0.25"
    assert oc.norm_answer("math", "B", q) == oc.norm_answer("math", "0.25", q) == "0.25"
    assert oc.norm_answer("math", "$\\text{40}$") == "40" and oc.norm_answer("science_mc", " c) x") == "C"
    assert oc.norm_answer("code", "```python\nx = 1  \n\nprint(x)\n```") == "x = 1\nprint(x)"
    assert oc.norm_answer("instruction", "Hello   World") == "hello world" and oc.norm_answer("math", None) is None
    assert oc.answers_agree("math", "1/2", "\\frac{1}{2}") and not oc.answers_agree("math", "1/2", None)


def test_regrade_router_train_swaps_regular_verdicts_and_keeps_costs(tmp_path, capsys):
    """Checks regrade_router_train: the gpu_wall routes take grader 2's verdicts, costs and forced routes stay, the old table is backed up, and a table whose wall seconds differ from the costs is refused.
    Guards against: regular routes graded by grader 1 next to forced routes graded by grader 2, or a rebuild that silently changes costs."""
    import pandas as pd
    import pytest
    ids, _ = _router_fixture(tmp_path, n=6)
    old = pd.read_parquet(tmp_path / "router_train_7.parquet")
    g2 = {"id": ids}
    for r, c in (("fast", 10.0), ("tools", 50.0), ("deep", 100.0), ("vote", 500.0)):
        g2[f"{r}_correct"] = [r == "deep"] * 6
        g2[f"{r}_wall_seconds"] = [c] * 6
    pd.DataFrame(g2).to_parquet(tmp_path / "g2.parquet")
    new = oc.regrade_router_train(str(tmp_path), router_table=str(tmp_path / "g2.parquet"))
    assert new["deep_correct"].tolist() == [True] * 6 and new["fast_correct"].tolist() == [False] * 6
    for c in old.columns:
        if not c.endswith("_correct") or c.split("_correct")[0] not in ("fast", "tools", "deep", "vote"):
            assert new[c].equals(old[c]), c
    assert pd.read_parquet(tmp_path / "router_train_7.parquet")["deep_correct"].all()
    assert len(list((tmp_path / "backups").glob("router_train_7.*.parquet"))) == 1
    assert "deep | 0/6 (0.0%) | 6/6 (100.0%) | 6, 0" in capsys.readouterr().out
    g2["vote_wall_seconds"] = [499.0] * 6
    pd.DataFrame(g2).to_parquet(tmp_path / "g2.parquet")
    with pytest.raises(ValueError, match="wall seconds differ"):
        oc.regrade_router_train(str(tmp_path), router_table=str(tmp_path / "g2.parquet"))
