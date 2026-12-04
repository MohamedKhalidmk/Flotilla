# Cluster copies against GitHub, 2026-12-03

Read-only check (STATUS row 59): nothing was copied, fetched into or changed on any cluster. GitHub refs: Flotilla
`restructure` 3de02cc, GRAFT `graft-linking-hybrid` 9610a7d. Fir was not reached (its SSH key prompt timed out), so
this covers Nibi and Trillium only. No cluster copy is a git checkout; files were compared by git blob id, and code
files by content with import lines and moved-module paths ignored.

## Copies

| Cluster | Repo | Path | Files (no envs) | Size |
|---|---|---|---|---|
| Nibi | Flotilla | `/project/6114699/khaledmk/flotilla` | 182 | 1.3 MB |
| Trillium | Flotilla | `/project/def-sylu/khaledmk/flotilla` | 173 | 2.1 MB |
| Nibi | GRAFT | `/project/6114699/khaledmk/SGAR` | 2127 | 119.9 MB |
| Trillium | GRAFT | `/scratch/khaledmk/sgar/SGAR` | 1597 | 35.2 MB |

GitHub trees: Flotilla 580 files, GRAFT 958 files (submodules MemoryAgentBench 5380260 and GOAt 1ef20f0 as pointers).

## Nibi, Flotilla: code

Code files on the cluster: identical to GitHub 19, same apart from imports and module paths 43, other differences 28, submodule files 0, no GitHub counterpart 0.

| File (cluster -> GitHub) | Lines only on cluster | Lines only on GitHub | First difference |
|---|---|---|---|
| `flotilla/rl_router.py -> flotilla/routers/rl_router.py` | 11 | 101 | `+    python -m flotilla.rl_router offline-train    --labels DIR --items GLOB [GLOB ...] --out DIR [--answers r` |
| `tests/test_memory_route.py` | 1 | 69 | `-"""Memory routes (flotilla/memory_route.py): availability, GRAFT documents, cache keys, the memory block, the` |
| `flotilla/label_loop.py -> flotilla/routers/label_loop.py` | 2 | 41 | `-The first labels (flotilla/router_labels.py) made one plain generation call with a prompt that offers tools b` |
| `tests/test_rl_router.py` | 1 | 35 | `-"""flotilla/rl_router.py with fake models only: masks, stop, the supervised start, reward with the time penal` |
| `flotilla/graft_bridge.py -> flotilla/memory/graft_bridge.py` | 3 | 3 | `-    $GRAFT_PYTHON flotilla/graft_bridge.py BRIDGE_IN.json BRIDGE_OUT.jsonl` |
| `scripts/fir/submit_lme_retrieval.sh` | 1 | 4 | `-sbatch --parsable --account=def-sylu_gpu --gpus-per-node=${GPU:-h100:1} --cpus-per-task=12 --mem=100G --chdir` |
| `flotilla/memory_route.py -> flotilla/memory/memory_route.py` | 2 | 2 | `-subprocess: flotilla/graft_bridge.py, started with GRAFT's Python, imports GRAFT from $GRAFT_REPO (GraftAgent` |
| `flotilla/strategy_router.py -> flotilla/routers/strategy_router.py` | 2 | 2 | `-DIR (--labels) is a graded folder written by flotilla/strategy_labels.py: per_question.jsonl, split.json, sum` |
| `flotilla/smalltest.py -> flotilla/core/smalltest.py` | 2 | 2 | `-    # Memory routes (flotilla/memory_route.py): LongMemEval items get the run-item shape; items without a his` |
| `scripts/fir/submit_rl_router.sh` | 2 | 2 | `-# test-04 router 5, live RL over route steps (flotilla/rl_router.py), on Fir.` |
| `scripts/fir/longmemeval_cpu.sbatch` | 2 | 2 | `-# LongMemEval for the Memory-route labels (flotilla/longmemeval.py): leakage units, leakage check (13-gram + ` |
| `tests/test_strategy_router.py` | 1 | 1 | `-"""flotilla/strategy_router.py on small synthetic labels: route order and masks from the labels, "none" items` |
| `tests/test_label_merge.py` | 1 | 1 | `-"""The LongMemEval label merge's verdict checks (flotilla/strategy_labels.py)."""` |
| `tests/test_references.py` | 1 | 1 | `-    for f in ("flotilla/memory_route.py", "flotilla/longmemeval.py", "flotilla/scoring.py", "prompts/vote_usc` |
| `flotilla/trace.py -> flotilla/core/trace.py` | 1 | 1 | `-# Rules and order: PROTOCOL.md section 7 and flotilla/scoring.error_stage. token_cap (proposed 2026-11-22) sp` |
| `flotilla/system.py -> flotilla/core/system.py` | 1 | 1 | `-PROMPTS = Path(__file__).resolve().parent.parent / "prompts"` |
| `flotilla/calib_pool.py -> flotilla/data/calib_pool.py` | 1 | 1 | `-"""Write the W4A16 calibration text (flotilla/quantize.py: HuggingFaceH4/ultrachat_200k train_sft[:512]) as a` |
| `flotilla/toy_gate.py -> flotilla/research/toy_gate.py` | 1 | 1 | `-            conf = json.load(open(Path(__file__).resolve().parents[1] / f"configs/systems/qwen_strategy_{rout` |
| `flotilla/vendor/open_instruct_if_functions.py -> flotilla/core/vendor/open_instruct_if_functions.py` | 1 | 1 | `-# ground_truth rules; Flotilla grades instruction questions with them (flotilla/ifeval_rules.grade_ground_tru` |
| `scripts/fir/submit_supersede_check.sh` | 1 | 1 | `-# Supersede check on chat histories (flotilla/supersede_check.py): build GRAFT graphs for the toy histories` |
| `scripts/fir/submit_forced_pilot.sh` | 1 | 1 | `-sbatch --parsable $RES \` |
| `scripts/fir/submit_strategy_router.sh` | 1 | 1 | `-# test-04 supervised routers (flotilla/strategy_router.py) on Fir: one GPU job for the two ModernBERT routers` |
| `scripts/nibi/submit_strategy.sh` | 1 | 1 | `-# test-04 route labelling: one 1-GPU job per shard of labelitems_strategy (flotilla/strategy_items.py).` |
| `scripts/nibi/submit_labels.sh` | 1 | 1 | `-# Router labels through the Flotilla loop: one 1-GPU job per label shard (flotilla/label_loop.py make-items).` |
| `flotilla/strategy_labels.py -> flotilla/routers/strategy_labels.py` | 0 | 1 | `+    assert_grader_sane()   # known right and wrong answers first (user, 2026-11-26)` |
| `flotilla/scoring.py -> flotilla/core/scoring.py` | 0 | 1 | `+    assert_grader_sane()   # known right and wrong answers first (user, 2026-11-26)` |
| `flotilla/failure_audit.py -> flotilla/research/failure_audit.py` | 0 | 1 | `+    assert_grader_sane()   # known right and wrong answers first (user, 2026-11-26)` |
| `flotilla/model_audit.py -> flotilla/research/model_audit.py` | 0 | 1 | `+    assert_grader_sane()   # known right and wrong answers first (user, 2026-11-26)` |

