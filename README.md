<p align="center">
  <img src="assets/flotilla.png" width="190" alt="Flotilla: a captain duck and two sailor ducklings">
</p>

<h1 align="center">Flotilla</h1>

<p align="center"><b>One small, quantized open model that picks how to think, per question.</b><br>
A compound system on a few H100s, measured on the same benchmarks and settings as published quantized results.</p>

<p align="center">
  <img src="https://img.shields.io/badge/protocol-v10-22344A?style=flat-square" alt="protocol v10">
  <img src="https://img.shields.io/badge/model-Qwen3.8--27B%204--bit-F2C230?style=flat-square" alt="model">
  <img src="https://img.shields.io/badge/serving-vLLM-22344A?style=flat-square" alt="vLLM">
  <img src="https://img.shields.io/badge/license-Apache--2.0-C8362E?style=flat-square" alt="license">
  <a href="https://huggingface.co/mohamedkhaledmk7/Flotilla-Qwen3.8-27B-W4A16"><img src="https://img.shields.io/badge/model%20card-Hugging%20Face-F2C230?style=flat-square" alt="model card on Hugging Face"></a>
</p>

---

Flotilla started as a crew of models. The tests cut it to one: Qwen3.8-27B at 4-bit beat the others, and routing
between models added almost nothing. Now the captain (a router) picks a **route** for each question instead: answer
fast, think long, use tools, or vote. **Chaining:** it can even chain two routes together for one question. Every rule for keeping or dropping a part
was written down **before** the scored run that decided it, so nothing is tuned on the test set.

