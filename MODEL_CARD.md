# Flotilla: Qwen3.8-27B W4A16 (INT4) + learned router

## Model description

INT4 weight-only quantization of [Qwen/Qwen3.8-27B](https://huggingface.co/Qwen/Qwen3.8-27B) (GPTQ, group size 128), served
behind a small router trained with reinforcement learning. For each question, the router picks how the quantized model should
answer: directly, with full thinking, with tools or by voting. **Chaining:** it can even chain routes together, so one question can go through two of them. The language model's
linear layers are INT4; the vision tower and `lm_head` stay in BF16. Not a new model: Qwen's weights are only quantized,
never fine-tuned. **This release has both parts: the INT4 weights and the trained router.**

| | |
|---|---|
| **Size** | **19 GB**, including the vision tower (0.92 GB) and the multi-token prediction head (0.85 GB). BF16 is about 56 GB (−65%) |
| **Runs on** | One GPU: NVIDIA L40S (48 GB) or H100 (80 GB), with vLLM |
| **Context** | 131,072 tokens on both |
| **Quantization quality** | MATH-500 **0.984** · FP8 0.984 · BF16 0.978 |
| **System quality** | AIME 2026 **97.5%** (n=120) · GPQA-Diamond 77.8% (n=198) · HumanEval 98.2% · HumanEval+ 94.5% |
| **Same model without the router** | AIME 2026 79.2% · GPQA-Diamond **80.8%** · HumanEval 95.7% · HumanEval+ 93.3% |
| **Throughput** | L40S: **593 tok/s** aggregate at 32 users, through the full system |
| **Router** | A frozen 33M-parameter text encoder plus about 29,000 trained weights, in `router/` (under 1 MB). Non-commercial license |

## Uses & recommended recipes

### Quick start

The weights and the router are on Hugging Face: [mohamedkhaledmk7/Flotilla-Qwen3.8-27B-W4A16](https://huggingface.co/mohamedkhaledmk7/Flotilla-Qwen3.8-27B-W4A16).

```bash
# 1. Download the weights and the router
hf download mohamedkhaledmk7/Flotilla-Qwen3.8-27B-W4A16 --local-dir ./flotilla-w4a16

# 2. Serve the model on one H100 (for an L40S, use the command under Serving recipes)
vllm serve ./flotilla-w4a16 --served-model-name qwen_w4a16 --port 8001 \
  --max-model-len 131072 --max-num-seqs 256 --gpu-memory-utilization 0.92 \
  --reasoning-parser qwen3 --enable-auto-tool-choice --tool-call-parser qwen3_coder

# 3. Put the router in front of it (in a second terminal)
git clone https://github.com/MohamedKhalidmk/Flotilla && cd Flotilla
pip install -r service/requirements.txt -r service/requirements-router.txt
QWEN_URL=http://localhost:8001/v1 QWEN_MODEL=qwen_w4a16 ROUTER_DIR=$PWD \
  POLICY_PATH=../flotilla-w4a16/router MAX_TOKENS=32768 uvicorn service.app:app --port 8000

# 4. Ask a question
curl http://localhost:8000/answer -H 'Content-Type: application/json' \
  -d '{"question": "How many primes are there below 100?", "task_type": "math"}'
```

- **Port 8000 is Flotilla**, with the router. This is the system behind the 97.5% on AIME 2026.
- **Port 8001 is the INT4 model alone**, an OpenAI-compatible server. It scores 79.2% on the same test.
- **Some routes run code the model wrote.** Run step 3 in an isolated container with no secrets in it.

To rebuild the weights yourself (30 minutes and 57 GB of GPU memory on one H100):
`python -m flotilla.core.quantize --model Qwen/Qwen3.8-27B --scheme w4a16_gptq --out ./qwen3.8-27b-w4a16`. The API is described in
[`service/`](service/README.md).

### Serving recipes

Image: `vllm/vllm-openai:v0.32.0`. Speculative decoding was off in every run below.

**H100 80 GB**

```bash
vllm serve ./flotilla-w4a16 --served-model-name qwen_w4a16 --port 8001 \
  --max-model-len 131072 --max-num-seqs 256 --gpu-memory-utilization 0.92 \
  --reasoning-parser qwen3 --enable-auto-tool-choice --tool-call-parser qwen3_coder
```

**L40S 48 GB** (text only: image and video input are off to save memory)

```bash
vllm serve ./flotilla-w4a16 --served-model-name qwen_w4a16 --port 8001 \
  --max-model-len 131072 --max-num-seqs 256 --kv-cache-memory 24000000000 \
  --limit-mm-per-prompt.image 0 --limit-mm-per-prompt.video 0 \
  --reasoning-parser qwen3 --enable-auto-tool-choice --tool-call-parser qwen3_coder
```

## The router

<p align="center"><img src="docs/diagrams/pipeline.png" width="100%" alt="The router picks a first route, the verifier checks the answer, then the router keeps it or chains a second route"></p>

**Step 1** reads the question and picks one of seven routes. **Step 2** looks at how that run went (the verifier's verdict,
retries, tokens, whether it was cut off), then keeps the answer or chains a second route. At most two routes run per question.

| Route | What the model does |
|---|---|
| `fast` | Answers with thinking off |
| `deep` | Answers with full thinking |
| `tools` | Can call sympy, Python and constraint checks |
| `vote` | Answers five times and takes the majority |
| `forced_code` | Must solve the question by writing and running code |
| `forced_rules` | Must check its answer with the rule checker |
| `self_check` | Checks its own answer and can revise it |

### Router

| Field | Value |
|---|---|
| Text encoder | `BAAI/bge-small-en-v1.5`, frozen |
| Files | `router/router.npz` (weights, plain numbers) and `router/router.json` (settings). Loading them runs no code from the files |
| Training questions | 1,450 offline and 2,500 live |
| Live questions from | DeepScaleR (math), APPS (code), ARC-Challenge and SciQ (science), RLVR-IFeval (instructions) |
| Contamination control | Exact and near copies (MinHash) of benchmark questions were removed from the live questions. AIME 2026 was not in that check, but the math source (DeepScaleR) is from early 2025, before that contest |

## Quality

### Quantization: W4A16 against FP8 and BF16

MATH-500, n=500, greedy, 131,072-token budget, math-verify, one H100:

| Build | Accuracy | Correct | Hit the token cap |
|---|---|---|---|
| **W4A16 (this)** | **0.984** | 492/500 | 2 |
| FP8 (ours) | 0.984 | 492/500 | 0 |
| BF16 | 0.978 | 489/500 | 1 |
| INT4 (RedHatAI) | 0.988 | 494/500 | 1 |

All four builds are within 5 questions of each other, so this test shows no accuracy loss from INT4. It does not show that INT4 is
better than BF16. Raw table: [test 01](experiments/test-01-quantization/README.md).

### System: Flotilla against the same model without the router

"Plain Qwen" is the same W4A16 checkpoint, asked once with thinking on. One L40S, 32,768-token budget per model call,
exploration off, no invalid runs. Brackets are 95% confidence intervals. Tokens are output tokens plus 0.18 × input tokens, over
every call.

| Benchmark | Flotilla (this) | Plain Qwen | Difference | Tokens per answer |
|---|---|---|---|---|
| **AIME 2026**, n=120 (4×30) | **97.5%** (93.9 to 100) | 79.2% (66.3 to 92.1) | **+18.3** (+5.3 to +31.4) | 26,242 vs 16,085 (+63%) |
| **GPQA-Diamond**, n=198 | 77.8% (71.5 to 83.0) | **80.8%** (74.8 to 85.7) | −3.0 (−8.8 to +2.7), not significant | 5,378 vs 12,646 (−57%) |
| **HumanEval**, n=164 | **98.2%** (94.8 to 99.4) | 95.7% (91.5 to 97.9) | +2.4, not significant (p = 0.125) | 4,008 vs 3,532 (+13%) |
| **HumanEval+**, n=164 | **94.5%** (89.9 to 97.1) | 93.3% (88.4 to 96.2) | +1.2, not significant (p = 0.69) | Same runs as HumanEval |

- **The token budget matters.** Plain Qwen hit it on 24 of 120 AIME answers and 32 of 198 GPQA answers; Flotilla on 5 and 2.
  Cut-off answers count as wrong for plain Qwen, so it would probably score higher with a larger budget.
- **Against always using one route.** Sending every question to `deep` scores 90.8% on AIME 2026 (Flotilla +6.7, not
  significant) and 84.3% on GPQA-Diamond (Flotilla −6.6, significant).
- **HumanEval+ problem 32** has a broken published test, so 163 of 164 is the highest possible score.

## Benchmarks summary

Measured through the full system (router, API and model) on one L40S, at most 8,192 tokens per model call, 315 questions, 0 failed requests:

| Users at once | Output tok/s | Time per question, p50 | First token, p50 | US$ per 1,000 questions |
|---|---|---|---|---|
| 1 | 39 | 51 s | 0.20 s | 22.62 to 24.96 |
| 4 | 146 | 75 s | 0.25 s | 11.47 to 13.04 |
| 8 | 255 | 76 s | 0.23 s | 5.40 to 7.95 |
| 16 | 408 | 113 s | 0.29 s | 4.31 to 6.27 |
| 32 | **593** | 157 s | 0.33 s | 3.14 to 4.63 |

US$ is GPU time only. At 32 users, 63% of the questions took a second route, so these numbers describe the system, not the bare
model.

### Tokens per route

From 3,980 route runs during live training. The router chose which questions went where, so **this table does not rank the
routes**.

| Route | Runs | Output tokens, median | Output tokens, p90 |
|---|---|---|---|
| `deep` | 2,570 | 1,412 | 17,664 |
| `self_check` | 549 | 4,549 | 17,761 |
| `tools` | 272 | 1,496 | 11,158 |
| `forced_code` | 214 | 3,876 | 49,870 |
| `vote` | 200 | 56,080 | 196,608 |
| `forced_rules` | 131 | 2,328 | 15,376 |
| `fast` | 44 | 3,432 | 14,929 |

### Deployment

The full system ran across three clouds: the model on an AWS L40S, the API and router on Azure Kubernetes, and monitoring on
Google Cloud. A bad release rolled itself back in 57 s with 0 failed requests. An API copy killed without warning lost
2 of 27 questions. Code and demo video: [flotilla-deploy](https://github.com/MohamedKhalidmk/flotilla-deploy).

## Hardware & context limits

| Configuration | Context served | Notes |
|---|---|---|
| H100 80 GB | 131,072 | Used for the MATH-500 runs |
| L40S 48 GB | 131,072 | Used for live training, AIME 2026, GPQA-Diamond, HumanEval and the load test |
| L4 24 GB | 40,960 | Not recommended: a 30,000-token answer fills the KV cache |

These are the configured limits. Prompts close to 131K tokens were not tested.

### Known issues

- **Images.** Calibration was text only, and all the results above are text.
- **Generated code.** Some routes run code the model wrote. Run the API in an isolated container with no secrets in it.

### Quantization details

| Field | Value |
|---|---|
| Architecture | `Qwen3_5ForConditionalGeneration`, 27B dense, text and vision |
| Quantized | The language model's linear layers: W4A16, INT4, group size 128, GPTQ, compressed-tensors format |
| Kept in BF16 | Vision tower, multi-token prediction head and `lm_head` |
| GPTQ settings | Static activation ordering, dampening 0.01 |
| Calibration | 512 samples × 2,048 tokens from `ultrachat_200k`, text only |
| Tools | llm-compressor 0.15.0, compressed-tensors 0.20.1 |
| Built on | 1× NVIDIA H100, 2026-11-19 |
| Code | [`flotilla/core/quantize.py`](flotilla/core/quantize.py) |

## Limitations & future work

Flotilla is an open project, and the router is its youngest part. It clearly helps on hard math, and it still makes poor choices on
hard science.

### What does not work yet: GPQA-Diamond

The router sent **197 of 198** GPQA-Diamond questions to `tools`, and gave only 2 of them a second route. Tools suit questions that can be
computed or checked with code, and many GPQA questions need long scientific reasoning instead. Sending every question to `deep`
scores 84.3%, against 77.8% for the router, so the model can do better than the router lets it. We think there are two causes, not
tested yet:

- **Not enough hard science in training.** The live science questions came from ARC-Challenge and SciQ, which are easy for Qwen: in the final
  live test, every version of the router got all 25 of them right. It had little chance to learn when science gets hard.
- **Too much trust in the first answer.** The router kept its first answer on 196 of 198 questions. In the offline runs too, most of the
  wrong answers from `deep` looked confident (72 of 94).

### Other limitations

- **Small tests.** AIME 2026 has 30 questions. GPQA-Diamond, HumanEval and HumanEval+ were run once.
- **Public questions.** The base model came out in August 2026, after AIME 2026, and HumanEval is years old, so it may have seen
  both in training. Plain Qwen has the same advantage, so the comparison is fair, but the scores may be high.
- **One model only.** The router was trained and tested only with Qwen3.8-27B.
- **Cost of the gain.** On AIME 2026, the higher score takes 63% more tokens.

### Where research could improve the router

These are ideas, not results. The first two come first.

1. **More data, and harder data.** Train on harder science questions, never from GPQA itself. More questions of the same kind are not
   enough: in the offline tests, accuracy stayed at 93.5% whether the router saw 25% or 100% of them.
2. **A second opinion.** Run a cheap second route and escalate when the two answers disagree. This can catch a confident mistake in any
   subject. An early version did not help, but it compared answers as raw text, so the same answer written in two ways counted as a
   disagreement. It has to compare meaning before it is tested again.
3. **Going back.** After a second route, let the router keep the first answer when that one looks better.
4. **Longer chains.** Let the router chain a third route when it is still not sure. An early version scored 78%, against 81% for this
   router, in the 100-question final test. That gap is too small to call, so it is worth another try with a better escalation step.
5. **A richer view of the question.** The text encoder is small and frozen. Training it, or adding signals from Qwen itself, may help tell a
   calculation from a reasoning question.
6. **Other models.** Test whether a router trained on one model still helps another.

A simpler patch would be to escalate more often on science only. We do not plan to do that, because it would tune the router to the
benchmark it failed instead of teaching it when it is unsure.

## Citation & license

```bibtex
@misc{khaled2026flotilla,
  title  = {Flotilla: Qwen3.8-27B W4A16 (INT4) with a learned router},
  author = {Mohamed Khaled},
  year   = {2026},
  url    = {https://github.com/MohamedKhalidmk/Flotilla}
}
```

- **INT4 weights and code:** Apache-2.0, the same as the base model, Qwen3.8-27B.
- **Trained router (`router/`):** [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), non-commercial use only. 586 of its 2,500 live
  training questions came from SciQ, which is CC BY-NC 3.0. The weights work without the router.
