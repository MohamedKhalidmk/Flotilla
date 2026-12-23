import asyncio
import json
from types import SimpleNamespace as NS

import pytest

from flotilla.core import system
from flotilla.core.trace import Trace


def _reply(r):
    """A fake chat completion: a string is plain content; {"tool": (name, input)} is one native tool call;
    {"content": ..., "reasoning": ...} sets both."""
    if isinstance(r, dict) and "tool" in r:
        name, arg = r["tool"]
        msg = NS(content=r.get("content", ""), reasoning_content=r.get("reasoning"),
                 tool_calls=[NS(id="c1", function=NS(name=name, arguments=json.dumps({"input": arg})))])
        fin = "tool_calls"
    else:
        r = r if isinstance(r, dict) else {"content": r}
        msg = NS(content=r.get("content", ""), reasoning_content=r.get("reasoning"), tool_calls=None)
        fin = "stop"
    return NS(choices=[NS(message=msg, finish_reason=fin)], usage=NS(prompt_tokens=100, completion_tokens=10))


def _run(item, cfg, replies, monkeypatch):
    calls = []

    async def create(name, srv, client, msgs, cfg_, temperature, **extra):
        role = name.split(":")[1] if ":" in name else "solve"
        calls.append({"role": role, "msgs": [dict(m) for m in msgs], "extra": extra, "srv": srv, "temperature": temperature})
        return _reply(replies[role].pop(0))
    monkeypatch.setattr(system, "_create", create)
    monkeypatch.setattr(system, "client_for", lambda srv: None)
    tr = Trace(run_id="t", protocol_version="p", prompt_versions={}, benchmark="b", item_id="1", split="dev")
    return asyncio.run(system.answer(item, {}, cfg, tr)), calls


def _cfg(**kw):
    srv = {"q": {"url": "u", "model": "m", "quant": "w4a16", "native_tools": True}}
    return system.SystemConfig(servers=srv, solvers=["q"], verifier=False, **kw)


def test_forced_route_names_its_tool_on_the_first_call_only(monkeypatch):
    """Checks that a forced route sends tool_choice naming its tool on the first call, plain tools afterwards and no tools on the last round, and adds the forced-tool wording to the system message.
    Guards against: "required" (any tool) instead of the named tool, or a forced choice repeated on every round."""
    item = {"item_id": "1", "task": "Sum of primes below 10?", "task_type": "math"}
    replies = {"solve": [{"tool": ("python_exec", "print(2+3+5+7)")}, {"tool": ("sympy", "2+3+5+7")},
                         '{"final_answer": "17"}']}
    tr, calls = _run(item, _cfg(tools=True, forced_tool="python_exec", tool_rounds=2), replies, monkeypatch)
    assert calls[0]["extra"]["tool_choice"] == {"type": "function", "function": {"name": "python_exec"}}
    assert "tool_choice" not in calls[1]["extra"] and calls[1]["extra"].get("tools")
    assert "tools" not in calls[2]["extra"]                       # last round: answer, no tools
    assert "You must use python_exec" in calls[0]["msgs"][0]["content"] and tr.final_answer == "17"


def test_reasoning_is_sent_back_across_tool_rounds(monkeypatch):
    """Checks that the assistant turn sent after a tool round carries that round's reasoning, and that keep_reasoning false leaves it out.
    Guards against: Qwen restarting its thinking after every tool result (run-04's Deep+Tools and Vote+Tools)."""
    item = {"item_id": "1", "task": "2+2?", "task_type": "math"}
    replies = lambda: {"solve": [{"tool": ("python_exec", "print(4)"), "reasoning": "I will compute 2+2."},
                                 '{"final_answer": "4"}']}
    _, calls = _run(item, _cfg(tools=True), replies(), monkeypatch)
    turn = [m for m in calls[1]["msgs"] if m["role"] == "assistant"][0]
    assert turn["reasoning"] == "I will compute 2+2." and turn["tool_calls"]
    _, calls = _run(item, _cfg(tools=True, keep_reasoning=False), replies(), monkeypatch)
    assert "reasoning" not in [m for m in calls[1]["msgs"] if m["role"] == "assistant"][0]


