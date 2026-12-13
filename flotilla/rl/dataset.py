# Sources: deepscaler, apps, ai2-arc, sciq, rlvr-ifeval, gsm8k-platinum, aime-2024, matharena, gpqa, ifeval, mmlu-pro, humaneval, humanevalplus, math500 (docs/reference/REFERENCES.md)
"""A fresh question stream for live RL, never benchmark data (2026-12-12).

Sources (training splits only): math from DeepScaleR, code from APPS train (stdin/stdout problems), science
multiple choice from ARC-Challenge and SciQ train, instructions from RLVR-IFeval. Every candidate is deduplicated,
exactly and by near-duplicate (MinHash on normalized text, estimated Jaccard >= NEAR), against every benchmark we
report (GSM8K-Platinum, AIME 2024/2025 and all AIME years, MATH-500, GPQA-Diamond, IFEval, MMLU-Pro test,
HumanEval, HumanEval+, the LiveCodeBench test window) and against the 1,450 pool. Rows come out in the pool's format,
so the pool's graders (label_loop.grade through overlap_check.grade) grade them unchanged. GPQA text is only ever
held in memory for the dedupe; nothing from it is stored, and a row naming GPQA is refused.

    python -m flotilla.rl.dataset build --out $DIR/rl_stream_5000.parquet --report reports/rl/rl_stream_report.json
    python -m flotilla.rl.dataset pool-overlap --pool pool_1450.parquet --report reports/rl/pool_overlap.json
"""
import argparse
import os
import hashlib
import json
import random
import re
import unicodedata
from pathlib import Path

import numpy as np

NEAR = 0.8          # estimated Jaccard of 5-word shingles at or above which two texts are near-duplicates
SHINGLE = 5
PERM = 128          # MinHash permutations
BANDS = 32          # LSH bands of PERM // BANDS rows: a pair at Jaccard 0.8 is a candidate with p > 0.999
SEED = 20261212
TARGET_MIX = {"math": 1250, "code": 1250, "science_mc": 1250, "instruction": 1250}
LETTERS = "ABCDEFGHIJ"
_P = (1 << 31) - 1   # a, x < 2^31, so a * x + b fits in uint64


# ------------------------------------------------------------------ normalization and MinHash
def normalize(text: str) -> str:
    """Lower case, NFKC, LaTeX commands and punctuation to spaces, digits kept, spaces collapsed."""
    t = unicodedata.normalize("NFKC", str(text or "")).lower()
    t = re.sub(r"\\[a-z]+", " ", t)
    t = re.sub(r"[^0-9a-z]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def exact_key(text: str) -> str:
    return hashlib.sha1(normalize(text).encode()).hexdigest()


def shingles(text: str, k: int = SHINGLE) -> set[str]:
    w = normalize(text).split()
    if len(w) < k:
        return {" ".join(w)} if w else set()
    return {" ".join(w[i:i + k]) for i in range(len(w) - k + 1)}


class MinHasher:
    """MinHash over 5-word shingles with PERM universal hash functions (a*x + b mod 2^31-1), vectorized."""

    def __init__(self, perm: int = PERM, seed: int = SEED):
        rng = np.random.default_rng(seed)
        self.a = rng.integers(1, _P, perm, dtype=np.uint64)
        self.b = rng.integers(0, _P, perm, dtype=np.uint64)
        self.perm = perm

    def signature(self, text: str) -> np.ndarray:
        sh = shingles(text)
        if not sh:
            return np.full(self.perm, _P, np.uint64)
        x = np.array([int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "little") % _P
                      for s in sh], np.uint64)
        return ((self.a[:, None] * x[None, :] + self.b[:, None]) % np.uint64(_P)).min(axis=1)


def jaccard_est(s1: np.ndarray, s2: np.ndarray) -> float:
    return float(np.mean(s1 == s2))


