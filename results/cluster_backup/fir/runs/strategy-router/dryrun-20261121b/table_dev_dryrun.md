DRY RUN, NOT A RESULT: ModernBERT trained a few steps on a few dozen questions; only shows the code path. test-04 supervised routers on dev (217 questions), trained on train (1015), tuned on dev (flotilla/strategy_router.py, seed 20261120). Best fixed route (keep-rule reference): vote. GPU-seconds per question from the labels (route job GPU-s spread by wall time). Keep rule: within 1 point of the best fixed route at lower compute, or more than 1 point better. Labels /scratch/khaledmk/flotilla/test04-labels/run-03 (9f6c5dd60b1a5f38).

| row | kind | split | questions | accuracy | gpu_seconds_per_question | output_tokens_per_question | points_vs_best_fixed | gpu_vs_best_fixed | picked | params | keep_rule |
|---|---|---|---|---|---|---|---|---|---|---|---|
| label | router | dev | 217 | 0.917 | 2.62 | 2030 | -6.5 | 0.168 | fast:217 |  | drop |
| success | router | dev | 217 | 0.959 | 9.16 | 4769 | -2.3 | 0.589 | fast:38 tools:47 deep:12 deep_tools:110 vote:9 vote_tools:1 | tau=0.82 | drop |
| bge_lr | router | dev | 217 | 0.977 | 10.91 | 12087 | -0.5 | 0.702 | fast:5 tools:19 deep:104 deep_tools:3 vote:54 vote_tools:32 | C=1.0 tau=0.95 | keep (within 1 point, less compute) |
| knn | router | dev | 217 | 0.963 | 11.57 | 14220 | -1.8 | 0.744 | fast:10 tools:34 deep:42 deep_tools:24 vote:72 vote_tools:35 | k=50 tau=0.99 | drop |
| fast | fixed route | dev | 217 | 0.917 | 2.62 | 2030 | -6.5 | 0.168 | fast:217 |  |  |
| tools | fixed route | dev | 217 | 0.94 | 4.29 | 2239 | -4.1 | 0.276 | tools:217 |  |  |
| deep | fixed route | dev | 217 | 0.954 | 7.23 | 4657 | -2.8 | 0.465 | deep:217 |  |  |
| deep_tools | fixed route | dev | 217 | 0.945 | 12.32 | 5577 | -3.7 | 0.793 | deep_tools:217 |  |  |
| vote (best fixed) | fixed route | dev | 217 | 0.982 | 15.54 | 19757 | 0 | 1 | vote:217 |  |  |
| vote_tools | fixed route | dev | 217 | 0.963 | 18.79 | 21010 | -1.8 | 1.209 | vote_tools:217 |  |  |
| oracle | cheapest correct route, known only after trying all | dev | 217 | 0.991 | 3.19 | 2880 | 0.9 | 0.205 | fast:201 tools:11 deep:4 vote_tools:1 |  |  |