## Trillium, Flotilla: code

Code files on the cluster: identical to GitHub 17, same apart from imports and module paths 37, other differences 24, submodule files 0, no GitHub counterpart 0.

| File (cluster -> GitHub) | Lines only on cluster | Lines only on GitHub | First difference |
|---|---|---|---|
| `tests/test_system.py` | 0 | 130 | `+    """Checks that parse_final takes the answer and confidence from the last JSON block, and gives None when ` |
| `flotilla/rl_router.py -> flotilla/routers/rl_router.py` | 11 | 101 | `+    python -m flotilla.rl_router offline-train    --labels DIR --items GLOB [GLOB ...] --out DIR [--answers r` |
| `tests/test_tools.py` | 0 | 72 | `+    """Checks that sympy_check treats one half and 0.5, and a boxed 2 times root 2 and root 8, as equal, and ` |
| `flotilla/label_loop.py -> flotilla/routers/label_loop.py` | 2 | 41 | `-The first labels (flotilla/router_labels.py) made one plain generation call with a prompt that offers tools b` |
| `scripts/trillium/lme_job.sbatch -> scripts/fir/lme_job.sbatch` | 18 | 8 | `-# Trillium twin of scripts/fir/lme_job.sbatch (2026-11-27): LongMemEval GPU job, optional GRAFT setup, then` |
| `flotilla/graft_bridge.py -> flotilla/memory/graft_bridge.py` | 3 | 3 | `-    $GRAFT_PYTHON flotilla/graft_bridge.py BRIDGE_IN.json BRIDGE_OUT.jsonl` |
| `flotilla/memory_route.py -> flotilla/memory/memory_route.py` | 2 | 2 | `-subprocess: flotilla/graft_bridge.py, started with GRAFT's Python, imports GRAFT from $GRAFT_REPO (GraftAgent` |
| `flotilla/strategy_router.py -> flotilla/routers/strategy_router.py` | 2 | 2 | `-DIR (--labels) is a graded folder written by flotilla/strategy_labels.py: per_question.jsonl, split.json, sum` |
| `flotilla/smalltest.py -> flotilla/core/smalltest.py` | 2 | 2 | `-    # Memory routes (flotilla/memory_route.py): LongMemEval items get the run-item shape; items without a his` |
| `scripts/fir/submit_rl_router.sh` | 2 | 2 | `-# test-04 router 5, live RL over route steps (flotilla/rl_router.py), on Fir.` |
| `scripts/fir/longmemeval_cpu.sbatch` | 2 | 2 | `-# LongMemEval for the Memory-route labels (flotilla/longmemeval.py): leakage units, leakage check (13-gram + ` |
| `flotilla/trace.py -> flotilla/core/trace.py` | 1 | 1 | `-# Rules and order: PROTOCOL.md section 7 and flotilla/scoring.error_stage. token_cap (proposed 2026-11-22) sp` |
| `flotilla/system.py -> flotilla/core/system.py` | 1 | 1 | `-PROMPTS = Path(__file__).resolve().parent.parent / "prompts"` |
| `flotilla/calib_pool.py -> flotilla/data/calib_pool.py` | 1 | 1 | `-"""Write the W4A16 calibration text (flotilla/quantize.py: HuggingFaceH4/ultrachat_200k train_sft[:512]) as a` |
| `flotilla/toy_gate.py -> flotilla/research/toy_gate.py` | 1 | 1 | `-            conf = json.load(open(Path(__file__).resolve().parents[1] / f"configs/systems/qwen_strategy_{rout` |
| `flotilla/vendor/open_instruct_if_functions.py -> flotilla/core/vendor/open_instruct_if_functions.py` | 1 | 1 | `-# ground_truth rules; Flotilla grades instruction questions with them (flotilla/ifeval_rules.grade_ground_tru` |
| `scripts/fir/submit_supersede_check.sh` | 1 | 1 | `-# Supersede check on chat histories (flotilla/supersede_check.py): build GRAFT graphs for the toy histories` |
| `scripts/fir/submit_strategy_router.sh` | 1 | 1 | `-# test-04 supervised routers (flotilla/strategy_router.py) on Fir: one GPU job for the two ModernBERT routers` |
| `scripts/nibi/submit_strategy.sh` | 1 | 1 | `-# test-04 route labelling: one 1-GPU job per shard of labelitems_strategy (flotilla/strategy_items.py).` |
| `scripts/nibi/submit_labels.sh` | 1 | 1 | `-# Router labels through the Flotilla loop: one 1-GPU job per label shard (flotilla/label_loop.py make-items).` |
| `flotilla/strategy_labels.py -> flotilla/routers/strategy_labels.py` | 0 | 1 | `+    assert_grader_sane()   # known right and wrong answers first (user, 2026-11-26)` |
| `flotilla/scoring.py -> flotilla/core/scoring.py` | 0 | 1 | `+    assert_grader_sane()   # known right and wrong answers first (user, 2026-11-26)` |
| `flotilla/failure_audit.py -> flotilla/research/failure_audit.py` | 0 | 1 | `+    assert_grader_sane()   # known right and wrong answers first (user, 2026-11-26)` |
| `flotilla/model_audit.py -> flotilla/research/model_audit.py` | 0 | 1 | `+    assert_grader_sane()   # known right and wrong answers first (user, 2026-11-26)` |

