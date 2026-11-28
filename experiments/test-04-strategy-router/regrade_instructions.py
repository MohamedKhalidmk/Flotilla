"""Regrade run-03's 236 instruction rows with RLVR-IFeval's ground-truth rule from the full trace answers (2026-11-28).
Ran on Trillium's old layout (flotilla.label_loop); args: per_question.jsonl ground_truth.json answers.json.gz pilot_ids.json out."""
import json, gzip, sys
from collections import Counter

from flotilla.label_loop import grade   # Trillium's old layout; same grade() as flotilla/routers/label_loop.py
from flotilla import tools
SANITY_CASES = [
    ({"task_type": "math", "task": "x", "gold": "\\frac{7}{24}"}, "7/24", True),
    ({"task_type": "math", "task": "x", "gold": "40\\text{ min}"}, "40", True),
    ({"task_type": "math", "task": "x", "gold": "35"}, "35", True),
    ({"task_type": "math", "task": "x", "gold": "\\frac{7}{24}"}, "7/25", False),
    ({"task_type": "math", "task": "x", "gold": "35"}, "36", False),
    ({"task_type": "science_mc", "task": "x", "gold": "B"}, "B", True),
    ({"task_type": "science_mc", "task": "x", "gold": "B"}, "C", False),
    ({"task_type": "instruction", "task": "x", "ground_truth": {"func_name": "validate_lowercase"}}, "all lower case here", True),
    ({"task_type": "instruction", "task": "x", "ground_truth": {"func_name": "validate_lowercase"}}, "Not Lower Case", False),
    ({"task_type": "instruction", "task": "x", "ground_truth": {"func_name": "validate_forbidden_words",
                                                                 "forbidden_words": ["lampful"]}}, "negative", True),
    ({"task_type": "instruction", "task": "x", "ground_truth": {"func_name": "validate_forbidden_words",
                                                                 "forbidden_words": ["lampful"]}}, "a lampful of oil", False),
]


def assert_grader_sane() -> int:
    """Grades SANITY_CASES and raises RuntimeError naming every case that comes out wrong (and why, for math: the
    sympy_check detail, e.g. a missing module). Call it before any grading or regrade run. Returns the number of cases."""
    bad = []
    for item, answer, want in SANITY_CASES:
        try:
            got = grade(item, answer)
        except Exception as e:  # noqa: BLE001 - an import error here is exactly what the check is for
            got = f"error: {type(e).__name__}: {e}"
        if got is not want:
            why = ""
            if item["task_type"] == "math":
                why = f" (sympy_check: {tools.sympy_check(answer, item['gold']).get('detail')})"
            bad.append(f"{item['task_type']} answer {answer!r} gold {item.get('gold') or item.get('ground_truth')}: "
                       f"expected {want}, got {got}{why}")
    if bad:
        raise RuntimeError("grader sanity check failed; stop and fix the environment before grading:\n  "
                           + "\n  ".join(bad))
    return len(SANITY_CASES)


IN = sys.argv[1]; PQ_ROWS = sys.argv[2]; ANS = sys.argv[3]; PILOT = sys.argv[4]; OUT = sys.argv[5]
R = ["fast", "tools", "deep", "deep_tools", "vote", "vote_tools"]
print("sanity cases passed:", assert_grader_sane())
gts = json.load(open(PQ_ROWS))
ans = json.load(gzip.open(ANS))
pilot = set(json.load(open(PILOT))["instruction"])
rows = [json.loads(l) for l in open(IN)]
old = Counter(); new = Counter(); po = Counter(); pn = Counter(); flips = Counter(); prefix_bad = 0
for r in rows:
    if r["task_type"] != "instruction":
        continue
    it = {"task_type": "instruction", "task": "", "ground_truth": gts[int(r["id"].split("-", 1)[1])]}
    for s in R:
        full = ans[s][r["id"]]["final_answer"]
        if (full or "")[:500] != (r[s].get("answer") or "")[:500]:
            prefix_bad += 1
        g = grade(it, full)
        o = r[s]["correct"]
        old[s] += o; new[s] += g; flips[(s, o, g)] += 1
        if r["id"] in pilot:
            po[s] += o; pn[s] += g
        r[s]["correct_old_grader"] = o
        r[s]["correct"] = g
    r["label_old_grader"] = r["label"]
    r["label"] = next((s for s in R if r[s]["correct"]), "none")
with open(OUT, "w") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")
print("stored-answer prefix mismatches:", prefix_bad)
print("pilot 36, old -> new:", {s: f"{po[s]}->{pn[s]}" for s in R})
print("all 236, old -> new:", {s: f"{old[s]}->{new[s]}" for s in R})
print("flips:", {f"{s} {o}->{g}": n for (s, o, g), n in sorted(flips.items()) if o != g})
