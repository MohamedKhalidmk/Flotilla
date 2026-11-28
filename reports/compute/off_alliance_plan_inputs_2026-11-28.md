# Flotilla off Alliance: measured inputs for the Colab and Modal plan (2026-11-28)

Read-only. Every number below was read from stored files: no job was started, changed or released. Model: our Qwen3.8-27B W4A16
build served by vLLM 0.32.0. "Full" means a full H100 80 GB and "slice" a 3g.40gb MIG slice.

## 1. The quantized model

| Item | Value |
|---|---|
| Where | Fir, Nibi and Trillium: `/scratch/khaledmk/flotilla/quant/qwen3.8-27b-w4a16` (same build on all three) |
| Size | 19 GB: `model_backbone.safetensors` 17.6 GB, `model_mtp.safetensors` 1.8 GB (multi-token prediction head), plus tokenizer, chat template, vision preprocessor configs, `recipe.yaml`, `flotilla_quant.json`, `crc32.txt` |
| Base | `Qwen/Qwen3.8-27B`, Apache-2.0, architecture Qwen3_5ForConditionalGeneration |
| How it was made | `flotilla/core/quantize.py --scheme w4a16_gptq`: llm-compressor 0.15.0 `oneshot` with GPTQModifier W4A16, all Linear layers, group size 128, static act-order, dampening 0.01; lm_head and the vision tower kept BF16 (the CQL ignore list); calibration 512 ultrachat_200k train_sft samples of 2,048 tokens; 1,777 s, peak 56.8 GB GPU, on 19 Nov; separate env (`scripts/trillium/setup_quant_env.sh`: torch 2.14.1, transformers 5.20.1, compressed-tensors 0.20.1) |
| Format | compressed-tensors, which vLLM loads directly (17.6 GiB on the GPU) |
| Checked | MATH-500 0.984 (492 of 500) vs BF16 in test 01 |

Upload to a private Hugging Face repo (steps only, not done):

1. On a login node (compute nodes have no internet), confirm the files against `crc32.txt`. Scratch is purged after 60 days
   untouched, so copy the folder to project space first if it must outlive January.
2. Load the hub client: `pip install -U huggingface_hub` in a small venv.
3. Log in with `hf auth login` and paste a write token at its hidden prompt. Never pass the token on the command line or put it in a file in the repo.
4. Create the repo: `hf repo create <user>/qwen3.8-27b-w4a16-flotilla --repo-type model --private`.
5. Upload: `hf upload-large-folder <user>/qwen3.8-27b-w4a16-flotilla --repo-type model /scratch/khaledmk/flotilla/quant/qwen3.8-27b-w4a16`
   (resumable, chunked; 19 GB). Add a README naming the base model, licence (Apache-2.0, keep its NOTICE) and the recipe above.
6. Alternative for Modal only: `modal volume put <volume> <folder> /qwen-w4a16` skips Hugging Face and the 19 GB download per cold start.

## 2. Stored route answers (training data)

| Set | Questions | Routes | Grader | Needs regrading? | Size |
|---|---|---|---|---|---|
| Pool labels, test 04 run-03 (`test04-labels/run-03/per_question.jsonl`) | 1,450 pool: 278 AIME (1983-2024), 347 MATH, 273 GSM8K, 237 MMLU-Pro, 236 RLVR-IFeval, 79 LiveCodeBench | Fast, Tools, Deep, Deep+Tools, Vote, Vote+Tools | fixed verifier (MMLU-Pro E-J, code fences) but old regex instruction grader | yes, the 236 instruction questions only (audit: math, MC and code verdicts do not change) | 1.5 MB |
| Labels incl. LongMemEval, run-04-lme-maj3 | 1,450 pool + 500 LongMemEval | the 6 above + Memory, Memory+Deep, Deep+Tools+Memory, Vote+Memory | as above; LongMemEval by Haiku majority of 3 | pool instruction rows as above; LongMemEval no | 4.6 MB |
| Full traces per route (`pool_traces/<route>/*/trace.jsonl`) | 1,450 x 6 | as above | stored answers, verifier verdicts, per-call tokens | source for the regrade | 94 MB |
| Forced-route pilot (`forced_tools/pilot`) | 153 pool + 40 LongMemEval | Fast, Tools, Deep, Deep+Tools, Forced Code, Forced Rules, Forced SymPy, Self-Check | pilot grader (fixed) | no | 12 MB |
| Question text (`labelitems_strategy`) and split (`split.json`, 70/15/15) | 3,213 rows incl. fix shards | | | | 2.4 MB |

