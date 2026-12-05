# Grader 2 labels: run-03 and the forced-route pilot (2026-12-05)

Made by `flotilla.routers.label_loop.grade` at Flotilla 5446685 (grader 2: the pilot grader of 2026-11-28 plus the
2026-12-05 math format fixes, 27 sanity cases), by `../../regrade_grader2.py` from the full stored answers. Code
verdicts are carried over from grader 1 (the code grader did not change; the Colab gate reproduced run-03's code
verdicts with the LiveCodeBench tests). Sweep and flip table: `../../grader_sweep_2026-12-05.md`.

Matches Hugging Face `mohamedkhaledmk7/flotilla-router-data` commit 23d5d98 (folder `grader2/`; the grader 1 state is
tagged `grader1-2026-11-28`, the commit before is ab4d911) and `flotilla-pool` 96645b8 (`forced_pilot153.parquet`).

| File | Rows | What |
|---|---|---|
| `run03_verdicts.jsonl` | 8,700 | one per question and route (6 routes x 1,450): correct (grader 2), correct_grader1, verifier verdict, cut at cap, tokens, calls, tool calls, seconds |
| `forced_pilot_verdicts.jsonl` | 1,224 | the same for the forced-route pilot (8 routes x 153) |
| `per_question.jsonl` | 1,450 | run-03 per question: every route's verdict (both graders), answer (first 500 characters), label and label_grader1 |
| `flips.jsonl` | 21 | verdicts that changed (all math, all wrong to right) |
| `summary.json`, `split.json` | | accuracies and labels under both graders; the train/dev/held-out split (unchanged) |

Right answers, grader 2: run-03 Fast 1,241, Tools 1,283, Deep 1,356, Deep+Tools 1,327, Vote 1,382, Vote+Tools 1,347 of
1,450; pilot unchanged (Fast 124, Tools 131, Deep 141, Deep+Tools 141, forced_code 142, forced_sympy 129,
forced_rules 138, self_check 132 of 153). No label changes. Wrong-gold calls are not applied
(`reports/gold_review/to_check_2026-12-05.md`). No GPQA text: the pool holds AIME, GSM8K, MATH, MMLU-Pro, RLVR-IFeval
and LiveCodeBench only.
