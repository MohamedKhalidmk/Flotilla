"""Regrade run-03 (6 routes x 1,450) and the forced-route pilot (8 routes x 153) with label_loop.grade after the
2026-12-05 math format fixes, from the full stored answers. Code verdicts are kept (the code grader did not change and
its tests are not in this repo). Usage, from the repo root in the full test env (math_verify, langdetect):

    python experiments/test-04-strategy-router/regrade_grader2.py POOL.jsonl ROUTE_ANSWERS.jsonl.gz \
        FORCED_PILOT_ANSWERS.jsonl.gz PER_QUESTION_V1.jsonl OUT_DIR

Writes OUT_DIR/per_question.jsonl (correct and label regraded; correct_grader1 and label_grader1 keep the old ones),
route_answers.jsonl.gz, forced_pilot_answers.jsonl.gz (correct_grader1 kept) and flips.jsonl."""
import gzip
import json
import sys
from pathlib import Path

from flotilla.routers.label_loop import assert_grader_sane, grade

ORDER = ["fast", "tools", "deep", "deep_tools", "vote", "vote_tools"]


def item(p: dict) -> dict:
    gt = p.get("ground_truth")
    gt = json.loads(gt) if isinstance(gt, str) and gt else gt
    return {"task_type": p["task_type"], "task": p["task"], "gold": p["gold"], "ground_truth": gt}


def regrade(rows: list[dict], pool: dict) -> list[dict]:
    for r in rows:
        p = pool[r["id"]]
        old = str(r["correct"]) == "True"
        a = None if r["final_answer"] in (None, "None") else r["final_answer"]
        r["correct_grader1"] = old
        r["correct"] = old if p["task_type"] == "code" else bool(grade(item(p), a))
    return rows


def main(pool_p, ra_p, fp_p, pq_p, out) -> None:
    assert_grader_sane()
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    pool = {j["id"]: j for j in map(json.loads, open(pool_p))}
    for src, name in ((ra_p, "route_answers.jsonl.gz"), (fp_p, "forced_pilot_answers.jsonl.gz")):
        rows = regrade([json.loads(l) for l in gzip.open(src)], pool)
        with gzip.open(out / name, "wt") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)
        if name.startswith("route"):
            new = {(r["id"], r["route"]): r for r in rows}
    flips = []
    with open(out / "per_question.jsonl", "w") as f:
        for q in map(json.loads, open(pq_p)):
            for rt in ORDER:
                n = new[(q["id"], rt)]["correct"]
                if n != q[rt]["correct"]:
                    flips.append({"id": q["id"], "route": rt, "task_type": q["task_type"], "before": q[rt]["correct"],
                                  "after": n, "answer": new[(q["id"], rt)]["final_answer"]})
                q[rt]["correct_grader1"], q[rt]["correct"] = q[rt]["correct"], n
            q["label_grader1"] = q["label"]
            q["label"] = next((rt for rt in ORDER if q[rt]["correct"]), "none")
            f.write(json.dumps(q) + "\n")
    with open(out / "flips.jsonl", "w") as f:
        f.writelines(json.dumps(x) + "\n" for x in flips)
    print(len(flips), "flips")


if __name__ == "__main__":
    main(*sys.argv[1:6])
