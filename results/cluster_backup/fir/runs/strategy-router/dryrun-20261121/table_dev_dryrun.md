DRY RUN, NOT A RESULT: ModernBERT trained a few steps on a few dozen questions; only shows the code path. test-04 supervised routers on dev (217 questions), trained on train (1015), tuned on dev (flotilla/strategy_router.py, seed 20261120). Best fixed route = highest train accuracy: vote_tools. GPU-seconds per question from the labels (route job GPU-s spread by wall time). Keep rule: within 1 point of the best fixed route at lower compute, or more than 1 point better. Labels /scratch/khaledmk/flotilla/test04-labels/run-03 (9f6c5dd60b1a5f38).

| row | kind | split | questions | accuracy | gpu_seconds_per_question | output_tokens_per_question | points_vs_best_fixed | gpu_vs_best_fixed | picked | params | keep_rule |
|---|---|---|---|---|---|---|---|---|---|---|---|
| bge_lr | router | dev | 217 | 0.982 | 17.4 | 20520 | 1.8 | 0.926 | deep:8 deep_tools:1 vote:87 vote_tools:121 | C=1.0 tau=0.98 | keep (more than 1 point better) |
| knn | router | dev | 217 | 0.959 | 8.54 | 9236 | -0.5 | 0.455 | fast:47 tools:44 deep:58 deep_tools:22 vote:30 vote_tools:16 | k=20 tau=0.96 | keep (within 1 point, less compute) |
| fast | fixed route | dev | 217 | 0.917 | 2.62 | 2030 | -4.6 | 0.139 | fast:217 |  |  |
| tools | fixed route | dev | 217 | 0.94 | 4.29 | 2239 | -2.3 | 0.228 | tools:217 |  |  |
| deep | fixed route | dev | 217 | 0.954 | 7.23 | 4657 | -0.9 | 0.385 | deep:217 |  |  |
| deep_tools | fixed route | dev | 217 | 0.945 | 12.32 | 5577 | -1.8 | 0.656 | deep_tools:217 |  |  |
| vote | fixed route | dev | 217 | 0.982 | 15.54 | 19757 | 1.8 | 0.827 | vote:217 |  |  |
| vote_tools (best fixed) | fixed route | dev | 217 | 0.963 | 18.79 | 21010 | 0 | 1 | vote_tools:217 |  |  |
| oracle | cheapest correct route, known only after trying all | dev | 217 | 0.991 | 3.19 | 2880 | 2.8 | 0.17 | fast:201 tools:11 deep:4 vote_tools:1 |  |  |