## Nibi, GRAFT: code

Code files on the cluster: identical to GitHub 105, same apart from imports and module paths 0, other differences 43, submodule files 1021, no GitHub counterpart 0.

| File (cluster -> GitHub) | Lines only on cluster | Lines only on GitHub | First difference |
|---|---|---|---|
| `tests/test_core.py` | 10 | 48 | `+    """Checks that OpenAI-format requests become Anthropic requests with sampling dropped, thinking off and t` |
| `tests/test_writer_v2.py` | 0 | 22 | `+    """Checks that salvage_facts recovers every complete fact before the cut in a truncated reply, and return` |
| `scripts/trex_guide.py` | 5 | 10 | `+# Sources: t-rex, bge-small (docs/reference/REFERENCES.md)` |
| `tests/test_adaptive.py` | 0 | 10 | `+    """Checks that drop_cut cuts at the largest score ratio drop between the lo and hi bounds, including zero` |
| `tests/test_working_memory.py` | 1 | 6 | `+    """Checks that graph-mode working memory fills each step's placeholder from the previous result, links a ` |
| `tests/test_run_owner.py` | 0 | 6 | `+    """Checks that a run folder counts as this job's own only when its owner file names the current Slurm job` |
| `tests/test_bridge.py` | 0 | 6 | `+    """Checks that bridge_weight lowers the walk weight only on edges touching base-layer facts, and that no ` |
| `docs/design/theme/theme.py` | 3 | 3 | `-# ------------------------------------------------------------------ registry (docs/REGISTRY.md)` |
| `tests/test_guide.py` | 0 | 4 | `+    """Checks that the guide's link pass adds a revision missed across relation spellings and merges same-ent` |
| `tests/test_eig.py` | 0 | 3 | `+# Sources: eig-search (docs/reference/REFERENCES.md)` |
| `tests/test_hipporag_fake.py` | 0 | 2 | `+    """Checks that each HippoRAG-v2 variant runs end to end in fake mode, answers every question, and makes o` |
| `tests/test_knowl_tam_fake.py` | 0 | 2 | `+    """Checks that Knowl and total-agent-memory each run end to end through eval.run in fake mode and answer ` |
| `tests/test_gateway_trace.py` | 0 | 2 | `+    """Checks that the gateway usage log records request and message IDs, a request hash that ignores dropped` |
| `tests/test_letta_fake.py` | 0 | 2 | `+    """Checks that each Letta variant runs end to end in fake mode, stores every chunk, searches then answers` |
| `tests/test_mem0_fake.py` | 0 | 2 | `+    """Checks that each Mem0 variant runs end to end on the fake gateway, stores memories, and records ADD ev` |
| `scripts/fir/setup_hipporag_official_env.sh` | 1 | 1 | `-"$ENV/bin/pip" install -q -r "$REPO/$ENV/requirements.notorch.txt" accelerate` |
| `scripts/fir/clean_base.py` | 0 | 1 | `+# Sources: nltk-stopwords (docs/reference/REFERENCES.md)` |
| `scripts/fir/stopword_links.py` | 0 | 1 | `+# Sources: nltk-stopwords (docs/reference/REFERENCES.md)` |
| `eval/benchmark.py` | 0 | 1 | `+# Sources: memoryagentbench, densephrases (docs/reference/REFERENCES.md)` |
| `baselines/claude_llm.py` | 0 | 1 | `+# Sources: anthropic-sdk, claude-haiku, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/knowl/bench_shim.py` | 0 | 1 | `+# Sources: knowl, total-agent-memory, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/knowl/agent.py` | 0 | 1 | `+# Sources: knowl, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/claude_gateway/server.py` | 0 | 1 | `+# Sources: anthropic-sdk, claude-haiku (docs/reference/REFERENCES.md)` |
| `baselines/total_agent_memory/agent.py` | 0 | 1 | `+# Sources: total-agent-memory, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/long_context/agent.py` | 0 | 1 | `+# Sources: memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/bm25/agent.py` | 0 | 1 | `+# Sources: bm25, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/mem0/agent.py` | 0 | 1 | `+# Sources: mem0, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/letta/agent.py` | 0 | 1 | `+# Sources: letta, memoryagentbench (docs/reference/REFERENCES.md)` |
| `my_method/working_memory.py` | 0 | 1 | `+# Sources: memoryagentbench (docs/reference/REFERENCES.md)` |
| `my_method/guide.py` | 0 | 1 | `+# Sources: t-rex, bge-small (docs/reference/REFERENCES.md)` |
| `my_method/answer.py` | 0 | 1 | `+# Sources: memoryagentbench (docs/reference/REFERENCES.md)` |
| `my_method/base_graph.py` | 0 | 1 | `+# Sources: t-rex, wikidata, rog, triad (docs/reference/REFERENCES.md)` |
| `my_method/retrieval.py` | 0 | 1 | `+# Sources: hipporag, networkx (docs/reference/REFERENCES.md)` |
| `my_method/writer.py` | 0 | 1 | `+# Sources: original, mquake, longmemeval (docs/reference/REFERENCES.md)` |
| `my_method/graph_store.py` | 0 | 1 | `+# Sources: nltk-stopwords (docs/reference/REFERENCES.md)` |
| `my_method/gnn/labels.py` | 0 | 1 | `+# Sources: subgraphrag (docs/reference/REFERENCES.md)` |
| `my_method/gnn/data_synthetic.py` | 0 | 1 | `+# Sources: mquake (docs/reference/REFERENCES.md)` |
| `my_method/gnn/features.py` | 0 | 1 | `+# Sources: subgraphrag, hipporag, networkx (docs/reference/REFERENCES.md)` |
| `my_method/gnn/eig.py` | 0 | 1 | `+# Sources: eig-search (docs/reference/REFERENCES.md)` |
| `my_method/gnn/train.py` | 0 | 1 | `+# Sources: goat, subgraphrag, pyg (docs/reference/REFERENCES.md)` |
| `my_method/gnn/goat.py` | 0 | 1 | `+# Sources: goat, gcn (docs/reference/REFERENCES.md)` |
| `my_method/gnn/data_subgraphrag.py` | 0 | 1 | `+# Sources: subgraphrag, rog (docs/reference/REFERENCES.md)` |
| `my_method/gnn/explain.py` | 0 | 1 | `+# Sources: goat (docs/reference/REFERENCES.md)` |

