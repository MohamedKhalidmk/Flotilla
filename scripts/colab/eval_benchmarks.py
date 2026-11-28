"""Scores answers on the benchmark files of <user>/flotilla-benchmarks with Flotilla's graders (label_loop.grade:
math-verify / sympy for GSM8K and AIME, the option letter for GPQA-Diamond), after the grader sanity check.

    python scripts/colab/eval_benchmarks.py --bench /content/hf/flotilla-benchmarks/gsm8k_test.jsonl \
        --answers answers.jsonl [--out score.json]

answers.jsonl: one line per question, {"item_id", "answer", "finish_reason"?, "route"?, "gpu_seconds"?}. An answer whose
finish_reason is "length" (cut at the cap) is scored wrong, as CQL scores truncation; a question with no answer line
is wrong too. The output gives accuracy, counts and the ids of wrong answers (ids only, no question text).
"""
import argparse
import json
from collections import Counter


def score(bench: str, answers: str) -> dict:
    from flotilla.routers.label_loop import assert_grader_sane, grade
    assert_grader_sane()
    items = [json.loads(l) for l in open(bench)]
    ans = {}
    for l in open(answers):
        r = json.loads(l)
        ans[r["item_id"]] = r
    right, wrong, cut, missing, by_route = 0, [], 0, 0, Counter()
    for it in items:
        r = ans.get(it["item_id"])
        if r is None:
            missing += 1
            wrong.append(it["item_id"])
            continue
        if r.get("finish_reason") == "length":
            cut += 1
            wrong.append(it["item_id"])
            continue
        ok = grade({**it, "source": it["item_id"].split("/")[0]}, r.get("answer"))
        right += ok
        if not ok:
            wrong.append(it["item_id"])
        by_route[(r.get("route"), ok)] += 1
    n = len(items)
    gpu = [float(r["gpu_seconds"]) for r in ans.values() if r.get("gpu_seconds") is not None]
    return {"bench": bench, "n": n, "correct": right, "accuracy": round(right / n, 4) if n else None,
            "truncated_scored_wrong": cut, "missing": missing, "wrong_ids": wrong,
            "gpu_seconds_total": round(sum(gpu), 1) if gpu else None,
            "by_route": {f"{k[0]}:{'right' if k[1] else 'wrong'}": v for k, v in sorted(by_route.items(), key=str)}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", required=True)
    ap.add_argument("--answers", required=True)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    res = score(a.bench, a.answers)
    print(json.dumps({k: v for k, v in res.items() if k != "wrong_ids"}, indent=1))
    if a.out:
        with open(a.out, "w") as f:
            json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()
