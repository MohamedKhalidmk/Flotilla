# Pilot: unique wins and oracle gains (153 non-memory questions)

Corrected 2026-12-03: every column is now graded on full answers. The 2026-11-26 version (commit adf75d3) regraded
run-04's six base routes from the answers stored in per_question.jsonl, which are cut at 500 characters, so word-count
and length rules failed instruction answers that pass in full (see grader_audit.md, correction of 2026-11-28). Here
run-04's columns come from run-03's graded_pilot labels (the same pool answers, instruction rows regraded on the full
trace answers with RLVR-IFeval's ground truth on 2026-11-28; code keeps the public-test verdict) and the 8 pilot routes
from forced_pilot_answers.jsonl.gz (full answers, pilot grader, regraded 2026-11-28). Rebuilt by `unique_wins.py`; no
model calls, no GPU. The 2026-11-26 version had itself corrected the first one (commit 00e69f0), whose math checker
could not import sympy and math_verify.

Right of 153:
- pilot (same day): forced_code 142, deep 141, deep_tools 141, forced_rules 138, self_check 132, tools 131,
  forced_sympy 129, fast 124 (unchanged).
- run-04 base routes, pilot grader on full answers (the 2026-11-26 cut-answer numbers in brackets): vote 146 (142),
  deep 139 (133), deep_tools 136 (130), vote_tools 135 (129), fast 133 (130), tools 133 (126). The whole difference
  is in the 36 instruction questions; the numbers match grader_audit.md's full-answer regrade exactly.

Unique wins (right on this route only):
- among the 8 pilot routes: deep 2 (rlvrif-74, rlvrif-9966); every other route 0 (unchanged).
- among run-04's 6 base routes: fast 1 (mmlupro-11952), deep_tools 1 (rlvrif-14376); the others 0.
- among the 14 columns (8 pilot routes plus run-04's 6): every route 0 (unchanged).

Oracle (best of the routes) and what each forced route adds:

| Existing set | Oracle | + forced_code | + forced_sympy | + forced_rules | + self_check | + all four |
|---|---|---|---|---|---|---|
| pilot's 4 comparators (fast, tools, deep, deep_tools; same day) | 147 | +3 | +1 | +3 | +2 | +4 |
| run-04's 6 base routes | 148 (was 145) | +2 (was +5) | +1 (was +2) | +2 (was +3) | +2 (was +3) | +3 (was +6) |
| both (10 columns) | 148 | +2 | +1 | +2 | +2 | +3 |

Only the run-04 row changed. With full answers run-04's own oracle rises from 145 to 148, so the forced routes add less
on top of it: the same as on top of all 10 columns. The conclusions stand: no forced route has a unique win, and all
four together add 3 of 153 questions over the existing routes. The run-04 oracle under the old regex grader was 151.