class Index:
    """Exact keys and MinHash LSH over the target texts: which target set (and text index) a candidate copies."""

    def __init__(self, hasher: MinHasher | None = None, bands: int = BANDS):
        self.h = hasher or MinHasher()
        self.bands, self.rows = bands, self.h.perm // bands
        self.exact: dict[str, tuple[str, int]] = {}
        self.buckets: dict[tuple, list[int]] = {}
        self.sigs: list[np.ndarray] = []
        self.names: list[tuple[str, int]] = []

    def add(self, name: str, texts: list[str]) -> None:
        for j, t in enumerate(texts):
            self.exact.setdefault(exact_key(t), (name, j))
            sig = self.h.signature(t)
            k = len(self.sigs)
            self.sigs.append(sig)
            self.names.append((name, j))
            for b in range(self.bands):
                self.buckets.setdefault((b, sig[b * self.rows:(b + 1) * self.rows].tobytes()), []).append(k)

    def match(self, text: str, near: float = NEAR) -> dict | None:
        """{"set", "index", "kind": exact|near, "jaccard"} for the first target this text copies, else None."""
        e = self.exact.get(exact_key(text))
        if e:
            return {"set": e[0], "index": e[1], "kind": "exact", "jaccard": 1.0}
        sig = self.h.signature(text)
        seen = set()
        best = None
        for b in range(self.bands):
            for k in self.buckets.get((b, sig[b * self.rows:(b + 1) * self.rows].tobytes()), []):
                if k in seen:
                    continue
                seen.add(k)
                j = jaccard_est(sig, self.sigs[k])
                if j >= near and (best is None or j > best["jaccard"]):
                    best = {"set": self.names[k][0], "index": self.names[k][1], "kind": "near", "jaccard": j}
        return best


# ------------------------------------------------------------------ rows in the pool's format
def mc_question(stem: str, options: list[str]) -> str:
    """The pool's multiple-choice layout: the stem, a blank line, then 'A. option' lines."""
    return stem.strip() + "\n\n" + "\n".join(f"{LETTERS[i]}. {o}" for i, o in enumerate(options))


def row(id_: str, source: str, task_type: str, question: str, **kw) -> dict:
    r = {"id": id_, "question": question, "gold": None, "source": source, "task_type": task_type,
         "category": f"{source}/{task_type}", "options": None, "ground_truth": None, "public_tests": None}
    r.update(kw)
    return r


def from_deepscaler(ex: dict, i: int) -> dict | None:
    if not ex.get("answer") or not ex.get("problem"):
        return None
    return row(f"dsr-{i}", "deepscaler", "math", ex["problem"], gold=str(ex["answer"]).strip())


def _apps_tests(ex: dict, cap: int = 20) -> list[dict] | None:
    try:
        io = json.loads(ex.get("input_output") or "{}")
    except ValueError:          # bad JSON, or an integer past Python's 4,300-digit limit
        return None
    if io.get("fn_name") or not io.get("inputs"):
        return None             # call-based problems: our code grader runs stdin/stdout programs only
    tests = []
    for a, b in zip(io["inputs"], io["outputs"]):
        a = "\n".join(a) if isinstance(a, list) else a
        b = "\n".join(map(str, b)) if isinstance(b, list) else b
        if not isinstance(a, str) or not isinstance(b, str):
            return None
        tests.append({"input": a, "output": b, "testtype": "stdin"})
    return tests[:cap] or None


def from_apps(ex: dict) -> dict | None:
    tests = _apps_tests(ex)
    if not tests or not ex.get("question"):
        return None
    return row(f"apps-{ex.get('problem_id', ex.get('id'))}", "apps", "code", ex["question"], public_tests=json.dumps(tests[:3]),
               tests=json.dumps(tests), difficulty=ex.get("difficulty"))


def from_arc(ex: dict) -> dict | None:
    labels, texts = ex["choices"]["label"], ex["choices"]["text"]
    if ex["answerKey"] not in labels or len(texts) < 2:
        return None
    gold = LETTERS[labels.index(ex["answerKey"])]
    return row(f"arc-{ex['id']}", "arc_challenge", "science_mc", mc_question(ex["question"], texts), gold=gold,
               options=json.dumps(texts))


