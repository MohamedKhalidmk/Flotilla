"""Runs flotilla.rl.bench_test inside the Modal container (the route API venv), against the local vLLM and route API.
The HF token comes from the environment (the Modal secret) and is never printed."""
import argparse
import os
import sys

sys.path.insert(0, "/opt/flotilla")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--policy", required=True)
    ap.add_argument("--prior-usd", type=float, required=True)
    ap.add_argument("--stop-new-usd", type=float, required=True)
    ap.add_argument("--usd-per-hour", type=float, required=True)
    ap.add_argument("--samples", type=int, default=4)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--resume")
    a = ap.parse_args()
    import joblib
    from flotilla.rl import bench_test as bt
    from flotilla.rl import learner as lr
    from flotilla.routers.label_loop import assert_grader_sane
    assert_grader_sane()
    aime, gpqa = bt.aime_2026(), bt.gpqa_diamond(os.environ["HF_TOKEN"])
    assert len(aime) == 30 and len(gpqa) == 198, (len(aime), len(gpqa))
    print(f"driver: {len(aime)} AIME 2026, {len(gpqa)} GPQA-Diamond", flush=True)
    budget = bt.WallBudget(1e9, a.usd_per_hour, a.prior_usd)
    routes = joblib.load(a.policy)["policy"].routes
    env = bt.BenchEnv("http://127.0.0.1:8000", routes, budget, timeout_s=7200)
    s = bt.run_bench(aime + gpqa, a.policy, env, lr.Embedder(), a.out, a.stop_new_usd, concurrency=a.concurrency,
                     aime_samples=a.samples, rate=a.usd_per_hour, resume=a.resume)
    print(bt.table_md(s), flush=True)


if __name__ == "__main__":
    main()
