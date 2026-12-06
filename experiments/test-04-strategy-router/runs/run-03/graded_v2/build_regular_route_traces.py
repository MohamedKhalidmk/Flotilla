"""Made 2026-12-05; pushed to HF flotilla-router-data commit 48a26f6. raw_fir.jsonl: per-trace sums read on Fir from pool_traces/<route>/*/trace.jsonl and runs/strategy-labels/<route>/*/trace.jsonl.
regular_route_traces.parquet: one row per (id, route) for run-03's six routes, grader 2, fields as
forced_pilot_answers plus extras from the raw Fir traces. Checks wall_seconds and tokens_out against router_table."""
import gzip, json, collections, sys
import pyarrow as pa, pyarrow.parquet as pq
RG = sys.argv[1]  # folder with v2/route_answers.jsonl.gz, v2/router_table.parquet (HF grader2/) and raw_fir.jsonl
R = [json.loads(l) for l in gzip.open(f"{RG}/v2/route_answers.jsonl.gz")]
raw = collections.defaultdict(list)
for l in open(f"{RG}/raw_fir.jsonl"):
    x = json.loads(l); raw[(x["id"], x["route"])].append(x)
rt = {r["id"]: r for r in pq.read_table(f"{RG}/v2/router_table.parquet").to_pylist()}
B = lambda v: str(v) == "True"
rows, bad = [], []
for a in R:
    m = [x for x in raw[(a["id"], a["route"])]
         if x["tokens_out"] == int(a["tokens_out"]) and x["wall_seconds"] == float(a["wall_seconds"])]
    assert m, a["id"]
    x = m[0]
    t = rt[a["id"]]
    if t[f"{a['route']}_output_tokens"] != int(a["tokens_out"]) or t[f"{a['route']}_wall_seconds"] != float(a["wall_seconds"]) \
            or t[f"{a['route']}_correct"] != B(a["correct"]):
        bad.append((a["id"], a["route"]))
    rows.append({"id": a["id"], "route": a["route"], "source": a["source"], "task_type": a["task_type"],
                 "tokens_in": int(a["tokens_in"]), "tokens_out": int(a["tokens_out"]), "model_calls": int(a["model_calls"]),
                 "calls": int(a["calls"]), "tool_calls": int(a["tool_calls"]), "hit_length": B(a["hit_length"]),
                 "wall_seconds": float(a["wall_seconds"]), "correct": B(a["correct"]), "correct_grader1": B(a["correct_grader1"]),
                 "verifier_verdict": a["verifier_verdict"], "error_stage": a["error_stage"],
                 "samples": x["samples"], "sample_latency_s": x["sample_latency_s"], "verifier_attempts": x["verifier_attempts"]})
assert not bad, bad[:5]
assert len(rows) == 8700 and len({(r["id"], r["route"]) for r in rows}) == 8700
assert "gpqa" not in json.dumps(rows).lower()
pq.write_table(pa.Table.from_pylist(rows), "regular_route_traces.parquet", compression="zstd")
by = collections.defaultdict(list)
for r in rows: by[r["route"]].append(r)
for k, v in by.items():
    n = len(v)
    print(k, n, "tokens_in/q", round(sum(r["tokens_in"] for r in v) / n), "tool_calls/q", round(sum(r["tool_calls"] for r in v) / n, 2),
          "model_calls/q", round(sum(r["model_calls"] for r in v) / n, 2), "verifier retries", sum(r["verifier_attempts"] > 1 for r in v),
          "hit_length", sum(r["hit_length"] for r in v))
print("router_table match: wall_seconds, tokens_out, correct on 8700/8700")
