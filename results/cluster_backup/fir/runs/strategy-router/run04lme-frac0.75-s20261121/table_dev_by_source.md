Picks and accuracy per benchmark source (dev).

| row | source | questions | accuracy | picked |
|---|---|---|---|---|
| label | aime | 41 | 0.878 | fast:13 tools:13 deep:15 |
| label | gsm8k | 41 | 0.976 | fast:3 deep:38 |
| label | ifeval_like | 36 | 0.889 | fast:31 tools:3 deep:2 |
| label | lcb | 12 | 1 | fast:9 tools:3 |
| label | longmemeval_s | 76 | 0.829 | fast:76 |
| label | math | 52 | 0.981 | fast:10 tools:1 deep:41 |
| label | mmlu_pro | 35 | 0.914 | fast:9 tools:2 deep:24 |
| success | aime | 41 | 1 | fast:5 tools:5 deep:20 vote_tools:2 vote:9 |
| success | gsm8k | 41 | 0.976 | fast:9 deep:8 deep_tools:2 vote_tools:3 vote:19 |
| success | ifeval_like | 36 | 0.944 | tools:1 vote_tools:12 vote:23 |
| success | lcb | 12 | 1 | vote_tools:12 |
| success | longmemeval_s | 76 | 0.882 | deep_tools:22 vote:54 |
| success | math | 52 | 1 | fast:7 tools:3 deep:25 deep_tools:1 vote_tools:5 vote:11 |
| success | mmlu_pro | 35 | 0.886 | deep:1 deep_tools:1 vote_tools:16 vote:17 |
| bge_lr | aime | 41 | 1 | deep:10 deep_tools:8 vote_tools:5 vote:18 |
| bge_lr | gsm8k | 41 | 0.976 | vote_tools:20 vote:21 |
| bge_lr | ifeval_like | 36 | 1 | vote_tools:5 vote:31 |
| bge_lr | lcb | 12 | 1 | vote_tools:5 vote:7 |
| bge_lr | longmemeval_s | 76 | 0.921 | vote:76 |
| bge_lr | math | 52 | 1 | deep:9 deep_tools:3 vote_tools:10 vote:30 |
| bge_lr | mmlu_pro | 35 | 0.886 | deep:1 vote_tools:4 vote:30 |
| knn | aime | 41 | 0.951 | fast:2 tools:2 deep:15 deep_tools:10 vote_tools:1 vote:11 |
| knn | gsm8k | 41 | 0.976 | fast:4 tools:8 deep:16 deep_tools:12 vote:1 |
| knn | ifeval_like | 36 | 0.944 | fast:1 tools:14 deep:6 deep_tools:3 vote_tools:2 vote:10 |
| knn | lcb | 12 | 1 | deep:1 deep_tools:2 vote_tools:6 vote:3 |
| knn | longmemeval_s | 76 | 0.882 | fast:2 tools:2 deep:8 deep_tools:40 vote_tools:11 vote:13 |
| knn | math | 52 | 1 | fast:5 tools:3 deep:36 deep_tools:3 vote_tools:2 vote:3 |
| knn | mmlu_pro | 35 | 0.914 | deep:8 deep_tools:6 vote_tools:7 vote:14 |
| fixed:fast | aime | 41 | 0.878 | fast:41 |
| fixed:fast | gsm8k | 41 | 0.976 | fast:41 |
| fixed:fast | ifeval_like | 36 | 0.833 | fast:36 |
| fixed:fast | lcb | 12 | 0.917 | fast:12 |
| fixed:fast | longmemeval_s | 76 | 0.829 | fast:76 |
| fixed:fast | math | 52 | 0.942 | fast:52 |
| fixed:fast | mmlu_pro | 35 | 0.943 | fast:35 |
| fixed:tools | aime | 41 | 0.976 | tools:41 |
| fixed:tools | gsm8k | 41 | 0.976 | tools:41 |
| fixed:tools | ifeval_like | 36 | 0.917 | tools:36 |
| fixed:tools | lcb | 12 | 1 | tools:12 |
| fixed:tools | longmemeval_s | 76 | 0.829 | tools:76 |
| fixed:tools | math | 52 | 0.942 | tools:52 |
| fixed:tools | mmlu_pro | 35 | 0.857 | tools:35 |
| fixed:deep | aime | 41 | 0.927 | deep:41 |
| fixed:deep | gsm8k | 41 | 0.976 | deep:41 |
| fixed:deep | ifeval_like | 36 | 0.972 | deep:36 |
| fixed:deep | lcb | 12 | 0.917 | deep:12 |
| fixed:deep | longmemeval_s | 76 | 0.921 | deep:76 |
| fixed:deep | math | 52 | 1 | deep:52 |
| fixed:deep | mmlu_pro | 35 | 0.886 | deep:35 |
| fixed:deep_tools | aime | 41 | 0.951 | deep_tools:41 |
| fixed:deep_tools | gsm8k | 41 | 0.976 | deep_tools:41 |
| fixed:deep_tools | ifeval_like | 36 | 0.889 | deep_tools:36 |
| fixed:deep_tools | lcb | 12 | 1 | deep_tools:12 |
| fixed:deep_tools | longmemeval_s | 76 | 0.842 | deep_tools:76 |
| fixed:deep_tools | math | 52 | 1 | deep_tools:52 |
| fixed:deep_tools | mmlu_pro | 35 | 0.857 | deep_tools:35 |
| fixed:vote_tools | aime | 41 | 1 | vote_tools:41 |
| fixed:vote_tools | gsm8k | 41 | 0.976 | vote_tools:41 |
| fixed:vote_tools | ifeval_like | 36 | 0.917 | vote_tools:36 |
| fixed:vote_tools | lcb | 12 | 1 | vote_tools:12 |
| fixed:vote_tools | longmemeval_s | 76 | 0.882 | vote_tools:76 |
| fixed:vote_tools | math | 52 | 1 | vote_tools:52 |
| fixed:vote_tools | mmlu_pro | 35 | 0.886 | vote_tools:35 |
| fixed:vote | aime | 41 | 0.976 | vote:41 |
| fixed:vote | gsm8k | 41 | 0.976 | vote:41 |
| fixed:vote | ifeval_like | 36 | 1 | vote:36 |
| fixed:vote | lcb | 12 | 1 | vote:12 |
| fixed:vote | longmemeval_s | 76 | 0.921 | vote:76 |
| fixed:vote | math | 52 | 1 | vote:52 |
| fixed:vote | mmlu_pro | 35 | 0.943 | vote:35 |
| oracle | aime | 41 | 1 | fast:22 tools:8 deep:9 vote_tools:1 vote:1 |
| oracle | gsm8k | 41 | 0.976 | fast:5 tools:2 deep:34 |
| oracle | ifeval_like | 36 | 1 | fast:24 tools:8 deep:3 deep_tools:1 |
| oracle | lcb | 12 | 1 | fast:8 tools:4 |
| oracle | longmemeval_s | 76 | 0.961 | fast:40 tools:21 deep:8 deep_tools:5 vote_tools:2 |
| oracle | math | 52 | 1 | fast:7 tools:3 deep:41 deep_tools:1 |
| oracle | mmlu_pro | 35 | 0.971 | fast:5 tools:4 deep:26 |
