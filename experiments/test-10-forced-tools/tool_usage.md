# Tool usage and tool timing (2026-12-05, read only, no model calls)

Run-03's tool routes (the trace behind each of the 1,450 labels) and the forced pilot's four routes (153 questions).
Made by `tool_usage.py`; numbers in `tool_usage.json`. "Failed" is the tool's own `ok = false`: for python_exec an
exception, a non-zero exit or a timeout; for sympy an unparseable expression; for constraint_check a draft that breaks
a detected rule (the check worked; the answer failed it); `final_answer` is the model calling a tool that does not
exist. "Complete" counts inputs shorter than 500 characters: the trace keeps only the first 500 of each input.

| Route | Questions | Tool calls | Per question | Failed |
|---|---|---|---|---|
| tools | 1,450 | 2,984 | 2.06 | 242 |
| deep_tools | 1,450 | 3,361 | 2.32 | 261 |
| vote_tools | 1,450 | 16,275 | 11.22 | 1,440 |
| forced_code | 153 | 513 | 3.35 | 127 |
| forced_sympy | 153 | 521 | 3.41 | 64 |
| forced_rules | 153 | 499 | 3.26 | 158 |
| self_check | 153 | 167 | 1.09 | 10 |

| Route | Tool | Calls | Per question | Questions using it | Failed | Inputs complete |
|---|---|---|---|---|---|---|
| tools | python_exec | 1,813 | 1.25 | 1,186 | 178 | 1,055 |
| tools | constraint_check | 692 | 0.48 | 555 | 30 | 591 |
| tools | sympy | 476 | 0.33 | 443 | 31 | 450 |
| tools | final_answer (no such tool) | 3 | 0.00 | 3 | 3 | 3 |
| deep_tools | python_exec | 1,752 | 1.21 | 1,234 | 143 | 1,110 |
| deep_tools | sympy | 945 | 0.65 | 694 | 101 | 928 |
| deep_tools | constraint_check | 664 | 0.46 | 435 | 17 | 514 |
| vote_tools | python_exec | 8,515 | 5.87 | 1,352 | 776 | 5,475 |
| vote_tools | sympy | 4,584 | 3.16 | 968 | 578 | 4,514 |
| vote_tools | constraint_check | 3,175 | 2.19 | 945 | 85 | 2,570 |
| vote_tools | final_answer (no such tool) | 1 | 0.00 | 1 | 1 | 1 |
| forced_code | python_exec | 318 | 2.08 | 153 | 29 | 152 |
| forced_code | constraint_check | 187 | 1.22 | 51 | 98 | 148 |
| forced_code | sympy | 8 | 0.05 | 6 | 0 | 8 |
| forced_sympy | sympy | 271 | 1.77 | 153 | 21 | 269 |
| forced_sympy | python_exec | 169 | 1.10 | 117 | 13 | 110 |
| forced_sympy | constraint_check | 81 | 0.53 | 46 | 30 | 64 |
| forced_rules | constraint_check | 327 | 2.14 | 153 | 136 | 289 |
| forced_rules | python_exec | 132 | 0.86 | 97 | 15 | 75 |
| forced_rules | sympy | 39 | 0.25 | 35 | 6 | 39 |
| forced_rules | final_answer (no such tool) | 1 | 0.01 | 1 | 1 | 1 |
| self_check | python_exec (the check program) | 167 | 1.09 | 140 | 10 | 63 |

## Tool timing: what exists

- No per-tool time anywhere. Trace tool entries hold name, input (first 500 characters), output (first 500), ok,
  detail (pilot only) and via; `call_log` holds per-call tokens out, finish reason and text sizes, no time.
  `flotilla/core/tools.py` and `system.py` time nothing per tool.
- vLLM server logs: start-up lines and about a dozen aggregate "Avg prompt throughput" lines per job (every 10 s,
  whole server); no request ids, no per-request times. Slurm logs (`logs/st4-*.out`): job start and end time stamps and
  one line per question (answer, calls, tokens), no times. `logs/gpu-mem-*.csv`: memory samples only.
- What there is: `wall_seconds` per question and `latency_s` per sample. For one-sample routes the sample spans the
  whole tool loop (model calls and tool runs together): tools' samples cover 95% of wall, deep_tools' 99.5%; the rest
  is the verifier and its retry. Model time and tool time cannot be split from the logs. For self_check the check
  program runs after its sample closes, so wall minus sample time holds it, mixed with the verifier.
- Tools ran inside the async loop without a thread (`system._run_tool`), so at a job's concurrency a slow tool stalls
  every question in the process; wall_seconds also carries other questions' waits.

## CPU replay of the saved tool inputs (not run)

- Feasible for complete inputs only: python_exec 8,040 of 12,866 calls in these seven routes (62%; 48% for
  forced_code, 38% for self_check), sympy 98%, constraint_check 83% (it also needs the question text, in the pool).
  Longer inputs were cut at 500 characters and cannot be run.
- Time: python_exec starts `python -I` in a subprocess: 0.019 s per tiny call measured on the Fir login node, 0.026 s
  on this Mac. All 12,866 python_exec calls at 0.02 to 0.1 s are 4 to 21 minutes on one core, sympy (6,323 calls,
  math_verify) and constraint_check (5,126) a few minutes more; under 30 minutes serial, a few minutes on 8 cores.
- It would miss: the cut inputs (the longest, likely slowest programs); the run-time machine and its load (64
  questions per process, tools blocking the loop); the 10 s timeout path (6 python_exec timeouts recorded in all Fir
  traces); stdin; constraint_check v2's rule-listing model call in the forced routes (model time, not CPU).
- Expected answer, before measuring: tool CPU time is small. At about 0.02 to 0.1 s per call, tools' 2.06 calls are
  0.04 to 0.2 s of a 70.8 s mean wall (under 0.3%). What tokens out miss is more likely the input tokens (tools reads
  5,009 per question against deep's 405), the number of model calls (3.1 against 1.04) and queueing, which
  `regular_route_traces.parquet` now holds (except queueing).