## Trillium, GRAFT: code

Code files on the cluster: identical to GitHub 92, same apart from imports and module paths 0, other differences 39, submodule files 1021, no GitHub counterpart 0.

| File (cluster -> GitHub) | Lines only on cluster | Lines only on GitHub | First difference |
|---|---|---|---|
| `scripts/trillium/run_qwen_graft.sbatch -> scripts/fir/run_qwen_graft.sbatch` | 24 | 16 | `-#SBATCH --account=def-sylu` |
| `baselines/hipporag/agent.py` | 0 | 7 | `+        except ValueError as exc:` |
| `scripts/trillium/setup_hipporag_official_env.sh -> scripts/fir/setup_hipporag_official_env.sh` | 2 | 2 | `-source "$(dirname "$0")/common.sh"; unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY n` |
| `eval/run.py` | 1 | 3 | `-    port = _free_port()` |
| `scripts/fir/run_qwen_graft.sbatch` | 1 | 1 | `-       --max-model-len 65536 --gpu-memory-utilization 0.85 --max-num-seqs 64 --reasoning-parser qwen3` |
| `scripts/fir/setup_hipporag_official_env.sh` | 1 | 1 | `-"$ENV/bin/pip" install -q -r "$REPO/$ENV/requirements.notorch.txt" accelerate` |
| `scripts/nibi/run_qwen_graft.sbatch` | 1 | 1 | `-       --max-model-len 65536 --gpu-memory-utilization 0.85 --max-num-seqs 64 --reasoning-parser qwen3` |
| `tests/test_session_docs.py` | 0 | 1 | `+# Sources: flotilla (docs/reference/REFERENCES.md)` |
| `tests/test_eig.py` | 0 | 1 | `+# Sources: eig-search (docs/reference/REFERENCES.md)` |
| `scripts/dnli_triples.py` | 0 | 1 | `+# Sources: dialogue-nli, flotilla (docs/reference/REFERENCES.md)` |
| `scripts/plan_relation_check.py` | 0 | 1 | `+# Sources: longmemeval, t-rex (docs/reference/REFERENCES.md)` |
| `scripts/trex_guide.py` | 0 | 1 | `+# Sources: t-rex, bge-small (docs/reference/REFERENCES.md)` |
| `scripts/fir/clean_base.py` | 0 | 1 | `+# Sources: nltk-stopwords (docs/reference/REFERENCES.md)` |
| `scripts/fir/stopword_links.py` | 0 | 1 | `+# Sources: nltk-stopwords (docs/reference/REFERENCES.md)` |
| `eval/benchmark.py` | 0 | 1 | `+# Sources: memoryagentbench, densephrases (docs/reference/REFERENCES.md)` |
| `baselines/claude_llm.py` | 0 | 1 | `+# Sources: anthropic-sdk, claude-haiku, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/knowl/bench_shim.py` | 0 | 1 | `+# Sources: knowl, total-agent-memory, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/knowl/agent.py` | 0 | 1 | `+# Sources: knowl, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/claude_gateway/server.py` | 0 | 1 | `+# Sources: anthropic-sdk, claude-haiku (docs/reference/REFERENCES.md)` |
| `baselines/total_agent_memory/agent.py` | 0 | 1 | `+# Sources: total-agent-memory, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/long_context/agent.py` | 0 | 1 | `+# Sources: memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/bm25/agent.py` | 0 | 1 | `+# Sources: bm25, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/mem0/agent.py` | 0 | 1 | `+# Sources: mem0, memoryagentbench (docs/reference/REFERENCES.md)` |
| `baselines/letta/agent.py` | 0 | 1 | `+# Sources: letta, memoryagentbench (docs/reference/REFERENCES.md)` |
| `my_method/working_memory.py` | 0 | 1 | `+# Sources: memoryagentbench (docs/reference/REFERENCES.md)` |
| `my_method/guide.py` | 0 | 1 | `+# Sources: t-rex, bge-small (docs/reference/REFERENCES.md)` |
| `my_method/answer.py` | 0 | 1 | `+# Sources: memoryagentbench (docs/reference/REFERENCES.md)` |
| `my_method/base_graph.py` | 0 | 1 | `+# Sources: t-rex, wikidata, rog, triad (docs/reference/REFERENCES.md)` |
| `my_method/retrieval.py` | 0 | 1 | `+# Sources: hipporag, networkx (docs/reference/REFERENCES.md)` |
| `my_method/writer.py` | 0 | 1 | `+# Sources: original, mquake, longmemeval (docs/reference/REFERENCES.md)` |
| `my_method/graph_store.py` | 0 | 1 | `+# Sources: nltk-stopwords (docs/reference/REFERENCES.md)` |
| `my_method/gnn/labels.py` | 0 | 1 | `+# Sources: subgraphrag (docs/reference/REFERENCES.md)` |
| `my_method/gnn/data_synthetic.py` | 0 | 1 | `+# Sources: mquake (docs/reference/REFERENCES.md)` |
| `my_method/gnn/features.py` | 0 | 1 | `+# Sources: subgraphrag, hipporag, networkx (docs/reference/REFERENCES.md)` |
| `my_method/gnn/eig.py` | 0 | 1 | `+# Sources: eig-search (docs/reference/REFERENCES.md)` |
| `my_method/gnn/train.py` | 0 | 1 | `+# Sources: goat, subgraphrag, pyg (docs/reference/REFERENCES.md)` |
| `my_method/gnn/goat.py` | 0 | 1 | `+# Sources: goat, gcn (docs/reference/REFERENCES.md)` |
| `my_method/gnn/data_subgraphrag.py` | 0 | 1 | `+# Sources: subgraphrag, rog (docs/reference/REFERENCES.md)` |
| `my_method/gnn/explain.py` | 0 | 1 | `+# Sources: goat (docs/reference/REFERENCES.md)` |

