DRY RUN, NOT A RESULT: ModernBERT trained a few steps on a few dozen questions; only shows the code path. Picks and accuracy per benchmark source (dev).

| row | source | questions | accuracy | picked |
|---|---|---|---|---|
| bge_lr | aime | 41 | 1 | deep:1 vote:23 vote_tools:17 |
| bge_lr | gsm8k | 41 | 0.976 | deep:4 deep_tools:1 vote:22 vote_tools:14 |
| bge_lr | ifeval_like | 36 | 1 | vote:17 vote_tools:19 |
| bge_lr | lcb | 12 | 1 | vote_tools:12 |
| bge_lr | math | 52 | 1 | deep:1 vote:17 vote_tools:34 |
| bge_lr | mmlu_pro | 35 | 0.914 | deep:2 vote:8 vote_tools:25 |
| knn | aime | 41 | 0.927 | fast:5 tools:3 deep:20 deep_tools:4 vote:9 |
| knn | gsm8k | 41 | 0.976 | fast:20 tools:13 deep:3 deep_tools:4 vote_tools:1 |
| knn | ifeval_like | 36 | 0.917 | fast:3 tools:14 deep:5 deep_tools:2 vote:7 vote_tools:5 |
| knn | lcb | 12 | 1 | fast:2 tools:1 deep:2 deep_tools:1 vote:3 vote_tools:3 |
| knn | math | 52 | 1 | fast:12 tools:10 deep:20 deep_tools:5 vote:3 vote_tools:2 |
| knn | mmlu_pro | 35 | 0.943 | fast:5 tools:3 deep:8 deep_tools:6 vote:8 vote_tools:5 |
| fixed:fast | aime | 41 | 0.878 | fast:41 |
| fixed:fast | gsm8k | 41 | 0.976 | fast:41 |
| fixed:fast | ifeval_like | 36 | 0.833 | fast:36 |
| fixed:fast | lcb | 12 | 0.917 | fast:12 |
| fixed:fast | math | 52 | 0.942 | fast:52 |
| fixed:fast | mmlu_pro | 35 | 0.943 | fast:35 |
| fixed:tools | aime | 41 | 0.976 | tools:41 |
| fixed:tools | gsm8k | 41 | 0.976 | tools:41 |
| fixed:tools | ifeval_like | 36 | 0.917 | tools:36 |
| fixed:tools | lcb | 12 | 1 | tools:12 |
| fixed:tools | math | 52 | 0.942 | tools:52 |
| fixed:tools | mmlu_pro | 35 | 0.857 | tools:35 |
| fixed:deep | aime | 41 | 0.927 | deep:41 |
| fixed:deep | gsm8k | 41 | 0.976 | deep:41 |
| fixed:deep | ifeval_like | 36 | 0.972 | deep:36 |
| fixed:deep | lcb | 12 | 0.917 | deep:12 |
| fixed:deep | math | 52 | 1 | deep:52 |
| fixed:deep | mmlu_pro | 35 | 0.886 | deep:35 |
| fixed:deep_tools | aime | 41 | 0.951 | deep_tools:41 |
| fixed:deep_tools | gsm8k | 41 | 0.976 | deep_tools:41 |
| fixed:deep_tools | ifeval_like | 36 | 0.889 | deep_tools:36 |
| fixed:deep_tools | lcb | 12 | 1 | deep_tools:12 |
| fixed:deep_tools | math | 52 | 1 | deep_tools:52 |
| fixed:deep_tools | mmlu_pro | 35 | 0.857 | deep_tools:35 |
| fixed:vote | aime | 41 | 0.976 | vote:41 |
| fixed:vote | gsm8k | 41 | 0.976 | vote:41 |
| fixed:vote | ifeval_like | 36 | 1 | vote:36 |
| fixed:vote | lcb | 12 | 1 | vote:12 |
| fixed:vote | math | 52 | 1 | vote:52 |
| fixed:vote | mmlu_pro | 35 | 0.943 | vote:35 |
| fixed:vote_tools | aime | 41 | 1 | vote_tools:41 |
| fixed:vote_tools | gsm8k | 41 | 0.976 | vote_tools:41 |
| fixed:vote_tools | ifeval_like | 36 | 0.917 | vote_tools:36 |
| fixed:vote_tools | lcb | 12 | 1 | vote_tools:12 |
| fixed:vote_tools | math | 52 | 1 | vote_tools:52 |
| fixed:vote_tools | mmlu_pro | 35 | 0.886 | vote_tools:35 |
| oracle | aime | 41 | 1 | fast:36 tools:4 vote_tools:1 |
| oracle | gsm8k | 41 | 0.976 | fast:41 |
| oracle | ifeval_like | 36 | 1 | fast:30 tools:4 deep:2 |
| oracle | lcb | 12 | 1 | fast:11 tools:1 |
| oracle | math | 52 | 1 | fast:49 tools:1 deep:2 |
| oracle | mmlu_pro | 35 | 0.971 | fast:34 tools:1 |