def from_sciq(ex: dict, i: int) -> dict:
    opts = [ex["correct_answer"], ex["distractor1"], ex["distractor2"], ex["distractor3"]]
    random.Random(f"{SEED}-sciq-{i}").shuffle(opts)
    return row(f"sciq-{i}", "sciq", "science_mc", mc_question(ex["question"], opts),
               gold=LETTERS[opts.index(ex["correct_answer"])], options=json.dumps(opts))


def from_rlvr_ifeval(ex: dict, i: int) -> dict | None:
    msgs = ex.get("messages") or []
    q = next((m["content"] for m in msgs if m.get("role") == "user"), None)
    gt = ex.get("ground_truth")
    if not q or not gt:
        return None
    return row(f"rlvrif-train-{i}", "rlvr_ifeval", "instruction", q,
               ground_truth=gt if isinstance(gt, str) else json.dumps(gt), constraint=ex.get("constraint"))


def refuse_gpqa(rows: list[dict]) -> None:
    bad = [r["id"] for r in rows if "gpqa" in (str(r["id"]) + str(r["source"])).lower()]
    if bad:
        raise ValueError(f"GPQA rows ({len(bad)}, e.g. {bad[:3]}): never in the stream")


# ------------------------------------------------------------------ dedupe and the mix
def dedupe(cands: list[dict], index: Index, near: float = NEAR) -> tuple[list[dict], dict]:
    """Drops candidates that copy a target (exact or near) and repeats within the candidates themselves. Returns the
    kept rows and {"dropped": {target set: n}, "self_duplicates": n, "examples": [...]}."""
    kept, rep = [], {"dropped": {}, "self_duplicates": 0, "examples": []}
    own = Index(index.h)
    for r in cands:
        m = index.match(r["question"], near)
        if m:
            rep["dropped"][m["set"]] = rep["dropped"].get(m["set"], 0) + 1
            if len(rep["examples"]) < 20:
                rep["examples"].append({"id": r["id"], **m})
            continue
        if own.match(r["question"], near):
            rep["self_duplicates"] += 1
            continue
        own.add("self", [r["question"]])
        kept.append(r)
    return kept, rep


def to_table(rows: list[dict]):
    """rows as a pyarrow table with every key any row has (from_pylist alone takes the first row's keys, which drops
    the code rows' tests and difficulty when the stream starts with another type)."""
    import pyarrow as pa
    keys = list(dict.fromkeys(k for r in rows for k in r))
    return pa.Table.from_pylist([{k: r.get(k) for k in keys} for r in rows])


def mix(by_type: dict[str, list[dict]], counts: dict[str, int] = TARGET_MIX, seed: int = SEED) -> list[dict]:
    """counts[t] rows of each type (fewer if a type has fewer), then shuffled across types: the stream order."""
    rng = random.Random(seed)
    out = []
    for t, n in counts.items():
        rows = list(by_type.get(t, []))
        rng.shuffle(rows)
        out += rows[:n]
    rng.shuffle(out)
    for k, r in enumerate(out):
        r["stream_pos"] = k
    return out


