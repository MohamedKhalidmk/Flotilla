# Route sets on the 153 pilot questions (2026-12-05)

Grader 2, full answers. Oracle accuracy = any route in the set right. Oracle cost = mean GPU-seconds per question of the cheapest right route (cheapest route if none right). GPU-seconds = job GPU-s spread by wall time. Bootstrap: 1000 resamples over questions, seed 20261205, 95% percentile intervals. Made by `route_sets.py`; no model calls.

Oracle cost assumes a perfect router that runs only the chosen route, so adding a route never raises it; the best set of each size is therefore near the largest set, and the Pareto front (ties kept as the smallest set) is the useful view. Costs depend on server load on the day: run-03's deep is 6.1 GPU-s per question, the pilot's 10.5. In sameday, vote and vote_tools keep run-03's cost and verdicts.

Views: **run03** = run-03's six routes (another day) + the 4 forced routes from the pilot. **sameday** = the pilot's own fast, tools, deep, deep_tools (same day as the forced routes) + run-03's vote and vote_tools (never rerun) + the 4 forced routes.

## View: run03

Single routes:

| Route | Right of 153 | GPU-s per q |
|---|---|---|
| vote | 146 | 13.8 |
| forced_code | 142 | 18.2 |
| deep | 139 | 6.1 |
| forced_rules | 138 | 3.3 |
| deep_tools | 136 | 11.6 |
| vote_tools | 135 | 16.4 |
| fast | 133 | 2.4 |
| tools | 133 | 4.4 |
| self_check | 132 | 5.4 |
| forced_sympy | 129 | 2.7 |

Full 6-route set: 148 right, 2.0 GPU-s per q.

Best subset of each size (accuracy, ties by cost):

| Size | Routes | Right | Acc (95% CI) | GPU-s per q (95% CI) |
|---|---|---|---|---|
| 1 | vote | 146 | 0.954 (0.922-0.987) | 13.8 (11.6-16.1) |
| 2 | vote+forced_code | 150 | 0.980 (0.954-1.000) | 9.6 (7.3-12.1) |
| 3 | deep+forced_code+forced_rules | 151 | 0.987 (0.967-1.000) | 3.3 (2.5-4.3) |
| 4 | fast+deep+forced_code+forced_rules | 151 | 0.987 (0.967-1.000) | 2.4 (1.8-3.0) |
| 5 | fast+deep+deep_tools+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 2.1 (1.6-2.7) |
| 6 | fast+tools+deep+deep_tools+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 1.9 (1.5-2.3) |
| 7 | fast+tools+deep+deep_tools+forced_sympy+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 1.8 (1.4-2.2) |
| 8 | fast+tools+deep+deep_tools+vote+forced_sympy+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 1.8 (1.4-2.2) |
| 9 | fast+tools+deep+deep_tools+vote+vote_tools+forced_sympy+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 1.8 (1.4-2.2) |
| 10 | fast+tools+deep+deep_tools+vote+vote_tools+forced_code+forced_sympy+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 1.8 (1.4-2.2) |

Pareto front (no other set is at least as accurate and cheaper):

| Routes | Right | GPU-s per q |
|---|---|---|
| fast+tools+forced_sympy+forced_rules | 146 | 1.6 |
| fast+tools+deep+forced_sympy+forced_rules+self_check | 150 | 1.7 |
| fast+tools+deep+deep_tools+forced_sympy+forced_rules+self_check | 151 | 1.8 |

Swaps into the full 6-route set (forced route replaces a regular one):