**[Model card on Hugging Face](https://huggingface.co/mohamedkhaledmk7/Flotilla-Qwen3.8-27B-W4A16)**: the INT4 weights, the trained router, every result and how to run it.<br>
The same card is in this repo: [`MODEL_CARD.md`](MODEL_CARD.md).

## ⚓ At a glance

| | |
|---|---|
| **Model** | [Qwen3.8-27B, 4-bit](https://huggingface.co/mohamedkhaledmk7/Flotilla-Qwen3.8-27B-W4A16) (W4A16, ours), text and images |
| **Small-test mean** | [**0.877**](experiments/test-02-model-small-test/table.csv) over 11 benchmarks |
| **Routes** | Fast, Tools, Deep, Vote, and combinations |
| **Router** | Trained with reinforcement learning on real Qwen runs; first benchmark scores [below](#-research) |
| **Dropped** | Command A+ (rule 4.2), gpt-oss-20b (router gain under 1 point) |

## 🧭 How it works

<p align="center"><img src="docs/diagrams/pipeline.png" width="100%" alt="The router picks a first route, the verifier checks the answer, then the router keeps it or chains a second route"></p>

1. **Router.** Reads the question and picks the first route. Trained on questions where every route was tried.
2. **Routes.** Fast (thinking off), Deep (full thinking), Tools (`sympy`, Python, constraint checks), Vote (five
   samples, majority).
3. **Verifier.** Runs exact checks first and only asks an LLM when no exact check exists. If it rejects an answer,
   the route gets one retry and is told why.
4. **Router again.** Looks at how the run went, then keeps the answer or chains a second route. At most two routes run
   per question.

Every step is logged per question: tokens, GPU time, which route answered, and why.

## 🦆 Why one model

| Test | Question | Result | Decision |
|---|---|---|---|
| [01](experiments/test-01-quantization/README.md) | 4-bit or 8-bit? | Qwen 4-bit [0.984](experiments/test-01-quantization/table.csv), 8-bit [0.984](experiments/test-01-quantization/table.csv) on MATH-500 | Qwen runs 4-bit |
| [02](experiments/test-02-model-small-test/README.md) | Which models? | Qwen [0.877](experiments/test-02-model-small-test/table.csv), gpt-oss [0.772](experiments/test-02-model-small-test/table.csv) (9 text), Command A+ [0.773](experiments/test-02-model-small-test/table.csv) | Command A+ dropped: [−0.104, CI [−0.143, −0.065]](experiments/test-02-model-small-test/rule_4_2.csv) |
| [03](experiments/test-03-router-b-models/README.md) | Route between Qwen and gpt-oss? | Router [0.899](experiments/test-03-router-b-models/table.csv) vs Qwen alone [0.895](experiments/test-03-router-b-models/table.csv) on 476 held-out | gpt-oss dropped |

<p align="center"><img src="results/figures/test-02-model-small-test.png" width="88%" alt="Small-test accuracy for three models across 11 benchmarks"></p>

## 📊 Strategy router (test 04)

The same model, six routes, on 1,450 pool questions where every route answered every question, graded with the
fixed verifier and graders.

<p align="center"><img src="results/figures/test-04-strategy-router.png" width="92%" alt="Accuracy and GPU-seconds per question for six routes"></p>

| Route | Accuracy | Output tokens | GPU-s per question | Cheapest correct |
|---|---|---|---|---|
| Fast | [0.903](experiments/test-04-strategy-router/table.csv) | [2,047](experiments/test-04-strategy-router/table.csv) | [2.6](experiments/test-04-strategy-router/table.csv) | [1,310](experiments/test-04-strategy-router/table.csv) |
| Tools | [0.925](experiments/test-04-strategy-router/table.csv) | [1,969](experiments/test-04-strategy-router/table.csv) | [4.0](experiments/test-04-strategy-router/table.csv) | [75](experiments/test-04-strategy-router/table.csv) |
| Deep | [0.952](experiments/test-04-strategy-router/table.csv) | [4,791](experiments/test-04-strategy-router/table.csv) | [7.5](experiments/test-04-strategy-router/table.csv) | [42](experiments/test-04-strategy-router/table.csv) |
| Deep+Tools | [0.943](experiments/test-04-strategy-router/table.csv) | [5,278](experiments/test-04-strategy-router/table.csv) | [12.1](experiments/test-04-strategy-router/table.csv) | [5](experiments/test-04-strategy-router/table.csv) |
| Vote | [0.967](experiments/test-04-strategy-router/table.csv) | [20,373](experiments/test-04-strategy-router/table.csv) | [16.4](experiments/test-04-strategy-router/table.csv) | [0](experiments/test-04-strategy-router/table.csv) |
| Vote+Tools | [0.963](experiments/test-04-strategy-router/table.csv) | [21,541](experiments/test-04-strategy-router/table.csv) | [20.0](experiments/test-04-strategy-router/table.csv) | [1](experiments/test-04-strategy-router/table.csv) |

Vote is the best single route ([0.967](experiments/test-04-strategy-router/table.csv)), but Fast alone is right on [0.903](experiments/test-04-strategy-router/table.csv) at about an eighth of
Vote's GPU time, and some route is right on [98.8%](experiments/test-04-strategy-router/table.csv) of the questions. That is the room a router has, on accuracy
and on compute. Of the 17 questions no route gets right, 10 have a wrong or unanswerable gold
([always wrong](experiments/test-04-strategy-router/runs/run-03/audit/always_wrong.md)). Before the verifier and grader
fixes the same routes scored 0.825 to 0.899
([failure report](experiments/test-04-strategy-router/runs/run-02/audit/failure_report.md)).

## 🔬 Research

**The idea.** A small learned router, trained with reinforcement learning, teaches a frozen Qwen when and how to use its
tools and strategies. Qwen's weights never change; only the router learns. The training code is in
[`flotilla/rl/`](flotilla/rl/). This is ongoing work, with a paper planned.

An earlier version also had a memory route, from separate ongoing research. It is not part of this repo.

**Related work.** [ReTool](https://openreview.net/forum?id=tRk1nofSmz) (Feng et al., ICLR 2026) uses reinforcement
learning to train the model itself to use a code tool. Flotilla trains only the router, which is far cheaper and maybe
more accurate; that second part is not shown yet. The two sets of numbers are not directly comparable: the base model
and the AIME year are different.

**First scores.** Flotilla (Qwen with the router) against plain Qwen (one direct call, thinking on): same 4-bit model, same
single L40S GPU, same 32k-token cap on every model call. An answer from plain Qwen that hits the cap counts as wrong.

| Benchmark | System | Accuracy (95% CI) | Tokens per answer |
|---|---|---|---|
| AIME 2026 (30 questions, mean of 4 samples) | Flotilla | **97.5** (93.9 to 100) | 26,242 |
| | Plain Qwen | 79.2 (66.3 to 92.1) | **16,085** |
| GPQA-Diamond (198 questions, 1 sample) | Flotilla | 77.8 (71.5 to 83.0) | **5,378** |
| | Plain Qwen | **80.8** (74.8 to 85.7) | 12,646 |

Tokens are output tokens plus 0.18 × input tokens, over every call. On AIME 2026 Flotilla is 18.3 points ahead (95% CI
+5.3 to +31.4) but uses about 63% more tokens. On GPQA-Diamond it uses about 57% fewer tokens but lags by 3.0 points
(−8.8 to +2.7, not significant).

**Limits so far.**

- **Flotilla lags on GPQA-Diamond.** Always using Deep scores 84.3 there, 6.6 points more than the router (95% CI 1.5 to
  11.6, significant). The router sent 197 of 198 questions to Tools and escalated only 2 to a second route.
- AIME 2026 has only 30 questions, so its intervals are wide.
- It has only been trained and tested on Qwen3.8-27B. Whether it transfers to other models is untested.
- More experiments are planned.

## 📜 Decisions

| Rule | Question | Outcome |
|---|---|---|
| 4.1 | 4-bit or 8-bit? | 4-bit if within 1 point of 8-bit; **Qwen runs 4-bit** |
| 4.2 | Keep Command A+? | **Dropped.** CI of the difference is below 0, on 4× the GPUs |
| v10 | Keep gpt-oss? | **Dropped.** Router gain [+0.004](experiments/test-03-router-b-models/table.csv), under the 1-point bar |
| test 04 | Keep the strategy router? | Kept if within 1 point of the best fixed route at lower compute, or more than 1 point better |

The full rules, the leakage checks and the changelog are in [`docs/PROTOCOL.md`](docs/PROTOCOL.md).

## 🧪 Experiments

| Test | Question | Status | Decision |
|---|---|---|---|
| [01 · Quantization](experiments/test-01-quantization/README.md) | Does 4-bit lose accuracy? | done | Qwen runs 4-bit |
| [02 · Model small test](experiments/test-02-model-small-test/README.md) | Which models earn a place? | done | Command A+ dropped |
| [03 · Router B](experiments/test-03-router-b-models/README.md) | Does routing between models help? | done | gpt-oss dropped |
| [04 · Strategy router](experiments/test-04-strategy-router/README.md) | Does picking a route per question help? | running | pending |

Index and rules for adding a test: [`experiments/INDEX.md`](experiments/INDEX.md). Charts are drawn only from
[`results/tables/`](results/tables/) by [`docs/design/charts.py`](docs/design/charts.py), never from typed numbers.

## 🗺️ Status

- [x] Protocol frozen (v10)
- [x] Leakage checks
- [x] Model choice: Qwen alone (tests 01 to 03)
- [x] Route answers, six routes on 1,500 pool questions
- [x] Fix the verifier and instruction checker, regrade and rerun affected questions
- [x] Strategy router trained with reinforcement learning
- [x] First scores: AIME 2026 and GPQA-Diamond
- [ ] More benchmarks, and a fix for GPQA-Diamond

## 📁 What's where

| Path | What it holds |
|---|---|
| `flotilla/core/` | The system: routes, tools, vote, verifier, scoring, serving |
| `flotilla/rl/` | The router's reinforcement learning: question stream, live environment, policy, learner, final benchmark |
| `flotilla/routers/` | Route sets, labelling and the graders |
| `flotilla/data/`, `flotilla/research/`, `flotilla/legacy/` | Splits and leakage checks; analysis; the earlier routers of tests 02 and 03 |
| `configs/` | Model servers, system configs per route, data splits |
| `prompts/` | Every prompt, versioned (a change is a new file, never an edit) |
| `experiments/` | Numbered tests: README, config, runs, table, figure |
| `results/` | `tables/` (copies of every test table) and `figures/` (charts drawn from them) |
| `reports/` | Leakage checks and earlier result reports |
| `docs/` | `PROTOCOL.md` (rules), `PROMPTS.md`, `diagrams/`, `design/` (theme, chart script) |
| `scripts/` | Cluster setup and job scripts: `trillium/`, `nibi/`, `fir/`, and the Modal benchmark in `modal/` (replace `def-yourgroup` with your own account) |
| `service/` | The API: the trained router in front of one Qwen server |
| `notes/` | Model candidates considered at the start |
| `tests/` | Unit tests for the tools, the system loop and the RL router |
| `assets/` | Logo |

## License

Apache License 2.0, copyright 2026 Mohamed Khaled. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). Models and tools
downloaded at run time keep their own licenses. The trained router on Hugging Face is
[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), non-commercial use only.
