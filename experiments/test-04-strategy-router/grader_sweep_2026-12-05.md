# Grader sweep, 2026-12-05: run-03 (6 routes x 1,450) and the forced-route pilot (8 routes x 153)

Every stored answer was regraded from the full text with `label_loop.grade` after the math fixes below
(`regrade_grader2.py`, output in `runs/run-03/graded_v2/`). Grader 1 is the pilot grader of 2026-11-28; grader 2 adds
the fixes. The fixes only add ways for a math answer to match its gold, so a verdict can only go from wrong to right.

## Math: fixes (each is a sanity case in `label_loop.SANITY_CASES`, 27 cases in all)

| Form | Example (answer against gold) | Rows flipped |
|---|---|---|
| Mixed number | `129 1/3` against `129\frac{1}{3}` | 4 |
| Degrees | `(6, 235°)` against `(6,235^\circ)` | 4 |
| Interval after words | `All real numbers except ...: (-∞, -2) ∪ (-2, 2) ∪ (2, ∞)` | 1 |
| pmatrix against a list or tuple | `(4, 0)`, `[4, 0]`, `[[2, 1], [7, -2]]` | 6 |
| Bare pi | `pi/16` against `\frac{\pi}{16}` | 1 |
| Option letter, `\textbf{(A) } x` and `\mathrm{(A) \ x }` | `D` against `557` | 5 |

Every math answer graded wrong (138 distinct answer and gold pairs) was read; the rest are real misses or the
judgment calls listed in `reports/gold_review/recommendations_2026-12-05.md` (no change without your call). The math
answers graded right that differ from the gold text (118 pairs) were also read: no false accept found.

## Per route, right of 1,450 (run-03) and of 153 (pilot)

| Route | Grader 1 | Grader 2 |
|---|---|---|
| fast | 1,241 | 1,241 |
| tools | 1,282 | 1,283 |
| deep | 1,352 | 1,356 |
| deep_tools | 1,320 | 1,327 |
| vote | 1,378 | 1,382 |
| vote_tools | 1,342 | 1,347 |
| pilot, all 8 routes | unchanged | unchanged (0 flips) |

Labels (cheapest right route): none change; `none` stays 34, oracle 0.977. All 21 flips are in `graded_v2/flips.jsonl`.

## Instructions

All 2,208 instruction verdicts (run-03 and pilot) reproduce with grader 2. Of 500 wrong ones, 43 have an empty final
answer and none comes from a checker error (no checker raised on any answer). Samples of the checkers with the most
fails (repeat_prompt 59 of 62, letter_frequency 74 of 110, choice 47 of 128) are real misses under RLVR-IFeval's own
rule: the answer did not start with the prompt, the letter count was off, or the answer used a letter or a word not
in the listed choices. No change made.

## Code

Not rerun: the LiveCodeBench tests are only on the private HF repo (`lcb_tests.jsonl.gz`), and grading runs model
code. Static look: 50 of 570 code verdicts are wrong, 15 of them with an empty answer, 1 that never reads stdin; the
other 34 read stdin and need the tests to judge.