| Forced | Replaces | Change in right | Change in acc (95% CI) | Change in GPU-s per q (95% CI) | Keeps acc, cheaper |
|---|---|---|---|---|---|
| forced_code | fast | +2 | +0.013 (+0.000 to +0.033) | +2.1 (+0.6 to +4.3) |  |
| forced_code | tools | +2 | +0.013 (+0.000 to +0.033) | +1.0 (+0.4 to +1.7) |  |
| forced_code | deep | +2 | +0.013 (+0.000 to +0.033) | +1.3 (+0.6 to +2.3) |  |
| forced_code | deep_tools | +2 | +0.013 (+0.000 to +0.033) | +0.4 (+0.0 to +1.0) |  |
| forced_code | vote | +2 | +0.013 (+0.000 to +0.033) | +0.4 (-0.0 to +0.9) |  |
| forced_code | vote_tools | +2 | +0.013 (+0.000 to +0.033) | +0.3 (-0.0 to +0.9) |  |
| forced_sympy | fast | +0 | +0.000 (-0.020 to +0.020) | +0.6 (+0.1 to +1.4) |  |
| forced_sympy | tools | +1 | +0.006 (+0.000 to +0.020) | +0.2 (-0.1 to +0.6) |  |
| forced_sympy | deep | +1 | +0.006 (+0.000 to +0.020) | +0.7 (+0.2 to +1.5) |  |
| forced_sympy | deep_tools | +0 | +0.000 (-0.020 to +0.020) | -0.2 (-0.5 to -0.1) | YES |
| forced_sympy | vote | +1 | +0.006 (+0.000 to +0.020) | -0.1 (-0.2 to -0.1) | YES |
| forced_sympy | vote_tools | +1 | +0.006 (+0.000 to +0.020) | -0.1 (-0.2 to -0.1) | YES |
| forced_rules | fast | +2 | +0.013 (+0.000 to +0.033) | +0.6 (+0.0 to +1.5) |  |
| forced_rules | tools | +2 | +0.013 (+0.000 to +0.033) | +0.1 (-0.2 to +0.4) |  |
| forced_rules | deep | +2 | +0.013 (+0.000 to +0.033) | +0.7 (+0.1 to +1.5) |  |
| forced_rules | deep_tools | +1 | +0.006 (-0.013 to +0.026) | -0.3 (-0.6 to +0.0) | YES |
| forced_rules | vote | +2 | +0.013 (+0.000 to +0.033) | -0.1 (-0.4 to +0.0) | YES |
| forced_rules | vote_tools | +2 | +0.013 (+0.000 to +0.033) | -0.1 (-0.4 to +0.0) | YES |
| self_check | fast | +1 | +0.006 (-0.013 to +0.026) | +0.8 (+0.2 to +1.7) |  |
| self_check | tools | +2 | +0.013 (+0.000 to +0.033) | +0.5 (+0.2 to +1.0) |  |
| self_check | deep | +2 | +0.013 (+0.000 to +0.033) | +0.9 (+0.3 to +1.8) |  |
| self_check | deep_tools | +1 | +0.006 (-0.013 to +0.033) | -0.1 (-0.4 to +0.3) | YES |
| self_check | vote | +2 | +0.013 (+0.000 to +0.033) | +0.1 (-0.1 to +0.3) |  |
| self_check | vote_tools | +2 | +0.013 (+0.000 to +0.033) | +0.1 (-0.1 to +0.3) |  |

Questions no regular route gets right, and the forced routes that do:

- gsm8k-train-2882: none (on the wrong-gold list)
- mmlupro-9344: forced_sympy, forced_rules (on the wrong-gold list)
- rlvrif-10312: forced_code, self_check
- rlvrif-5714: forced_code, forced_rules, self_check
- rlvrif-9124: none

McNemar (exact, single routes):

| Pair | Only first right | Only second right | p |
|---|---|---|---|
| forced_code_vs_deep | 9 | 6 | 0.6072 |
| forced_code_vs_deep_tools | 9 | 3 | 0.146 |

## View: sameday

Single routes:

| Route | Right of 153 | GPU-s per q |
|---|---|---|
| vote | 146 | 13.8 |
| forced_code | 142 | 18.2 |
| deep | 141 | 10.5 |
| deep_tools | 141 | 9.1 |
| forced_rules | 138 | 3.3 |
| vote_tools | 135 | 16.4 |
| self_check | 132 | 5.4 |
| tools | 131 | 7.4 |
| forced_sympy | 129 | 2.7 |
| fast | 124 | 5.5 |

Full 6-route set: 147 right, 3.6 GPU-s per q.

Best subset of each size (accuracy, ties by cost):

| Size | Routes | Right | Acc (95% CI) | GPU-s per q (95% CI) |
|---|---|---|---|---|
| 1 | vote | 146 | 0.954 (0.922-0.987) | 13.8 (11.6-16.1) |
| 2 | vote+forced_code | 150 | 0.980 (0.954-1.000) | 9.6 (7.3-12.1) |
| 3 | deep+forced_code+forced_rules | 151 | 0.987 (0.967-1.000) | 3.9 (2.9-5.0) |
| 4 | deep+deep_tools+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 2.9 (2.3-3.7) |
| 5 | deep+deep_tools+forced_sympy+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 2.7 (2.1-3.4) |
| 6 | deep+deep_tools+vote+forced_sympy+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 2.5 (2.0-3.2) |
| 7 | fast+deep+deep_tools+vote+forced_sympy+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 2.5 (1.9-3.1) |
| 8 | fast+tools+deep+deep_tools+vote+forced_sympy+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 2.4 (1.9-3.1) |
| 9 | fast+tools+deep+deep_tools+vote+vote_tools+forced_sympy+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 2.4 (1.9-3.0) |
| 10 | fast+tools+deep+deep_tools+vote+vote_tools+forced_code+forced_sympy+forced_rules+self_check | 151 | 0.987 (0.967-1.000) | 2.4 (1.8-3.0) |

Pareto front (no other set is at least as accurate and cheaper):

| Routes | Right | GPU-s per q |
|---|---|---|
| fast+forced_sympy+forced_rules+self_check | 144 | 2.2 |
| fast+tools+forced_sympy+forced_rules+self_check | 146 | 2.2 |
| fast+tools+vote_tools+forced_sympy+forced_rules+self_check | 147 | 2.4 |
| fast+tools+deep_tools+forced_code+forced_sympy+forced_rules+self_check | 149 | 2.4 |
| fast+tools+deep+deep_tools+vote+vote_tools+forced_code+forced_sympy+forced_rules+self_check | 151 | 2.4 |

