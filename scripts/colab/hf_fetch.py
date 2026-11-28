"""Downloads Flotilla's private Hugging Face repos for Colab into one folder.

    python scripts/colab/hf_fetch.py --user mohamedkhaledmk7 --dest /content/hf [--model] [--only data pool bench routers]

The token comes from the HF_TOKEN environment variable (Colab: Secrets panel, name HF_TOKEN, read with
google.colab.userdata.get) or an interactive `hf auth login`; this script never writes it anywhere.
Repos (all private):
  <user>/flotilla-router-data   regraded run-03 labels (per_question, split, summary), full route answers, forced pilot
  <user>/flotilla-pool          the 1,450 pool questions with gold, the 500 forced-route subset ids, LiveCodeBench tests
  <user>/flotilla-benchmarks    GSM8K test, AIME 2026, GPQA-Diamond (formatted as flotilla/data/splits.py)
  <user>/flotilla-routers       F30 (ModernBERT success router) and F31 (bge-small + logistic regression)
  <user>/qwen3.8-27b-w4a16-flotilla   the W4A16 model (19 GB; only with --model, for a GPU runtime)
"""
import argparse
import os
from pathlib import Path

from huggingface_hub import snapshot_download

REPOS = {"data": ("flotilla-router-data", "dataset"), "pool": ("flotilla-pool", "dataset"),
         "bench": ("flotilla-benchmarks", "dataset"), "routers": ("flotilla-routers", "model"),
         "model": ("qwen3.8-27b-w4a16-flotilla", "model")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="mohamedkhaledmk7")
    ap.add_argument("--dest", default="/content/hf")
    ap.add_argument("--only", nargs="+", choices=list(REPOS), default=["data", "pool", "bench", "routers"])
    ap.add_argument("--model", action="store_true", help="also the 19 GB model")
    a = ap.parse_args()
    keys = list(a.only) + (["model"] if a.model and "model" not in a.only else [])
    for k in keys:
        name, kind = REPOS[k]
        p = snapshot_download(f"{a.user}/{name}", repo_type=kind, local_dir=str(Path(a.dest) / name),
                              token=os.environ.get("HF_TOKEN"))
        print(f"{k:8s} {a.user}/{name} -> {p}")


if __name__ == "__main__":
    main()
