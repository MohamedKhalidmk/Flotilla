# Starting policy in two cost units (2026-12-12, offline, no GPU)

This compares the starting policy fit with cost in H100 seconds against the same policy fit with cost in tokens. Both run on the 1,450 saved runs with 5-fold CV (flotilla.rl.sensitivity: folds seed 20261212, ensemble seed 0). Every question is predicted by a model that did not see it, and real verdicts score every decision.

- **H100 seconds policy**: the cost is cost_s, lam = 3e-4 per second.
- **Tokens policy**: the cost is cost_tokens = tokens_out + 0.18 * tokens_in per run, lam = 1.1e-5 per token.

What the cost columns mean:
- **mean H100 s** is the saved cost_s: run-03 H100 wall seconds for fast, tools, deep and vote, and TabPFN-predicted H100 seconds for forced_code, forced_rules and self_check.
- **mean H100-equiv s** is 0.01783 * cost_tokens + 14.29 per run (the run-03 fit).
- **mean tokens** is cost_tokens.

Chain costs add deep and, when the chain escalates, vote.

## Side by side (n = 1,450)

| | H100 seconds policy | tokens policy |
|---|---|---|
| single pick: accuracy | 93.45% | 93.10% |
| single pick: mean H100 s | 124.8 | 142.1 |
| single pick: mean H100-equiv s | 112.7 | 108.1 |
| single pick: mean tokens | 5,518 | 5,260 |
| deep -> vote chain (gain rule): accuracy | 94.34% | 94.34% |
| deep -> vote chain: escalations | 86 (5.9%) | 71 (4.9%) |
| deep -> vote chain: mean H100 s | 173.8 | 165.5 |
| deep -> vote chain: mean H100-equiv s | 179.9 | 162.3 |
| deep -> vote chain: mean tokens | 9,239 | 8,263 |

Each policy wins on its own unit. The seconds policy is cheaper in H100 s on the single pick, and the token policy is cheaper in tokens and in H100-equivalent seconds.

The stage-2 first-window threshold rule (escalate when P(right) < 0.7) does not use cost, so it is the same in both units: 94.34% accuracy, 49 escalations (3.4%), 147.7 H100 s, 147.9 H100-equivalent s, 7,469 tokens.

## Pick shares, single pick (% of 1,450)

| route | H100 seconds | tokens |
|---|---|---|
| fast | 1.0 | 1.4 |
| tools | 0.3 | 0.7 |
| deep | 70.0 | 69.6 |
| vote | 3.8 | 7.4 |
| forced_code | 21.9 | 17.3 |
| forced_rules | 2.6 | 3.1 |
| self_check | 0.3 | 0.6 |

## Where the picks disagree

The two policies pick different routes on 207 of 1,450 questions (14.3%). On those questions:

| | right | mean H100 s | mean H100-equiv s | mean tokens |
|---|---|---|---|---|
| H100 seconds policy | 194 (93.7%) | 137.1 | 127.5 | 6,352 |
| tokens policy | 189 (91.3%) | 257.8 | 95.3 | 4,545 |

By task type. Each pair reads "H100 seconds policy's pick -> tokens policy's pick", with its count; each cost cell gives mean H100 s / H100-equiv s / tokens.

| task type (n) | disagree | right (seconds / tokens) | costs, seconds policy | costs, tokens policy | pairs |
|---|---|---|---|---|---|
| math (898) | 129 | 124 / 124 | 74.2 / 68.7 / 3,052 | 311.7 / 80.4 / 3,709 | deep -> vote 46, forced_code -> deep 34, forced_code -> vote 27, deep -> forced_code 12, forced_rules -> vote 3, forced_rules -> deep 2, forced_code -> self_check 2, forced_code -> tools 1, fast -> vote 1, forced_code -> forced_rules 1 |
| science_mc (237) | 36 | 34 / 32 | 131.5 / 227.0 / 11,930 | 68.6 / 70.0 / 3,125 | vote -> deep 18, vote -> forced_code 6, forced_code -> deep 4, forced_code -> vote 1, deep -> forced_code 1, vote -> fast 1, vote -> forced_rules 1, deep -> tools 1, forced_code -> fast 1, deep -> vote 1, deep -> self_check 1 |
| instruction (236) | 25 | 21 / 19 | 430.4 / 268.2 / 14,242 | 336.7 / 194.6 / 10,111 | vote -> deep 8, deep -> vote 6, deep -> forced_rules 6, forced_code -> deep 2, vote -> forced_rules 1, forced_code -> vote 1, forced_rules -> vote 1 |
| code (79) | 17 | 15 / 14 | 194.9 / 156.4 / 7,972 | 134.3 / 116.2 / 5,716 | forced_code -> tools 4, forced_code -> deep 4, deep -> fast 3, forced_code -> forced_rules 3, tools -> forced_rules 1, deep -> forced_code 1, forced_code -> fast 1 |

Escalations (deep -> vote, gain rule) differ on 37 questions. The seconds policy alone escalates on 26 of them: instruction 13, science_mc 7, math 3, code 3. The tokens policy alone escalates on 11: instruction 7, math 4.

## Reading

Most disagreements are on math, where the token policy moves picks from deep and forced_code to vote. Vote is relatively cheaper in tokens (4.3x deep) than in run-03 H100 wall seconds (5.1x). Its parallel samples slowed one another on run-03, so its wall seconds run high relative to its tokens. On math the two policies get the same number right (124 of 129), and the token policy spends 4.2x the H100 seconds on those questions (311.7 against 74.2).

On science_mc, instruction and code the token policy moves away from vote and is cheaper in every unit, but gets 2 fewer right in each.

The deep -> vote chain has the same accuracy in both units. It is cheaper under the token policy in all three cost columns.