Regrading runs on CPU from the stored answers: `label_loop.grade` uses math_verify, sympy, langdetect and IFEval's rule functions,
and code tests run as Python subprocesses. No GPU and no model calls. The one blocker is RLVR-IFeval's ground-truth column for
the 200 instruction questions outside the pilot: it is not on Fir or Nibi, so it needs your yes to download from Hugging Face
(`allenai/RLVR-IFeval`). After the regrade, routers F30 and F31 need retraining on the new labels.

Not in the pool, by design: GPQA-Diamond and AIME 2025/2026 (held for the final evaluation). MMLU-Pro is the science stand-in
and older AIME the AIME stand-in.

## 3. Throughput and load time (measured from vLLM server logs)

| | Full H100 | 3g.40gb slice |
|---|---|---|
| Output tok/s, 1 request | 79-90 | 44-56 |
| Output tok/s, 4+ requests (median of 10 s windows) | 330-680 | 500-1,020 |
| Output tok/s, peak (64 running on full, 32 on slice) | 2,100-2,800 | 710-1,230 |
| Whole-run average, offline batch (MATH-500, 500 questions, 2,136 s) | 571 | |
| KV cache | 813,550 tokens at 131,072 max length | 239,545-262,906 tokens |
| Weight read | 12 s node-local, 34-39 s from shared scratch | 12-15 s |
| Model load (17.6 GiB) | 21-60 s | 21-24 s |
| Engine init (profile, KV, torch.compile about 47 s, CUDA graphs) | 105-123 s | 176-190 s |
| Server ready from launch | about 2.5-4 min | about 3.5-4.5 min |

## 4. Tokens, time and GPU-minutes per route

Pool: 1,450 questions on full H100s, answer cap 32,768 per call. Prompt tokens are summed over every call, so multi-round routes
count the resent context. GPU-min per 100 equals wall-clock minutes per 100 on one GPU (one GPU per job, questions run concurrently),
server start excluded.

| Route | Thinking | GSM8K in / out | MATH in / out | AIME in / out | MMLU-Pro in / out | All 1,450 in / out | Accuracy (old instr. grader) | GPU-min per 100 |
|---|---|---|---|---|---|---|---|---|
| Fast | off | 244 / 453 | 280 / 1,684 | 385 / 4,685 | 407 / 1,917 | 506 / 2,047 | 0.903 | 4.3 |
| Tools | off | 2,171 / 313 | 4,660 / 1,510 | 7,524 / 3,841 | 4,120 / 1,444 | 5,009 / 1,969 | 0.926 | 6.7 |
| Deep | on | 280 / 459 | 309 / 2,640 | 354 / 8,375 | 412 / 3,825 | 405 / 4,791 | 0.952 | 12.5 |
| Deep+Tools | on | 2,766 / 1,567 | 2,981 / 2,850 | 4,259 / 9,514 | 3,091 / 4,450 | 3,791 / 5,278 | 0.943 | 20.2 |
| Vote (5) | on | 1,398 / 2,226 | 1,491 / 11,050 | 1,664 / 37,923 | 1,984 / 17,664 | 1,893 / 20,373 | 0.967 | 27.3 |
| Vote+Tools (5) | on | 12,762 / 4,245 | 15,110 / 13,584 | 21,223 / 40,582 | 14,376 / 20,187 | 17,637 / 21,541 | 0.963 | 33.4 |

