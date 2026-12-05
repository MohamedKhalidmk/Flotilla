# Wrong-gold review: recommendations (2026-12-05)

One line per question in this folder, plus three more judgment calls found in the 2026-12-05 grader sweep. Nothing is
applied until MK decides. "In pool" says whether the question is in the 1,450 router questions (only those change labels).

| Question | In pool | Gold | Model answer | Recommendation |
|---|---|---|---|---|
| gsm8k-train-1213 | no | 3 | -3 | Wrong gold: Lyssa got 3 fewer, so -3 answers the question as asked |
| gsm8k-train-1464 | yes | 868000 | 651000 (6 of 6) | Ambiguous ("three times more"): accept both |
| gsm8k-train-1512 | yes | 16 | 1280 (5 of 6) | Ambiguous ("for every customer ... 20% of customers"): accept both |
| gsm8k-train-2234 | yes | 63 | 88.2 (3 of 6) | Ambiguous ("2/5 of her money"): accept both |
| gsm8k-train-2338 | yes | 30 | 25 (6 of 6) | Wrong gold: 10 x 2 + 5 x 1 = 25; set gold 25 |
| gsm8k-train-2882 | yes | 4 | 0 (all 14) | Wrong gold: 3/8 + 5/8 uses the whole gallon; set gold 0 |
| gsm8k-train-3588 | yes | 30 | 10 (6 of 6) | Wrong gold: tripling 4 times gives 81 x 10 = 810; set gold 10 |
| gsm8k-train-4128 | no | 7 | 4.5 | Wrong gold: 6 x 45 min = 4.5 h; no drive back is in the question |
| gsm8k-train-4273 | no | 670 | 650 | Wrong gold: the counts add to 650 |
| gsm8k-train-4498 | no | 125 | 118 | Wrong gold: 143 - 25 = 118 before the 7 cm cut |
| gsm8k-train-5436 | yes | 55 | 50 (6 of 6) | Ambiguous (waits "between" 5 products: 4 or 5): accept both |
| gsm8k-train-5496 | no | 12 | 11 | Wrong gold: 10 - 3 + 20 - 18 + 2 = 11 |
| gsm8k-train-570 | no | 200 | 225 | Ambiguous (asks what they put in, gold takes the quarter out): accept both |
| gsm8k-train-5887 | no | 48 | 40 | Ambiguous ("four times more"): accept both |
| lcb-abc337_e | yes | tests | wrong on all 6 routes | Drop: interactive problem, fixed stdin tests cannot judge it |
| lcb-abc355_e | no | tests | wrong | Drop: interactive problem |
| mmlupro-2879 | yes | F | J (6 of 6) | Drop: the clover's energy is never given |
| mmlupro-3700 | yes | B | I (6 of 6) | Drop: no option is right (the k is missing; B has the wrong units) |
| mmlupro-9344 | yes | I | J (6 of 6) | Wrong gold: convex mirror, f = -0.25 in gives the image 0.247 in behind the surface, 0.025 in across: J |
| mmlupro-9752 | yes | A | H (5 of 6) | Wrong gold: rotation 959 degrees, 59 modulo 180: H (60) |
| math-train-precalculus-663 | yes | (-2/3, 2/3, 1/3) | (2/3, -2/3, -1/3) (6 of 6) | Accept both: the question asks for "a unit vector" orthogonal to both, and the negative is one |
| gsm8k-train-530 | yes | 18 | "6 cookies, 9 pieces of candy, and 3 brownies" (4 of 6) | Accept: the question asks how much of each dessert each person gets |
| gsm8k-train-7288 | yes | 100 | "No such square lake exists" (2 of 6) | Drop: the lake is 20 by 5 miles, not square |

If all are applied as recommended, run-03 labels change on the pool questions above (the counts are worked out once
you decide).
