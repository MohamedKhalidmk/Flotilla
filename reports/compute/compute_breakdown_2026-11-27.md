# Compute breakdown, def-sylu, 1 Oct to 27 Nov 2026

Source: sacct on Fir, Nibi and Trillium (CPU and GPU logins), every job since 1 Oct (1,172 jobs that ran), with each
job's batch-step peak GPU memory and mean GPU utilization. Only khaledmk's jobs appear under def-sylu. GPU use began
29 Oct. Utilization is recorded on full GPUs only (MIG slices report 0). GPU memory on vLLM jobs is what vLLM reserved
(85% of the card or slice), not what the model needed. Slice-hours are on 3g.40gb MIG slices (about 3/7 of an H100).

Totals: 159 full-H100 GPU-hours + 444 slice-hours (about 190 H100-equivalent), so about 350 H100-equivalent hours;
648 CPU core-hours in CPU-only jobs (Fir 289, Nibi 6, Trillium 353). 116 GPU-hours ended FAILED, TIMEOUT or
CANCELLED (detail below; some of it was resumed work, not lost).

## Per experiment

| Project | Experiment (objective) | Data | GPU type | GPU jobs | GPU-h | GPU mem mean/max | Util (full) | Pilot or full | Key finding | Why run · why this size · why this hardware |
|---|---|---|---|---|---|---|---|---|---|---|
| Flotilla | Strategy route labels, test 04 run-03/04 (label Fast, Tools, Deep, Vote routes for router training) | 1,500-question pool, after a 6-job pilot | full H100 (some 4x H100) | 164 | 71.5 | 78 / 301 GB (vLLM reserve) | 82% | full | Labels for routers F30/F31; oracle 151 of 153 on the pilot slice (145 after the grader audit) | Routers need one label per route per question · the whole pool so the router sees every task type · gpt-oss, Command A and Qwen FP8 needed full H100s, Qwen W4A16 ran beside them |
| Flotilla | LongMemEval route labels, run-04-lme (all 10 routes on LongMemEval) | LongMemEval-S, all 500 questions x 10 routes | 3g.40gb slice | 286 | 120.0 | 33 / 39 GB | n/a | full | Memory route labels for the router; judged by Haiku (majority of 3) | The router must learn when the Memory route wins · all 500 for a full benchmark label set · Qwen W4A16 fits a 40 GB slice, so slices, not full H100s |
| GRAFT | Writer v2 rebuild, G41 (fix why facts were never written) | 76 LongMemEval dev histories | 3g.40gb slice | 179 | 139.7 | 29 / 37 GB | n/a | pilot-size subset (76 of 500) | Gold answer in the graph 44 of 65 (old 28); empty sessions 80 (old 936) | Test the writer fix before rebuilding all 500 · 76 dev histories, held-out untouched · writer runs on Qwen, slice is enough |
| Flotilla/GRAFT | LongMemEval history pre-build (other 424 histories with writer v2) | 424 histories (130 done, 294 held now) | 3g.40gb slice | 130 | 113.7 | 35 / 36 GB | n/a | full (in progress) | Not a result yet; feeds the single relabel | Needed before the full relabel · all remaining histories · one slice per history (about 52 min each) |
| GRAFT | FactConsolidation tests 01-09 (read order, retrieval variants, bases, guide, working memory, Qwen) | FC-MH 262k, 100 questions | full H100 (Fir), slices (Nibi), CPU | 78 GPU + 50 CPU | 14.9 full + 19.7 slice | 18 / 36 GB | 4% | full split (100 of 100) | G35 (guide) kept: 48.3 on Qwen vs G08 44.0 | Each test answered one design question · the whole 100-question split · Fir full-H100 jobs used only 1-2 GB (embeddings): should have been CPU |
| GRAFT | Test 10 passage index, runs 01-03 (does a passage index beat guided facts) | FC-MH 262k, 100 questions x 3 repeats | slices (runs 01-02), full H100 (run-03) | 46 | 23.1 slice + 4.7 full | 41 / 70 GB | 100% | full | G52 55.0 vs G35 51.7 same day; passage index G49 dropped | Index vs facts decision · full split, 3 repeats for spread · Qwen on slices; run-03 on Trillium (no slices there) |
| Flotilla | MATH-500 check of quantized models (pick the served Qwen build) | MATH-500, 500 questions | full H100 | 24 | 26.3 | 53 / 78 GB | 38% | full | W4A16 0.984 = FP8 0.984, so W4A16 served | Choose quantization · full MATH-500 for a 1-point margin · FP8 and BF16 builds needed full H100s; the W4A16 runs could have used slices |
| Flotilla | Router-B label runs, test 03 (Phi and Qwen labels) | router-B label set | full H100 | 9 | 24.0 | 69 / 76 GB | 68% | full | Phi dropped for gpt-oss (user decision) | Compare models as route backends · the label set · FP8/BF16 models needed full H100s |
| Flotilla | LLM verifier routes F33/F34, test 06 | pool subset | 3g.40gb slice | 12 | 14.3 | 37 / 39 GB | n/a | pilot | Verifier hurt: Fast 81.1 to 76.3, Deep 92.5 to 84.2; dropped | Test a cheap accuracy fix · enough to see the effect · Qwen on slices |
| Flotilla | Forced-route pilot F37-F40 | 153 pool + 40 LongMemEval questions | 3g.40gb slice | 17 | 8.9 | 37 / 39 GB | n/a | pilot | No forced route has a unique win; all four add 3 to the oracle | Decide whether to add forced routes · pilot set before the 500-question run · slices |
| GRAFT | Early GNN and GOAt runs (Oct 30-Nov 13) | FC-MH 262k | full H100, 1g.10gb | 6 | 6.4 full + 0.7 slice | 1 / 2 GB | 0% | pilot | GNN checkpoint gnn_bge_400w | Train the retrieval GNN · small runs · used 2 GB and 0% of a full H100: CPU or 1g.10gb was enough |
| GRAFT | Test 12, HippoRAG 2 vs G52 vs BM25 (Qwen part stopped; Haiku part running) | FC-MH 262k, 100 x 3 | full H100 (Trillium); Haiku on CPU | 10 GPU + 7 CPU | 4.9 | 60 / 78 GB | 66% | full | Haiku: G52 46.3, BM25 4.3; HippoRAG 2 pending | Compare with a published graph RAG · full split · Qwen plus NV-Embed-v2 need a full GPU; Haiku runs need only CPU |
| GRAFT | LongMemEval retrieval comparison (fixed 50/100/200, G39, G40) | 76 dev histories x 5 arms x 3 | slices (r0, Fir), full H100 (Trillium) | 20 | 3.0 slice + 1.5 full | 61 / 71 GB | 100% | subset (76 of 500) | Free check r0: f200 38, f100 36, f50 33, G39/G40 30 of 76; judge pending | How many facts to retrieve · dev subset · Qwen |
| Flotilla | Smoke tests, quantization, router train/eval, other | small | full H100 | 34 | 4.8 | up to 75 GB | 30-60% | pilot | Setup checks | Check each model and harness before labelling · minimal · full H100 for unquantized models |
| both | CPU-only work: GRAFT Haiku runs, fake-answer smokes, graph embeddings, T-REx guide, grading and regrades, audits, judge merges, router training, BM25 and G52 on Haiku | | CPU | 141 | 648 CPU-h | | | | | No model on the node: retrieval, GNN, scoring and API calls run fine on CPU |

