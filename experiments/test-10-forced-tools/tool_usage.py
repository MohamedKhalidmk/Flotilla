"""Tool calls per route: run-03's tools, deep_tools, vote_tools (the trace behind each label) and the forced pilot's
four routes. Read only, no model calls. Two steps:

1. On Fir (read only), one line per trace with its tool list (name, ok, input length, detail, via, timeout flag,
   output is None), from pool_traces/<route>/*/trace.jsonl, runs/strategy-labels/<route>/*/trace.jsonl and
   forced_tools/pilot/<route>/pool/trace.jsonl:  python3 tool_usage.py dump > tools_raw.jsonl   (run in /scratch/khaledmk/flotilla)
2. Here: python3 tool_usage.py count tools_raw.jsonl route_answers.jsonl.gz forced_pilot_answers.jsonl.gz
   (HF flotilla-router-data grader2/). A run-03 trace is the one whose tokens_out and wall_seconds equal the label's;
   a pilot trace is the only one for its id. Writes tool_usage.json.
"""
import collections
import glob
import gzip
import json
import sys

REG = ("tools", "deep_tools", "vote_tools")
FOR = ("forced_code", "forced_sympy", "forced_rules", "self_check")


def dump() -> None:
    for r in REG + FOR:
        files = ([f"forced_tools/pilot/{r}/pool/trace.jsonl"] if r in FOR else
                 sorted(set(glob.glob(f"pool_traces/{r}/*/trace.jsonl") + glob.glob(f"runs/strategy-labels/{r}/*/trace.jsonl"))))
        for p in files:
            for line in open(p):
                d = json.loads(line)
                S = [s for m in d["models"] for s in m["samples"]]
                T = [[t["name"], str(t["ok"]) == "True", len(str(t["input"])), t.get("detail") or "", t.get("via"),
                      "timeout" in str(t.get("detail") or t.get("output") or "")[:200].lower(), t["output"] is None]
                     for t in d["tools"]]
                print(json.dumps({"id": d["item_id"], "route": r, "file": p, "tokens_out": sum(s["tokens_out"] for s in S),
                                  "wall_seconds": d["wall_seconds"], "lat": round(sum(s["latency_s"] for s in S), 3), "tools": T}))


def count(raw_path: str, run03: str, pilot: str) -> dict:
    raw = collections.defaultdict(list)
    for line in open(raw_path):
        x = json.loads(line)
        raw[(x["id"], x["route"])].append(x)
    sel = {}
    for a in map(json.loads, gzip.open(run03)):
        if a["route"] in REG:
            c = [x for x in raw[(a["id"], a["route"])]
                 if x["tokens_out"] == int(a["tokens_out"]) and x["wall_seconds"] == float(a["wall_seconds"])]
            assert c and len(c[0]["tools"]) == int(a["tool_calls"]), (a["id"], a["route"])
            sel[(a["id"], a["route"])] = c[0]
    for a in map(json.loads, gzip.open(pilot)):
        if a["route"] in FOR:
            c = raw[(a["id"], a["route"])]
            assert len(c) == 1 and c[0]["wall_seconds"] == float(a["wall_seconds"])
            assert len(c[0]["tools"]) == int(float(a["tool_calls"]))
            sel[(a["id"], a["route"])] = c[0]
    res = {}
    for r in REG + FOR:
        xs = [v for (i, rr), v in sel.items() if rr == r]
        n = len(xs)
        cnt, fail, qs, chars, full = (collections.Counter() for _ in range(5))
        for x in xs:
            for t in x["tools"]:
                cnt[t[0]] += 1
                fail[t[0]] += not t[1]
                chars[t[0]] += t[2]
                full[t[0]] += t[2] < 500          # the trace keeps the first 500 characters of each input
            for s in {t[0] for t in x["tools"]}:
                qs[s] += 1
        res[r] = {"questions": n, "tool_calls": sum(cnt.values()), "per_q": round(sum(cnt.values()) / n, 2),
                  "failed": sum(fail.values()),
                  "by_tool": {k: {"calls": cnt[k], "per_q": round(cnt[k] / n, 2), "questions_using": qs[k],
                                  "failed": fail[k], "mean_input_chars": round(chars[k] / cnt[k]),
                                  "input_complete": full[k]} for k in sorted(cnt)}}
    return res


if __name__ == "__main__":
    if sys.argv[1] == "dump":
        dump()
    else:
        res = count(*sys.argv[2:5])
        json.dump(res, open("tool_usage.json", "w"), indent=1)
        print(json.dumps(res, indent=1))