def test_interpreter_error_reaches_qwen_and_the_trace(monkeypatch):
    """Checks that a failing python_exec program's error text is in the tool message Qwen gets next and in the trace's detail field.
    Guards against: errors Qwen could not read, or a trace that hides why a tool call failed."""
    item = {"item_id": "1", "task": "det?", "task_type": "math"}
    replies = {"solve": [{"tool": ("python_exec", "import numpy_not_installed_xyz")}, '{"final_answer": "5"}']}
    tr, calls = _run(item, _cfg(tools=True, forced_tool="python_exec"), replies, monkeypatch)
    tool_msg = [m for m in calls[1]["msgs"] if m["role"] == "tool"][0]["content"]
    assert "ModuleNotFoundError" in tool_msg
    assert tr.tools[0]["ok"] is False and "ModuleNotFoundError" in tr.tools[0]["detail"]


def test_self_check_pass_stops_after_one_check(monkeypatch):
    """Checks that F40 runs a check with python_exec forced and thinking off, and stops when the program prints CHECK PASS, keeping the answer.
    Guards against: revisions after a passing check, or a check run with thinking on."""
    item = {"item_id": "1", "task": "17*23?", "task_type": "math"}
    replies = {"solve": ['{"final_answer": "391"}'],
               "check": [{"tool": ("python_exec", "print('CHECK PASS' if 17*23 == 391 else 'CHECK FAIL: no')")}]}
    tr, calls = _run(item, _cfg(self_check_rounds=3), replies, monkeypatch)
    chk = [c for c in calls if c["role"] == "check"]
    assert len(chk) == 1 and chk[0]["extra"]["tool_choice"]["function"]["name"] == "python_exec"
    assert chk[0]["srv"]["request"]["extra_body"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert tr.final_answer == "391" and tr.self_check[0]["passed"] and len(tr.self_check) == 1


def test_self_check_fail_revises_and_unchanged_answer_stops(monkeypatch):
    """Checks that a failing check leads to a revision that sees the program and its output, that a changed answer is checked again, and that an unchanged answer stops (CRITIC's rule).
    Guards against: endless check-revise loops, or a revision that never sees why the check failed."""
    item = {"item_id": "1", "task": "17*23?", "task_type": "math"}
    replies = {"solve": ['{"final_answer": "381"}', '{"final_answer": "391"}', '{"final_answer": "391"}'],
               "check": [{"tool": ("python_exec", "print('CHECK FAIL: 17*23 is', 17*23)")},
                         {"tool": ("python_exec", "print('CHECK FAIL: still unsure')")}]}
    tr, calls = _run(item, _cfg(self_check_rounds=3), replies, monkeypatch)
    revise = [c for c in calls if c["role"] == "solve"][1]["msgs"][-1]["content"]
    assert "CHECK FAIL: 17*23 is 391" in revise and "381" in revise
    assert tr.final_answer == "391" and len(tr.self_check) == 2 and tr.self_check[1]["revised"] == "391"
    assert sum(1 for m in tr.models if m["name"] in ("q:check", "q:revise")) == 4   # every call counted


def test_self_check_error_is_a_fail_and_three_rounds_at_most(monkeypatch):
    """Checks that a check program that raises counts as a fail with its error shown to the revision, and that the loop stops after three rounds.
    Guards against: a crashing check read as a pass, or more than three check-revise rounds."""
    item = {"item_id": "1", "task": "x?", "task_type": "math"}
    replies = {"solve": ['{"final_answer": "1"}', '{"final_answer": "2"}', '{"final_answer": "3"}', '{"final_answer": "4"}'],
               "check": [{"tool": ("python_exec", "raise ValueError('boom')")}] * 3}
    tr, calls = _run(item, _cfg(self_check_rounds=3), replies, monkeypatch)
    assert len(tr.self_check) == 3 and not any(r["passed"] for r in tr.self_check)
    assert "ValueError: boom" in tr.self_check[0]["output"] and tr.final_answer == "4"


def test_check_verdict_reads_the_last_check_line():
    """Checks that only a final CHECK PASS line passes, and that no line, a FAIL, or PASS followed by FAIL does not.
    Guards against: a program that prints PASS early and fails later being taken as a pass."""
    assert system.check_verdict("x\nCHECK PASS\n") and system.check_verdict("CHECK PASS: nothing to compute")
    assert not system.check_verdict("CHECK PASS\nCHECK FAIL: late") and not system.check_verdict("no verdict")


def test_ground_truth_grading_uses_open_instruct_rules():
    """Checks that instruction answers are graded by the question's RLVR-IFeval ground-truth rule (open-instruct's function), that string options are split before the choice check, and that a JSON-format rule is met by the loop.
    Guards against: the old regex grader that found a rule in only 106 of 236 questions, or a choice check that passes any answer."""
    from flotilla.core.ifeval_rules import grade_ground_truth, split_options
    from flotilla.core.vendor.open_instruct_if_functions import IF_FUNCTIONS_MAP
    rlvr = ["validate_sections", "verify_keyword_frequency", "validate_quotation", "validate_highlighted_sections",
            "verify_postscript", "validate_uppercase", "validate_placeholders", "validate_no_commas",
            "validate_json_format", "validate_lowercase", "verify_bullet_points", "verify_letter_frequency",
            "validate_frequency_capital_words", "validate_end", "validate_word_constraint", "validate_forbidden_words",
            "validate_two_responses", "validate_choice", "verify_paragraph_count", "validate_paragraphs",
            "validate_title", "verify_keywords", "verify_sentence_constraint", "validate_repeat_prompt"]
    assert set(rlvr) <= set(IF_FUNCTIONS_MAP)
    gt = lambda **k: json.dumps({"func_name": k.pop("f"), "N": None, "options": None, **k})
    assert grade_ground_truth("a b c d e f g h i j k l m n o", gt(f="validate_word_constraint", N=14, quantifier="at least"))
    assert not grade_ground_truth("C", gt(f="validate_word_constraint", N=14, quantifier="at least"))
    assert split_options("a), b), c), d)") == ["a)", "b)", "c)", "d)"] and split_options("yes/no/maybe") == ["yes", "no", "maybe"]
    assert grade_ground_truth("I know", gt(f="validate_choice", options="I know or I don't know"))
    assert not grade_ground_truth("Zebra", gt(f="validate_choice", options="I know or I don't know"))
    assert grade_ground_truth("anything", gt(f="validate_json_format")) and not grade_ground_truth("", gt(f="validate_title"))


def test_label_grader_prefers_ground_truth():
    """Checks that the label grader uses an instruction item's ground_truth when it has one and the old regex otherwise.
    Guards against: the relabel still grading instructions with the regex, or old labels changing meaning."""
    from flotilla.routers.label_loop import grade
    gt = json.dumps({"func_name": "validate_lowercase"})
    assert grade({"task_type": "instruction", "task": "anything", "ground_truth": gt}, "all lower case")
    assert not grade({"task_type": "instruction", "task": "anything", "ground_truth": gt}, "Not Lower")
    assert grade({"task_type": "instruction", "task": "Write a note."}, "Not Lower")   # no rule found by the regex


def test_rule_list_parsing_drops_unknown_ids_and_bad_arguments():
    """Checks that constraint_check v2 keeps listed rules whose ID and arguments build an official checker, drops unknown IDs and bad arguments, and checks a draft with the official checkers.
    Guards against: a hallucinated rule ID or argument crashing the check or being counted as met."""
    pytest.importorskip("lm_eval")
    from flotilla.core.ifeval_rules import check_rules, parse_rules
    reply = ('```json\n{"rules": [{"instruction_id": "change_case:english_lowercase", "kwargs": {}}, '
             '{"instruction_id": "made:up", "kwargs": {}}, '
             '{"instruction_id": "detectable_format:number_bullet_lists", "kwargs": {"num_bullets": 3}}]}\n```')
    r = parse_rules(reply)
    assert r["parsed"] and [x["instruction_id"] for x in r["rules"]] == ["change_case:english_lowercase",
                                                                         "detectable_format:number_bullet_lists"]
    assert r["dropped"][0]["why"] == "unknown instruction_id"
    ok = check_rules(r["rules"], "* one\n* two\n* three")
    bad = check_rules(r["rules"], "* One\n* two")
    assert ok["ok"] and not bad["ok"] and bad["detail"] == "0/2 rules met"
    assert parse_rules("no json")["parsed"] is False


MC_Q = ("Which of the following does not contain oxygen?\n\nA. An alcohol\nB. An ether\nC. An amide\nD. An aldehyde\n"
        "E. An alkane")
CR = {"instruction_id": "detectable_format:constrained_response", "kwargs": {}}


def _list_rules(question, task_type, rules, monkeypatch):
    """list_rules with a fake rules reply and a fake parse (no lm_eval needed); the trace's route sets the task type."""
    from flotilla.core import ifeval_rules

    async def create(name, srv, client, msgs, cfg, temperature, **kw):
        return NS(choices=[NS(message=NS(content="{}"), finish_reason="stop")],
                  usage=NS(prompt_tokens=10, completion_tokens=5))
    monkeypatch.setattr(system, "_create", create)
    monkeypatch.setattr(system, "client_for", lambda srv: None)
    monkeypatch.setattr(ifeval_rules, "parse_rules", lambda text: {"rules": list(rules), "dropped": [], "parsed": True})
    tr = Trace(run_id="t", protocol_version="p", prompt_versions={}, benchmark="b", item_id="i", split="dev")
    tr.router = {"task_type": task_type}
    return asyncio.run(ifeval_rules.list_rules("qwen", {"model": "m"}, question, NS(), tr)), tr


def test_constrained_response_dropped_on_multiple_choice(monkeypatch):
    """Checks that the rules step drops constrained_response on a multiple-choice question (science_mc, options A-E), logs it under dropped and caches the filtered list.
    Guards against: the answer step obeying "My answer is yes/no/maybe" on MMLU-Pro, skipping its reasoning and guessing (2026-12-11: 89% -> 73%)."""
    other = {"instruction_id": "change_case:english_lowercase", "kwargs": {}}
    res, tr = _list_rules(MC_Q, "science_mc", [CR, other], monkeypatch)
    assert res["rules"] == [other]
    assert res["dropped"] == [{"rule": CR, "why": "question lists answer options (multiple choice)"}]
    assert tr.ifeval_rules[MC_Q]["rules"] == [other]


def test_constrained_response_kept_on_instruction_questions(monkeypatch):
    """Checks that constrained_response stays on an instruction question, even one quoting lettered options (rlvrif-2926), and on a question with no options.
    Guards against: the multiple-choice fix removing a rule an instruction question is graded on."""
    res, _ = _list_rules(MC_Q + "\nAnswer with one of: My answer is yes., My answer is no.", "instruction", [CR],
                         monkeypatch)
    assert res["rules"] == [CR] and res["dropped"] == []
    res, _ = _list_rules("Is the sky blue? Answer yes or no.", None, [CR], monkeypatch)
    assert res["rules"] == [CR] and res["dropped"] == []


def test_listed_options_finds_the_run_after_roman_numerals():
    """Checks the option detector: A-E lines, (A) lines, a run after roman-numeral statements (mmlupro-10622), and none for plain text or a lone A. line.
    Guards against: MMLU-Pro questions with I. II. III. statements escaping the fix."""
    from flotilla.core.ifeval_rules import listed_options
    assert listed_options(MC_Q) == 5
    assert listed_options("Q?\n(A) 1\n(B) 2\n(C) 3") == 3
    assert listed_options("Which hold?\nI. x\nII. y\nIII. z\n\nA. I only\nB. II only\nC. I and II") == 3
    assert listed_options("Write a poem.") == 0 and listed_options("A. one line only") == 0


def test_rules_step_reads_the_question_not_the_retry_note(monkeypatch):
    """Checks that after a verifier retry, constraint_check (v2 rules step and v1 checker) reads the original question, not the retry note.
    Guards against: the rules step listing rules for "Your previous answer was wrong..." (mmlupro-12046 via the API, 2026-12-11)."""
    from flotilla.core import ifeval_rules, tools
    seen = []

    async def fake_list(name, srv, question, cfg, trace):
        seen.append(question)
        return {"rules": [], "dropped": [], "parsed": True}
    monkeypatch.setattr(ifeval_rules, "list_rules", fake_list)
    monkeypatch.setattr(ifeval_rules, "check_rules", lambda rules, answer, q: {"ok": True, "output": [], "detail": q})
    monkeypatch.setattr(tools, "constraint_check", lambda task, answer, **kw: {"ok": True, "detail": task})
    msgs = [{"role": "system", "content": "You solve one task."}, {"role": "user", "content": MC_Q},
            {"role": "assistant", "content": "A"},
            {"role": "user", "content": system.retry_message("v2", "A", {"checks": [], "reason": "no final answer"})}]
    tr = Trace(run_id="t", protocol_version="p", prompt_versions={}, benchmark="b", item_id="i", split="dev")
    r = asyncio.run(system._tool_result("constraint_check", "draft", msgs, "q", {}, _cfg(constraint_v2=True), tr))
    assert seen == [MC_Q] and r["detail"] == MC_Q
    r = asyncio.run(system._tool_result("constraint_check", "draft", msgs, "q", {}, _cfg(), tr))
    assert r["detail"] == MC_Q