# ------------------------------------------------------------------ benchmark targets (downloads: only on a yes)
def benchmark_targets(pool: str | None = None, include_gpqa: bool = True, include_lcb: bool = False,
                      token: str | None = None) -> dict[str, list[str]]:
    """Every benchmark question text we report on, by set. GPQA-Diamond is gated: it needs the user's accepted
    access on HF, and its text only lives in this dict. The LiveCodeBench test window (2024-08 to 2025-05) is off by
    default: the code source, APPS (2021), predates it, and the LCB repo is 4.5 GB; include_lcb=True adds it."""
    from datasets import load_dataset
    t = {}
    t["gsm8k_platinum"] = [x["question"] for x in load_dataset("madrylab/gsm8k-platinum", "main", split="test")]
    t["gsm8k_test"] = [x["question"] for x in load_dataset("openai/gsm8k", "main", split="test")]
    t["math500"] = [x["problem"] for x in load_dataset("HuggingFaceH4/MATH-500", split="test")]
    t["aime_2024"] = [x["Problem"] for x in load_dataset("Maxwell-Jia/AIME_2024", split="train")]
    t["aime_2025"] = [x["problem"] for x in load_dataset("MathArena/aime_2025", split="train")]
    t["aime_1983_2024"] = [x["Question"] for x in load_dataset("di-zhang-fdu/AIME_1983_2024", split="train")]
    if include_gpqa:
        t["gpqa_diamond"] = gpqa_in_memory(token)
    t["ifeval"] = [x["prompt"] for x in load_dataset("google/IFEval", split="train")]
    t["mmlu_pro_test"] = [x["question"] for x in load_dataset("TIGER-Lab/MMLU-Pro", split="test")]
    t["humaneval"] = [x["prompt"] for x in load_dataset("openai/openai_humaneval", split="test")]
    t["humaneval_plus"] = [x["prompt"] for x in load_dataset("evalplus/humanevalplus", split="test")]
    if include_lcb:
        t["lcb_test_window"] = _lcb_window()
    if pool:
        import pyarrow.parquet as pq
        t["pool_1450"] = [r["question"] for r in pq.read_table(pool).to_pylist()]
    return t


def _lcb_window() -> list[str]:
    from datasets import load_dataset
    from flotilla.data.leakage import LCB_WINDOW
    lcb = load_dataset("livecodebench/code_generation_lite", split="test", version_tag="release_v5",
                       trust_remote_code=True)
    return [x["question_content"] for x in lcb if LCB_WINDOW[0] <= str(x["contest_date"])[:10] <= LCB_WINDOW[1]]


def gpqa_in_memory(token: str | None) -> list[str]:
    """GPQA-Diamond questions fetched straight into memory (gated: the user's token), never cached or written to
    disk: only for the dedupe, never stored or trained on."""
    import io
    import pandas as pd
    from huggingface_hub import hf_hub_url
    from huggingface_hub.utils import get_session
    r = get_session().get(hf_hub_url("Idavidrein/gpqa", "gpqa_diamond.csv", repo_type="dataset"),
                          headers={"Authorization": f"Bearer {token}"} if token else {}, timeout=120)
    r.raise_for_status()
    return pd.read_csv(io.BytesIO(r.content))["Question"].astype(str).tolist()


def candidates() -> dict[str, list[dict]]:
    """Every source's training-split rows in the pool format, before dedupe, by source."""
    from datasets import load_dataset
    c = {}
    c["deepscaler"] = [r for i, x in enumerate(load_dataset("agentica-org/DeepScaleR-Preview-Dataset", split="train"))
                       if (r := from_deepscaler(x, i))]
    from huggingface_hub import hf_hub_download   # datasets 5 dropped loading scripts: read APPS' train.jsonl
    with open(hf_hub_download("codeparrot/apps", "train.jsonl", repo_type="dataset")) as f:
        c["apps"] = [r for line in f if line.strip() and (r := from_apps(json.loads(line)))]
    c["arc_challenge"] = [r for x in load_dataset("allenai/ai2_arc", "ARC-Challenge", split="train")
                          if (r := from_arc(x))]
    c["sciq"] = [from_sciq(x, i) for i, x in enumerate(load_dataset("allenai/sciq", split="train"))]
    c["rlvr_ifeval"] = [r for i, x in enumerate(load_dataset("allenai/RLVR-IFeval", split="train"))
                        if (r := from_rlvr_ifeval(x, i))]
    return c


