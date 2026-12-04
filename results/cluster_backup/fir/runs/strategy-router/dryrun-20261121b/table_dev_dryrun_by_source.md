DRY RUN, NOT A RESULT: ModernBERT trained a few steps on a few dozen questions; only shows the code path. Picks and accuracy per benchmark source (dev).

| row | source | questions | accuracy | picked |
|---|---|---|---|---|
| label | aime | 41 | 0.878 | fast:41 |
| label | gsm8k | 41 | 0.976 | fast:41 |
| label | ifeval_like | 36 | 0.833 | fast:36 |
| label | lcb | 12 | 0.917 | fast:12 |
| label | math | 52 | 0.942 | fast:52 |
| label | mmlu_pro | 35 | 0.943 | fast:35 |
| success | aime | 41 | 0.951 | fast:2 tools:14 deep:2 deep_tools:21 vote:2 |
| success | gsm8k | 41 | 0.976 | fast:19 tools:3 deep:1 deep_tools:18 |
| success | ifeval_like | 36 | 0.889 | fast:3 tools:7 deep:2 deep_tools:20 vote:4 |
| success | lcb | 12 | 1 | fast:1 tools:4 deep:3 deep_tools:4 |
| success | math | 52 | 1 | fast:7 tools:16 deep:1 deep_tools:25 vote:3 |
| success | mmlu_pro | 35 | 0.943 | fast:6 tools:3 deep:3 deep_tools:22 vote_tools:1 |
| bge_lr | aime | 41 | 0.951 | tools:3 deep:37 vote:1 |
| bge_lr | gsm8k | 41 | 0.976 | fast:3 tools:6 deep:14 deep_tools:1 vote:12 vote_tools:5 |
| bge_lr | ifeval_like | 36 | 1 | tools:3 deep:7 vote:21 vote_tools:5 |
| bge_lr | lcb | 12 | 1 | tools:1 deep:1 deep_tools:2 vote:5 vote_tools:3 |
| bge_lr | math | 52 | 1 | fast:2 tools:4 deep:39 vote:6 vote_tools:1 |
| bge_lr | mmlu_pro | 35 | 0.943 | tools:2 deep:6 vote:9 vote_tools:18 |
| knn | aime | 41 | 0.951 | deep:15 deep_tools:4 vote:21 vote_tools:1 |
| knn | gsm8k | 41 | 0.976 | fast:8 tools:16 deep:4 deep_tools:7 vote:4 vote_tools:2 |
| knn | ifeval_like | 36 | 0.944 | fast:1 tools:11 deep:2 vote:15 vote_tools:7 |
| knn | lcb | 12 | 1 | deep_tools:1 vote:1 vote_tools:10 |
| knn | math | 52 | 1 | fast:1 tools:6 deep:18 deep_tools:8 vote:15 vote_tools:4 |
| knn | mmlu_pro | 35 | 0.914 | tools:1 deep:3 deep_tools:4 vote:16 vote_tools:11 |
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