Why Qwen needs a GPU: Qwen3.8-27B W4A16 is 19 GB of weights on disk; with the KV cache for 64k-token contexts it needs
roughly 25-35 GB of GPU memory. The smallest card that fits is a 3g.40gb slice (our slice jobs peaked at 35-39 GB
because vLLM reserves 85% of the slice); a 2g.20gb slice is too small for the weights alone. On CPU a 27B model
generates a few tokens per second, and our runs write up to 4,096 tokens per answer for 100 to 1,500 questions per route,
so a one-hour slice job would take days. NV-Embed-v2 (7B, 16-30 GB) needs a GPU for the same reason.

## Duplicates (race copies)

How it works: the same batch is submitted on Fir, Nibi and Trillium at once; a watcher checks the queues every 15 s to
5 min, keeps the first copy that starts, and cancels the other copies (paid API jobs: never two running).

| What | Jobs | GPU-h | Why it happened · what changed |
|---|---|---|---|
| Copies cancelled before starting | most race copies (all of 27 Nov's: test 12, rerun, retrieval) | 0 | as designed |
| Jobs cancelled within 10 min of starting (mostly losing copies) | 25 (19-23 Nov) | 0.2 | the losing copy started before it was cancelled · watcher now polls faster and cancels on the first start |
| Copies that completed on two or three clusters | 8 extra runs of 6 strategy-label jobs (19-20 Nov) | 2.5 | copies were cancelled by hand then, and some finished first · race watcher automated since 26 Nov |
| Retrieval r0 rerun on Trillium | 5 | 0.5 | deliberate: keep the whole comparison on one cluster and GPU type |
| HippoRAG Haiku copy on an A100 node | 1 | 0.03 | started, failed in 2 min on an old CPU (illegal instruction), no API spend · A100 nodes excluded |

## Reruns caused by bugs or changed settings

| Cause | Jobs | GPU-h | Why · what changed so it does not repeat |
|---|---|---|---|
| G41 writer rebuild: 8 shard jobs timed out, then per-history jobs failed or were cancelled during writer fixes | 102 | 74 slice | shards too long for the time limit, writer bugs found on the run · one job per history with checkpoints and a 1,200 s vLLM start limit |
| LongMemEval labels: timeouts and failures | 58 | 23 slice | Memory route slower than estimated · longer limits, smaller shards; most timed-out work resumed |
| First-days failures and cancels (MATH-500, smoke, strategy labels, router-B, quantization) | 62 | 10.3 full | missing tool loop, caps, environment problems on 19-20 Nov · smoke jobs now run first on every new model |
| Test 10 run-01 at a 1,024 cap, superseded | 15 | 7.4 slice | answers cut at 1,024 tokens · 4,096 is now the standard Qwen cap |
| GRAFT Qwen job run twice (graft-q-all) | 1 extra | 4.5 slice | rerun after a fix · n/a |
| Test 12 Qwen: HippoRAG failed twice (missing package, vLLM out of memory beside NV-Embed-v2), then stopped by the user | 10 | 3.8 full | environment pins added, vLLM memory share settable · stopped on the user's call |
| Seed bug (jobs submitted without VLLM_SEED) | 6 | 0 | cancelled before starting · seed set per repeat in every submit script |
| Grading bug (math checker missing, math graded wrong) | 0 GPU | 0 | regraded free on CPU · every grading run now grades 11 known answers first and stops if any is off |
| Watcher bug (bash 3.2, cancelled held copies) | 0 GPU | 0 | lost queue position only · watcher rewritten without associative arrays |

## Where a CPU or smaller GPU would have been enough

| Jobs | GPU-h | Evidence | Better choice |
|---|---|---|---|
| GRAFT FactConsolidation runs on Fir full H100s (19-20 Nov) | 14.9 full | 1-2 GB GPU memory, 4% utilization | CPU (moved to CPU jobs from 20 Nov) |
| Early GRAFT GNN and GOAt runs | 6.4 full | 2 GB, 0% | CPU or 1g.10gb |
| MATH-500 runs of the W4A16 build | part of 26.3 full | 38% mean utilization | 3g.40gb slice |

## Claims checked

| Claim | Verdict |
|---|---|
| We ran pilots on small slices before scaling | Partly. Pilots or smokes came first for the strategy labels (6-job pilot), LongMemEval memory route (10-question pilot), forced routes (153 + 40), test 10 (CPU smoke and a 10-question toy) and test 12 Haiku. But the 19-20 Nov pilots ran on full H100s, not slices; the G41 rebuild started as 8 large jobs that timed out (19 slice-h); test 12 on Qwen went straight to full jobs and failed twice. |
| Duplicate copies were cancelled before running, not run twice | Mostly, not always. Since 26 Nov every losing copy was cancelled before starting. Earlier, 25 copies started and were cancelled within 10 minutes (0.2 GPU-h) and 6 strategy-label jobs completed on two or three clusters (8 extra runs, 2.5 GPU-h). |
| No single full-size benchmark run has been done yet | Wrong. Full-size runs: LongMemEval-S, all 500 questions on all 10 routes (21 Nov); the 1,500-question strategy pool; MATH-500 (500 questions); FactConsolidation MH 262k, all 100 questions (tests 08-10, 12). Not yet full-size: the LongMemEval history pre-build (130 of 424, held) and MedMemoryBench (not started). |
