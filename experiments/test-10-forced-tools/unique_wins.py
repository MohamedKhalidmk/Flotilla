"""Unique wins and oracle gains on the 153 forced-route pilot questions, every column graded on full answers.

Inputs (no model calls, no GPU):
  --pilot   forced_pilot_answers.jsonl.gz  (private HF dataset mohamedkhaledmk7/flotilla-router-data): the 8 pilot
            routes, full answers, pilot grader (regraded 2026-11-28)
  --run03   experiments/test-04-strategy-router/runs/run-03/graded_pilot/per_question.jsonl: run-03/run-04's six base
            routes, instruction rows regraded on the full trace answers (2026-11-28)
  --forced500 forced500_ids.json (private HF dataset mohamedkhaledmk7/flotilla-pool): its pilot_153 list

    python experiments/test-10-forced-tools/unique_wins.py --pilot P --run03 R --forced500 F [--out result.json]
"""
import argparse
import gzip
import json
from collections import defaultdict

PILOT = ["fast", "tools", "deep", "deep_tools", "forced_code", "forced_sympy", "forced_rules", "self_check"]
FORCED = ["forced_code", "forced_sympy", "forced_rules", "self_check"]
BASE = ["fast", "tools", "deep", "deep_tools", "vote", "vote_tools"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pilot", required=True)
    ap.add_argument("--run03", required=True)
    ap.add_argument("--forced500", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    ids153 = set(json.load(open(a.forced500))["pilot_153"])
    col = defaultdict(dict)
    with gzip.open(a.pilot, "rt") as f:
        for line in f:
            r = json.loads(line)
            col[r["id"]]["p_" + r["route"]] = str(r["correct"]) == "True"
    with open(a.run03) as f:
        for line in f:
            q = json.loads(line)
            if q["id"] in ids153:
                for r in BASE:
                    col[q["id"]]["r4_" + r] = bool(q[r]["correct"])
    ids = sorted(col)
    assert set(ids) == ids153 and all(len(col[i]) == 14 for i in ids), "expected 153 questions x 14 columns"

    def unique(cols):
        out = {c: [] for c in cols}
        for i in ids:
            won = [c for c in cols if col[i][c]]
            if len(won) == 1:
                out[won[0]].append(i)
        return out

    def oracle(cols):
        return sum(any(col[i][c] for c in cols) for i in ids)

    pc, rc = ["p_" + r for r in PILOT], ["r4_" + r for r in BASE]
    comp = ["p_fast", "p_tools", "p_deep", "p_deep_tools"]
    table = {}
    for name, cols in (("pilot4", comp), ("run04_6", rc), ("both10", comp + rc)):
        o = oracle(cols)
        row = {"oracle": o, **{"+" + f: oracle(cols + ["p_" + f]) - o for f in FORCED}}
        row["+all4"] = oracle(cols + ["p_" + f for f in FORCED]) - o
        table[name] = row
    res = {"right": {c: sum(col[i][c] for i in ids) for c in pc + rc},
           "unique_8_pilot": unique(pc), "unique_6_run04": unique(rc), "unique_14": unique(pc + rc), "oracle": table}
    s = json.dumps(res, indent=1)
    print(s)
    if a.out:
        open(a.out, "w").write(s + "\n")


if __name__ == "__main__":
    main()