def build(cands: dict[str, list[dict]], targets: dict[str, list[str]], counts: dict[str, int] = TARGET_MIX,
          near: float = NEAR, seed: int = SEED) -> tuple[list[dict], dict]:
    """Dedupe every source against every target, then the shuffled mix. Returns (rows, report)."""
    idx = Index()
    for name, texts in targets.items():
        idx.add(name, texts)
    rep = {"targets": {k: len(v) for k, v in targets.items()}, "near_jaccard": near, "sources": {}}
    by_type: dict[str, list[dict]] = {}
    for src, rows in cands.items():
        rng = random.Random(f"{seed}-{src}")
        rows = list(rows)
        rng.shuffle(rows)
        kept, d = dedupe(rows, idx, near)
        rep["sources"][src] = {"candidates": len(rows), "kept": len(kept), **d}
        for r in kept:
            by_type.setdefault(r["task_type"], []).append(r)
    out = mix(by_type, counts, seed)
    refuse_gpqa(out)
    rep["stream"] = {"rows": len(out), "by_source": {}, "by_type": {}}
    for r in out:
        rep["stream"]["by_source"][r["source"]] = rep["stream"]["by_source"].get(r["source"], 0) + 1
        rep["stream"]["by_type"][r["task_type"]] = rep["stream"]["by_type"].get(r["task_type"], 0) + 1
    return out, rep


def pool_overlap(pool_rows: list[dict], targets: dict[str, list[str]], near: float = NEAR) -> dict:
    """How many pool questions copy each target set (exact or near). Read-only: the pool is not changed."""
    rep = {}
    for name, texts in targets.items():
        idx = Index()
        idx.add(name, texts)
        hits = []
        for r in pool_rows:
            m = idx.match(r["question"], near)
            if not m and r.get("task_type") == "science_mc":
                m = idx.match(r["question"].split("\n\nA. ")[0], near)   # stem only: MMLU-Pro stores options apart
            if m:
                hits.append({"id": r["id"], "source": r.get("source"), "kind": m["kind"],
                             "jaccard": round(m["jaccard"], 3)})
        by_src = {}
        for h in hits:
            by_src[h["source"]] = by_src.get(h["source"], 0) + 1
        rep[name] = {"pool_rows": len(pool_rows), "overlapping": len(hits), "by_source": by_src,
                     "exact": sum(h["kind"] == "exact" for h in hits), "ids": [h["id"] for h in hits]}
    return rep


def push_private(path: str, repo: str, token: str) -> None:
    """Uploads the stream to a private HF dataset (created private if missing). The token is used once, not stored."""
    import pyarrow.parquet as pq
    from huggingface_hub import HfApi
    refuse_gpqa(pq.read_table(path).to_pylist())
    api = HfApi(token=token)
    api.create_repo(repo, repo_type="dataset", private=True, exist_ok=True)
    if not api.repo_info(repo, repo_type="dataset").private:
        raise RuntimeError(f"{repo} is not private: not uploading")
    api.upload_file(path_or_fileobj=path, path_in_repo=Path(path).name, repo_id=repo, repo_type="dataset")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--out", required=True)
    b.add_argument("--report", required=True)
    b.add_argument("--pool", help="pool_1450.parquet: also dedupe against the pool")
    o = sub.add_parser("pool-overlap")
    o.add_argument("--pool", required=True)
    o.add_argument("--report", required=True)
    a = ap.parse_args()
    import pyarrow as pa
    import pyarrow.parquet as pq
    if a.cmd == "build":
        rows, rep = build(candidates(), benchmark_targets(a.pool, token=os.environ.get("HF_TOKEN")))
        pq.write_table(to_table(rows), a.out, compression="zstd")
    else:
        t = benchmark_targets(include_gpqa=False)
        rep = pool_overlap(pq.read_table(a.pool).to_pylist(), {k: t[k] for k in ("mmlu_pro_test", "ifeval")})
    Path(a.report).parent.mkdir(parents=True, exist_ok=True)
    Path(a.report).write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: v for k, v in rep.items() if k != "examples"}, indent=1)[:4000])


if __name__ == "__main__":
    main()