## What the code differences are

- Layout (Flotilla): both clusters have the flat `flotilla/*.py` layout; GitHub has `flotilla/core`, `routers`, `memory`,
  `data`, `research`, `legacy` (the reorganization, IDEAS 35). Most moved files differ only in imports, module paths in
  usage lines and `parents[2]` path depth.
- GitHub newer: `routers/rl_router.py` (offline-train and offline-evaluate, about 100 lines), `routers/label_loop.py`
  (grader sanity check), several tests, `scripts/colab/`, the experiment table scripts. GRAFT: `# Sources:` header lines
  and test docstrings added on GitHub; `GATEWAY_PORT` in `eval/run.py` and the refusal handling in
  `baselines/hipporag/agent.py` (test 12 Haiku) are on GitHub and Nibi, not on Trillium.
- Only on a cluster (would be lost by a fresh copy): Trillium twin scripts `scripts/trillium/lme_job.sbatch` (Flotilla),
  `scripts/trillium/run_qwen_graft.sbatch` and `scripts/trillium/setup_hipporag_official_env.sh` (GRAFT); Nibi's GRAFT
  `scripts/trex_guide.py` (older `--docs/--parses` arguments) and `docs/design/theme/theme.py` (reads `docs/REGISTRY.md`);
  Flotilla `env-freeze.txt` on Nibi; `scripts/fir/run_qwen_graft.sbatch` on Trillium has a fixed `--gpu-memory-utilization 0.85`
  where GitHub reads `VLLM_GPU_UTIL`.

## Results and labels on one cluster only

Roots: Flotilla `$SCRATCH/flotilla` (prefix `flotilla:`), GRAFT results (`results:`; Nibi `~/scratch/sgar/results`, Trillium
`/scratch/khaledmk/sgar/SGAR/results`). Model caches, envs, logs and checkpoints are left out. Fir not checked.

### Only on Nibi (96 folders)

