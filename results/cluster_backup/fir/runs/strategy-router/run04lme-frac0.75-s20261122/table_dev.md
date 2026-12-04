test-04 supervised routers on dev (293 questions), trained on train (1028), tuned on dev (flotilla/strategy_router.py, seed 20261120). Best fixed route (keep-rule reference): vote. GPU-seconds per question from the labels (route job GPU-s spread by wall time). Keep rule: within 1 point of the best fixed route at lower compute, or more than 1 point better. Labels /scratch/khaledmk/flotilla/test04-labels/run-04-lme (9920470343dce6ee).

| row | kind | split | questions | accuracy | gpu_seconds_per_question | output_tokens_per_question | points_vs_best_fixed | gpu_vs_best_fixed | picked | params | keep_rule |
|---|---|---|---|---|---|---|---|---|---|---|---|
| label | router | dev | 293 | 0.898 | 9.8 | 1634 | -6.8 | 0.286 | fast:178 tools:10 deep:105 |  | drop |
| success | router | dev | 293 | 0.963 | 26.11 | 5596 | -0.3 | 0.761 | fast:25 tools:16 deep:128 deep_tools:20 vote_tools:10 vote:94 | tau=0.94 | keep (within 1 point, less compute) |
| bge_lr | router | dev | 293 | 0.969 | 33.74 | 16166 | 0.3 | 0.984 | vote_tools:14 vote:279 | C=0.1 tau=0.95 | keep (within 1 point, less compute) |
| knn | router | dev | 293 | 0.939 | 16.73 | 6611 | -2.7 | 0.488 | fast:11 tools:39 deep:112 deep_tools:62 vote_tools:30 vote:39 | k=20 tau=0.96 | drop |
| fast | fixed route | dev | 293 | 0.894 | 9.63 | 1612 | -7.2 | 0.281 | fast:293 |  |  |
| tools | fixed route | dev | 293 | 0.911 | 11.56 | 1809 | -5.5 | 0.337 | tools:293 |  |  |
| deep | fixed route | dev | 293 | 0.945 | 15.24 | 3774 | -2 | 0.444 | deep:293 |  |  |
| deep_tools | fixed route | dev | 293 | 0.918 | 18.71 | 4334 | -4.8 | 0.545 | deep_tools:293 |  |  |
| vote_tools | fixed route | dev | 293 | 0.942 | 30.09 | 16668 | -2.4 | 0.878 | vote_tools:293 |  |  |
| vote (best fixed) | fixed route | dev | 293 | 0.966 | 34.29 | 16436 | 0 | 1 | vote:293 |  |  |
| oracle | cheapest correct route, known only after trying all | dev | 293 | 0.983 | 7.67 | 1685 | 1.7 | 0.224 | fast:111 tools:50 deep:121 deep_tools:7 vote_tools:3 vote:1 |  |  |
