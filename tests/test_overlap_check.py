"""scripts/colab/overlap_check.py: run-03's prompts, retry loop and the overlap pass rule, with a fake model call."""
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