| Folder | Files | MB |
|---|---|---|
| `flotilla:data/longmemeval` | 2 | 252.2 |
| `flotilla:forced_tools/logs` | 12 | 0.1 |
| `flotilla:forced_tools/pilot` | 35 | 4.0 |
| `flotilla:forced_tools/toy_gate_nibi_s` | 10 | 0.5 |
| `flotilla:lme/logs` | 60 | 0.1 |
| `flotilla:lme/runitems` | 41 | 498.7 |
| `flotilla:lme/runs` | 197 | 5.3 |
| `flotilla:lme/supersede` | 36 | 0.2 |
| `flotilla:lme_llmv/logs` | 24 | 0.1 |
| `flotilla:lme_llmv/runitems` | 1 | 37.6 |
| `flotilla:lme_llmv/runs` | 84 | 5.4 |
| `flotilla:runs/math500-qwen-w4a16-ours` | 2 | 0.1 |
| `flotilla:runs/router-labels-qwen` | 2 | 0.1 |
| `flotilla:runs/smalltest-cmda_local.failed-noprompts` | 4 | 0.1 |
| `flotilla:runs/smalltest-cmda_local.failed-oldcode` | 5 | 0.3 |
| `flotilla:runs/smalltest-cmda_local.failed-port` | 5 | 0.0 |
| `flotilla:runs/smalltest-gptoss_alone-math.failed-texttools` | 5 | 0.0 |
| `flotilla:runs/smalltest-gptoss_alone-mixed.failed-port` | 5 | 0.0 |
| `flotilla:runs/smalltest-gptoss_alone-ruler.old-032832` | 9 | 0.2 |
| `flotilla:runs/smalltest-qwen_w4a16_alone-math.texttools` | 9 | 0.3 |
| `flotilla:runs/smalltest-qwen_w4a16_alone-mixed` | 11 | 0.9 |
| `flotilla:runs/smalltest-qwen_w4a16_alone-mixed.failed-034601` | 5 | 0.1 |
| `flotilla:runs/smalltest-qwen_w4a16_alone-mixed.texttools` | 5 | 0.1 |
| `flotilla:runs/smalltest-qwen_w4a16_alone-ruler` | 11 | 0.5 |
| `flotilla:runs/smalltest-qwen_w4a16_alone-vision` | 11 | 0.2 |
| `flotilla:runs/smoke-gptoss-native` | 5 | 0.1 |
| `flotilla:runs/smoke-gptoss_alone-031952` | 5 | 0.1 |
| `flotilla:runs/smoke-qwen-native` | 5 | 0.1 |
| `flotilla:runs/st-math500-gptoss20b-high` | 2 | 0.0 |
| `flotilla:runs/st-math500-gptoss20b-low` | 2 | 0.0 |
| `flotilla:runs/st-math500-gptoss20b-medium` | 2 | 0.0 |
| `flotilla:runs/st-math500-phi4-reasoning` | 2 | 0.0 |
| `results:runs/exp_passages_g35_r0_20261123-014006_j28588394` | 11 | 4.1 |
| `results:runs/exp_passages_g35_r1_20261123-014951_j28588395` | 11 | 4.1 |
| `results:runs/exp_passages_g35_r2_20261123-015241_j28588397` | 11 | 4.1 |
| `results:runs/exp_passages_g49_r0_20261123-015241_j28588398` | 11 | 5.1 |
| `results:runs/exp_passages_g49_r1_20261123-015241_j28588399` | 11 | 5.1 |
| `results:runs/exp_passages_g49_r2_20261123-015241_j28588400` | 11 | 5.2 |
| `results:runs/exp_passages_g50_r0_20261123-014907_j28588401` | 11 | 6.4 |
| `results:runs/exp_passages_g50_r1_20261123-014951_j28588402` | 11 | 6.3 |
| `results:runs/exp_passages_g50_r2_20261123-015241_j28588403` | 11 | 6.4 |
| `results:runs/exp_passages_g51_r0_20261123-015705_j28588404` | 11 | 5.6 |
| `results:runs/exp_passages_g51_r1_20261123-015705_j28588405` | 11 | 5.5 |
| `results:runs/exp_passages_g51_r2_20261123-020108_j28588406` | 11 | 5.6 |
| `results:runs/exp_passages_g52_r0_20261123-020143_j28605267` | 11 | 6.7 |
| `results:runs/exp_passages_g52_r1_20261123-020108_j28605269` | 11 | 6.8 |
| `results:runs/exp_passages_g52_r2_20261123-021021_j28605270` | 11 | 6.8 |
| `results:runs/exp_passages_g53_r0_20261123-025559_j28605271` | 9 | 2.5 |
| `results:runs/exp_passages_g53_r1_20261123-025559_j28605293` | 9 | 2.6 |
| `results:runs/exp_passages_g53_r2_20261123-025559_j28605327` | 9 | 2.5 |
| `results:runs/exp_qwen1024_a_modec_r0_20261122-001935_j28366750` | 10 | 4.1 |
| `results:runs/exp_qwen1024_a_modec_r1_20261122-001935_j28366764` | 10 | 4.1 |
| `results:runs/exp_qwen1024_a_modec_r2_20261122-001935_j28366766` | 10 | 4.1 |
| `results:runs/exp_qwen1024_b_guide_r0_20261122-013222_j28366767` | 11 | 4.2 |
| `results:runs/exp_qwen1024_b_guide_r1_20261122-013848_j28366768` | 11 | 4.2 |
| `results:runs/exp_qwen1024_b_guide_r2_20261122-013707_j28366769` | 9 | 2.5 |
| `results:runs/exp_qwen1024_b_guide_r2_20261122-102450_j28448320` | 11 | 4.1 |
| `results:runs/exp_qwen1024_c_wm_graph_v2_r0_20261122-015514_j28366770` | 11 | 1.8 |
| `results:runs/exp_qwen1024_c_wm_graph_v2_r1_20261122-014641_j28366790` | 8 | 1.3 |
| `results:runs/exp_qwen1024_c_wm_graph_v2_r1_20261122-120752_j28448417` | 11 | 1.8 |
| `results:runs/exp_qwen1024_c_wm_graph_v2_r2_20261122-021939_j28366805` | 8 | 1.3 |
| `results:runs/exp_qwen1024_c_wm_graph_v2_r2_20261122-120626_j28448434` | 11 | 1.8 |
| `results:runs/exp_qwen1024_cm_wm_prompt_v2_r0_20261122-021939_j28366840` | 11 | 1.7 |
| `results:runs/exp_qwen1024_cm_wm_prompt_v2_r1_20261122-023038_j28366859` | 11 | 1.7 |
| `results:runs/exp_qwen1024_cm_wm_prompt_v2_r2_20261122-022050_j28366862` | 8 | 1.4 |
| `results:runs/exp_qwen1024_cm_wm_prompt_v2_r2_20261122-121223_j28448436` | 11 | 1.7 |
| `results:runs/exp_qwen1024_e_guide_wm_v2_r0_20261122-023038_j28366864` | 9 | 1.3 |
| `results:runs/exp_qwen1024_e_guide_wm_v2_r0_20261122-121519_j28448439` | 12 | 1.8 |
| `results:runs/exp_qwen1024_e_guide_wm_v2_r1_20261122-023206_j28366866` | 12 | 1.8 |
| `results:runs/exp_qwen1024_e_guide_wm_v2_r2_20261122-065712_j28366871` | 12 | 1.8 |
| `results:runs/exp_qwen1024_g39_r0_20261122-065712_j28412989` | 11 | 3.7 |
| `results:runs/exp_qwen1024_g39_r1_20261122-065921_j28412991` | 11 | 3.7 |
| `results:runs/exp_qwen1024_g39_r2_20261122-065904_j28412999` | 11 | 3.7 |
| `results:runs/exp_qwen1024_g40_r0_20261122-065904_j28413001` | 11 | 4.4 |
| `results:runs/exp_qwen1024_g40_r1_20261122-065921_j28413026` | 11 | 4.4 |
| `results:runs/exp_qwen1024_g40_r2_20261122-065904_j28413036` | 9 | 3.5 |
| `results:runs/exp_qwen1024_g40_r2_20261122-103113_j28448321` | 11 | 4.4 |
| `results:runs/exp_qwen_empty_a_modec_20261121-081013_j28252727` | 22 | 11.4 |
| `results:runs/exp_qwen_empty_b_guide_20261121-081016_j28252727` | 25 | 11.8 |
| `results:runs/exp_qwen_empty_c_wm_graph_v2_20261121-081018_j28252727` | 25 | 5.3 |
| `results:runs/exp_qwen_empty_cm_wm_prompt_v2_20261121-081019_j28252727` | 25 | 5.2 |
| `results:runs/exp_real_canary_replay38_20261127-203511_j28910915` | 10 | 2.3 |
| `results:runs/exp_wm_fake_check_c_wm_graph_20261121-034522` | 10 | 1.2 |
| `results:runs/exp_wm_fake_check_c_wm_graph_20261121-035537` | 10 | 1.2 |
| `results:runs/exp_wm_fake_check_c_wm_graph_20261121-042342` | 10 | 1.2 |
| `results:runs/t12h_bm25_r0_20261127-203554_j28910939` | 10 | 5.9 |
| `results:runs/t12h_bm25_r1_20261127-203554_j28910940` | 10 | 5.9 |
| `results:runs/t12h_bm25_r2_20261127-203536_j28910941` | 10 | 5.9 |
| `results:runs/t12h_g52_r0_20261127-203703_j28910915` | 11 | 6.4 |
| `results:runs/t12h_g52_r1_20261127-203518_j28910936` | 11 | 6.4 |
| `results:runs/t12h_g52_r2_20261127-203554_j28910938` | 11 | 6.4 |
| `results:runs/t12h_hippo_r0_20261130-202754_j28913637` | 10 | 2.6 |
| `results:runs/t12h_hippo_r1_20261130-205308_j28913637` | 5 | 1.2 |
| `results:runs/t12h_hippo_r1_20261130-230025_j29160431` | 10 | 2.6 |
| `results:runs/t12h_hippo_r2_20261130-232642_j29160431` | 8 | 2.2 |
| `results:runs/t12h_hippo_r2_20261201-004905_j29176485` | 10 | 1.4 |