Swaps into the full 6-route set (forced route replaces a regular one):

| Forced | Replaces | Change in right | Change in acc (95% CI) | Change in GPU-s per q (95% CI) | Keeps acc, cheaper |
|---|---|---|---|---|---|
| forced_code | fast | +3 | +0.020 (+0.000 to +0.046) | +1.9 (+0.6 to +3.9) |  |
| forced_code | tools | +3 | +0.020 (+0.000 to +0.046) | +1.5 (+0.3 to +3.4) |  |
| forced_code | deep | +3 | +0.020 (+0.000 to +0.046) | +1.8 (+0.5 to +3.8) |  |
| forced_code | deep_tools | +3 | +0.020 (+0.000 to +0.046) | +1.7 (+0.4 to +3.8) |  |
| forced_code | vote | +3 | +0.020 (+0.000 to +0.046) | +1.3 (+0.1 to +3.2) |  |
| forced_code | vote_tools | +3 | +0.020 (+0.000 to +0.046) | +1.2 (-0.0 to +3.2) |  |
| forced_sympy | fast | +1 | +0.006 (+0.000 to +0.020) | -0.3 (-0.8 to +0.1) | YES |
| forced_sympy | tools | +1 | +0.006 (+0.000 to +0.020) | -0.6 (-1.0 to -0.3) | YES |
| forced_sympy | deep | +1 | +0.006 (+0.000 to +0.020) | -0.2 (-0.7 to +0.4) | YES |
| forced_sympy | deep_tools | +0 | +0.000 (-0.020 to +0.020) | -0.3 (-0.9 to +0.4) | YES |
| forced_sympy | vote | +1 | +0.006 (+0.000 to +0.020) | -0.6 (-1.0 to -0.2) | YES |
| forced_sympy | vote_tools | +1 | +0.006 (+0.000 to +0.020) | -0.7 (-1.0 to -0.3) | YES |
| forced_rules | fast | +3 | +0.020 (+0.000 to +0.046) | -0.6 (-1.1 to -0.2) | YES |
| forced_rules | tools | +3 | +0.020 (+0.000 to +0.046) | -0.6 (-1.2 to -0.3) | YES |
| forced_rules | deep | +3 | +0.020 (+0.000 to +0.046) | -0.3 (-0.8 to +0.3) | YES |
| forced_rules | deep_tools | +2 | +0.013 (-0.013 to +0.039) | -0.5 (-1.2 to +0.3) | YES |
| forced_rules | vote | +3 | +0.020 (+0.000 to +0.046) | -0.6 (-1.1 to -0.2) | YES |
| forced_rules | vote_tools | +3 | +0.020 (+0.000 to +0.046) | -0.7 (-1.2 to -0.3) | YES |
| self_check | fast | +2 | +0.013 (+0.000 to +0.033) | +0.0 (-0.5 to +0.6) |  |
| self_check | tools | +2 | +0.013 (+0.000 to +0.033) | -0.1 (-0.7 to +0.6) | YES |
| self_check | deep | +2 | +0.013 (+0.000 to +0.033) | +0.1 (-0.4 to +0.6) |  |
| self_check | deep_tools | +1 | +0.006 (-0.013 to +0.033) | -0.0 (-0.7 to +0.8) | YES |
| self_check | vote | +2 | +0.013 (+0.000 to +0.033) | -0.2 (-0.7 to +0.3) | YES |
| self_check | vote_tools | +2 | +0.013 (+0.000 to +0.033) | -0.3 (-0.8 to +0.1) | YES |

Questions no regular route gets right, and the forced routes that do:

- gsm8k-train-2882: none (on the wrong-gold list)
- mmlupro-11952: forced_code, forced_rules
- mmlupro-9344: forced_sympy, forced_rules (on the wrong-gold list)
- rlvrif-10312: forced_code, self_check
- rlvrif-5714: forced_code, forced_rules, self_check
- rlvrif-9124: none

McNemar (exact, single routes):

| Pair | Only first right | Only second right | p |
|---|---|---|---|
| forced_code_vs_deep | 7 | 6 | 1.0 |
| forced_code_vs_deep_tools | 5 | 4 | 1.0 |

## API cost of the forced routes (pilot tokens, Wafer $0.06 in / $1.96 out per million)

| Route | 153 pilot | per question | forced500 (500) | the 347 not in the pilot |
|---|---|---|---|---|
| forced_code | $1.85 | $0.0121 | $6.03 | $4.19 |
| forced_sympy | $0.34 | $0.0022 | $1.12 | $0.78 |
| forced_rules | $0.37 | $0.0024 | $1.21 | $0.84 |
| self_check | $1.04 | $0.0068 | $3.4 | $2.36 |