Forced routes (153 pool questions, slice, pilot grader); slice GPU-min per 100 in brackets: Fast off 653 / 2,083 [9.1],
Tools off 4,219 / 1,580 [12.4], Deep on 456 / 4,162 [17.5], Deep+Tools on 6,577 / 3,153 [15.2], Forced Code on 19,913 / 5,547 [30.4],
Forced Rules off 6,104 / 1,044 [5.4], Forced SymPy off 5,775 / 963 [4.5], Self-Check off 2,177 / 3,407 [9.0].

Full benchmarks and the small test (thinking on, full H100):

| Benchmark | Run | n | in / out per question | Wall-clock |
|---|---|---|---|---|
| MATH-500 | test 01, offline greedy, cap 131,072 | 500 | 140 / 2,438 | 35.6 min for 500 (7.1 min per 100) |
| GSM8K | small test, full loop with tools, cap 32,768 | 66 | 2,594 / 765 | |
| GPQA-Diamond | small test, as above | 20 | 3,709 / 14,982 | |
| AIME 2025 / 2026 | small test, as above | 20 + 20 | 5,480 / 13,283 and 4,661 / 10,633 | |

## 5. AIME-length thinking

| Set (route) | Samples | p50 | p90 | p99 | Over 4,096 | Over 8,192 | Hit the 32,768 cap |
|---|---|---|---|---|---|---|---|
| Pool AIME, Fast (off) | 283 | 3,442 | 9,234 | 21,438 | 39% | 15% | 0.4% |
| Pool AIME, Deep (on) | 291 | 4,375 | 21,711 | 32,768 | 52% | 32% | 5.5% |
| Pool AIME, Vote samples (on) | 1,392 | 4,414 | 18,861 | 32,768 | 52% | 31% | 4.1% |
| AIME 2025, small test (on, whole loop) | 20 | 5,969 | 38,244 | | 65% | 45% | 0 |
| AIME 2026, small test (on, whole loop) | 20 | 8,006 | 42,524 | | 60% | 45% | 1 |
| GPQA-Diamond, small test (on) | 20 | 4,430 | 55,125 | | 50% | 30% | 1 |
| MATH-500, test 01 (on, cap 131,072) | 500 | 498 | 5,110 | 35,678 | 13% | 6% | 2 hit 131,072 |

A 4,096 or 8,192 cap would cut 30-65% of AIME answers with thinking on. CQL's AIME and GPQA-Diamond settings use 131,072 with
truncation scored wrong, so the final Modal runs must keep 131,072 for those to stay comparable.

## Colab training plan

1. Regrade on CPU (Mac or Colab CPU): after the RLVR-IFeval download yes, regrade the 236 instruction rows of the 6 routes from
   `pool_traces`, rebuild `per_question.jsonl` and `summary.json`, and keep the old files beside them.
2. Package one private archive (about 110 MB): the regraded labels folder (per_question, split, summary, 5 MB), question text
   (2.4 MB), gold for the 1,450 (cut from the 3.7 GB `pool.clean.jsonl`, under 2 MB), the forced pilot (12 MB) and the 6 route traces
   (94 MB, needed only by the offline RL step). Put it in a private Kaggle dataset or Google Drive.
3. Supervised routers (`flotilla/routers/strategy_router.py`): ModernBERT-base label and success routers, max length 1,024,
   batch 16, 3 epochs on about 1,015 training questions. Minutes on a free T4 or P100. bge-small + logistic regression and
   nearest neighbours run on CPU. Same seeds (20261121-23) and the 0.5-point keep-rule margin.
4. Offline RL: `rl_router.py` today trains live against a Qwen server (`--serve`). An offline mode that replays stored route
   outcomes (correct, tokens, GPU-seconds, verifier verdict per step) has to be written first. Its actions are limited to chains
   of stored routes. CPU or a T4 is enough.
5. Pick on dev, one held-out evaluation, then export the chosen router (ModernBERT checkpoint about 600 MB, others under 10 MB).
6. Modal, once only: one H100 container, vLLM 0.32.0, weights from a Modal Volume, compile cache in the Volume. Run the router
   on GSM8K (1,319), GPQA-Diamond (198) and AIME 2025 and 2026 (4 x 30 each) at CQL's settings.