### Only on Trillium (60 folders)

| Folder | Files | MB |
|---|---|---|
| `flotilla:router/router_b_lite` | 2 | 0.0 |
| `flotilla:router/router_b_modernbert` | 4 | 585.7 |
| `flotilla:runs/labeltest-gptoss_alone` | 7 | 0.3 |
| `flotilla:runs/labeltest-qwen_w4a16_alone` | 7 | 0.3 |
| `flotilla:runs/math500-phi-bf16` | 2 | 0.1 |
| `flotilla:runs/math500-phi-fp8-nvidia` | 2 | 0.1 |
| `flotilla:runs/math500-phi-fp8-ours` | 2 | 0.1 |
| `flotilla:runs/math500-phi-w4a16-amd` | 2 | 0.1 |
| `flotilla:runs/math500-phi-w4a16-ours` | 2 | 0.1 |
| `flotilla:runs/math500-qwen-bf16` | 2 | 0.1 |
| `flotilla:runs/math500-qwen-fp8-ours` | 2 | 0.1 |
| `flotilla:runs/math500-qwen-int4-redhat` | 2 | 0.1 |
| `flotilla:runs/partial_twins` | 12 | 2.0 |
| `flotilla:runs/router-labels-loop-gptoss` | 2 | 2.2 |
| `flotilla:runs/router-labels-loop-qwen` | 2 | 2.2 |
| `flotilla:runs/router-labels-v1-broken-phi` | 9 | 1.7 |
| `flotilla:runs/router-labels-v1-broken-qwen` | 2 | 1.1 |
| `flotilla:runs/smalltest-gptoss_alone-math` | 11 | 0.5 |
| `flotilla:runs/smalltest-gptoss_alone-ruler` | 11 | 0.4 |
| `flotilla:runs/smalltest-qwen_w4a16_alone-math.failed-034600` | 5 | 0.2 |
| `flotilla:runs/smoke-gptoss_alone-024137` | 5 | 0.1 |
| `flotilla:runs/smoke-gptoss_alone-025536` | 5 | 0.1 |
| `flotilla:runs/smoke-gptoss_alone-031358` | 5 | 0.1 |
| `flotilla:runs/smoke-gptoss_alone-031955` | 1 | 0.0 |
| `flotilla:runs/smoke-phi-fp8` | 2 | 0.0 |
| `flotilla:runs/smoke-qwen_w4a16_alone-024133` | 1 | 0.0 |
| `flotilla:runs/smoke-qwen_w4a16_alone-025531` | 5 | 0.1 |
| `results:real_run/a_16tok` | 5 | 0.9 |
| `results:real_run/a_256tok` | 5 | 0.6 |
| `results:real_run/b_16tok` | 5 | 0.6 |
| `results:real_run/b_256tok` | 5 | 0.6 |
| `results:real_run/bm25_16tok` | 5 | 2.3 |
| `results:real_run/bm25_256tok` | 5 | 2.4 |
| `results:real_run/c_16tok` | 5 | 0.6 |
| `results:real_run/c_256tok` | 5 | 0.6 |
| `results:real_run/configs` | 13 | 0.0 |
| `results:real_run/d_extend_16tok` | 5 | 0.9 |
| `results:real_run/d_extend_256tok` | 5 | 0.6 |
| `results:real_run/hipporag_16tok` | 5 | 0.1 |
| `results:real_run/hipporag_2048tok` | 5 | 0.1 |
| `results:real_run/hipporag_256tok` | 5 | 0.1 |
| `results:real_run/hipporag_index_build` | 2 | 0.4 |
| `results:runs/exp_passages4k_g35_r0_20261127-195856_j1429661` | 11 | 4.7 |
| `results:runs/exp_passages4k_g35_r1_20261127-200707_j1429662` | 11 | 4.7 |
| `results:runs/exp_passages4k_g35_r2_20261127-200728_j1429663` | 11 | 4.7 |
| `results:runs/exp_passages4k_g52_r0_20261127-200930_j1429664` | 11 | 7.6 |
| `results:runs/exp_passages4k_g52_r1_20261127-201011_j1429665` | 11 | 7.6 |
| `results:runs/exp_passages4k_g52_r2_20261127-201111_j1429666` | 11 | 7.6 |
| `results:runs/exp_passages8k_g52_r0_20261127-201213_j1429667` | 11 | 8.0 |
| `results:runs/exp_passages8k_g52_r1_20261127-201355_j1429668` | 11 | 8.0 |
| `results:runs/exp_passages8k_g52_r2_20261127-201508_j1429669` | 11 | 8.0 |
| `results:runs/exp_wm_fake_check_c_wm_graph_20261121-035035` | 10 | 1.2 |
| `results:runs/exp_wm_fake_check_c_wm_graph_20261121-040300` | 10 | 1.2 |
| `results:runs/exp_wm_fake_check_c_wm_graph_20261121-042642` | 10 | 1.2 |
| `results:runs/t12_bm25_r0_20261127-195348_j1429594` | 8 | 5.7 |
| `results:runs/t12_bm25_r1_20261127-195450_j1429595` | 8 | 5.6 |
| `results:runs/t12_bm25_r2_20261127-195408_j1429596` | 10 | 9.0 |
| `results:runs/t12_g52q_r0_20261127-195522_j1429593` | 6 | 1.3 |
| `results:runs/t12_hippo_r0_20261127-195724_j1429592` | 5 | 1.2 |
| `results:runs/t12_hippo_r0_20261127-204101_j1429882` | 5 | 1.6 |

### On both, different file counts

| Folder | Nibi | Trillium |
|---|---|---|
| `flotilla:forced_tools/items` | 2 | 1 |
| `flotilla:lme/devv2` | 1915 | 1893 |
| `flotilla:runs/labels-qwen_w4a16_alone` | 66 | 96 |
| `flotilla:runs/strategy-labels` | 132 | 473 |
| `flotilla:runs/strategy-pilot` | 36 | 40 |

Top-level sizes: Nibi `flotilla:hf` 361 GB and `quant` 61 GB; Trillium `flotilla:hf` 412 GB, `quant` 74 GB, `router` 8.6 GB.
