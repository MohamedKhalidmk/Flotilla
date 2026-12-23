"""The final benchmark (2026-12-20): AIME 2026 (30 questions, 1 to 4 samples) and GPQA-Diamond (all 198),
each question answered by three policies with exploration off:
- s3: the live run's stage-3 final policy (w0025): the router's step 1, then its learned escalation;
- deep: always-deep (the Deep route, Flotilla's own code);
- plain: plain Qwen, one direct chat call (thinking on, no routing, no tools, no verifier), the answer read from its
  last \\boxed{} (a GPQA letter also from "Answer: X"); a cut answer (finish_reason length) is wrong.

As in flotilla.rl.final_test, a route runs once per (question, sample) and every policy that picks it reuses that run.
Nothing is learned. GPQA is eval only: its questions are read into memory from the gated CSV (never cached or written),
and no GPQA text, option or model output is written anywhere: the logs keep ids, routes, verdicts, tokens and seconds
(a GPQA answer is kept as its option letter only).

The spend is the container's wall time x its hourly price (GPU + CPU + memory) plus what was spent before it started;
no new question starts once it reaches stop_new_usd.
"""
import io
import json
import math
import random
import re
import threading
import time
from pathlib import Path

import numpy as np

from flotilla.rl import learner as lr
from flotilla.rl.env import TOKEN_W, Budget, LiveEnv, with_costs
from flotilla.rl.final_test import CachedEnv, mcnemar_p, wilson

SEED = 20261119            # flotilla/data/splits.py: GPQA's option order, fixed per record
PLAIN_MATH = "\n\nPlease reason step by step, and put your final answer within \\boxed{}."
PLAIN_MC = ("\n\nPlease reason step by step, then give the letter of the correct option within \\boxed{}, "
            "for example \\boxed{A}.")
LABEL = {"s3": "stage 3 (w0025)", "deep": "always-deep", "plain": "plain Qwen"}


class WallBudget(Budget):
    """Spend = prior_usd + wall hours since start x usd_per_hour (the container is billed while it runs)."""

    def __init__(self, limit_usd: float, usd_per_hour: float, prior_usd: float = 0.0):
        super().__init__(limit_usd, usd_per_hour)
        self.prior, self.t0 = prior_usd, time.time()

    @property
    def spent_usd(self) -> float:
        return self.prior + (time.time() - self.t0) / 3600 * self.rate


def aime_2026() -> list[dict]:
    from datasets import load_dataset
    return [{"id": f"aime2026/{ex['problem_idx']}", "bench": "aime2026", "task_type": "math",
             "question": ex["problem"], "gold": str(ex["answer"])}
            for ex in load_dataset("MathArena/aime_2026", split="train")]


def gpqa_diamond(token: str) -> list[dict]:
    """splits.gpqa's rows, read from the gated CSV into memory only."""
    import pandas as pd
    from huggingface_hub import hf_hub_url
    from huggingface_hub.utils import get_session
    r = get_session().get(hf_hub_url("Idavidrein/gpqa", "gpqa_diamond.csv", repo_type="dataset"),
                          headers={"Authorization": f"Bearer {token}"}, timeout=120)
    r.raise_for_status()
    out = []
    for ex in pd.read_csv(io.BytesIO(r.content)).to_dict("records"):
        rid = ex["Record ID"]
        opts = [str(ex["Correct Answer"]).strip()] + [str(ex[f"Incorrect Answer {k}"]).strip() for k in (1, 2, 3)]
        order = list(range(4))
        random.Random(f"{SEED}-{rid}").shuffle(order)
        shuffled = [opts[k] for k in order]
        task = str(ex["Question"]).strip() + "\n\n" + "\n".join(f"{chr(65 + k)}. {o}" for k, o in enumerate(shuffled))
        out.append({"id": f"gpqa/{rid}", "bench": "gpqa_diamond", "task_type": "science_mc", "question": task,
                    "gold": chr(65 + order.index(0))})
    return out


def last_boxed(text: str) -> str | None:
    i = text.rfind("\\boxed{")
    if i < 0:
        return None
    j, depth = i + len("\\boxed{"), 1
    for k in range(j, len(text)):
        depth += {"{": 1, "}": -1}.get(text[k], 0)
        if depth == 0:
            return text[j:k].strip()
    return None


def plain_answer(task_type: str, text: str) -> str | None:
    a = last_boxed(text or "")
    if task_type == "science_mc":
        m = re.search(r"\b([A-D])\b", a) if a else None
        if m:
            return m.group(1)
        ms = re.findall(r"Answer\s*[:：]\s*\(?([A-D])\)?", text or "")
        return ms[-1] if ms else None
    return a


class BenchEnv(LiveEnv):
    """LiveEnv plus the plain route (a direct vLLM call). A sample suffix "#k" in the id is a fresh run of the same
    question (the API sees the bare question)."""

    def __init__(self, *a, vllm_url: str = "http://127.0.0.1:8001/v1", served: str = "qwen_w4a16", **k):
        super().__init__(*a, **k)
        from openai import OpenAI
        self.client = OpenAI(base_url=vllm_url, api_key="none", timeout=self.timeout_s, max_retries=0)
        self.served = served

    def run(self, q: dict, route: str) -> dict:
        if route != "plain":
            return super().run(q, route)
        from flotilla.routers import label_loop
        t0 = time.time()
        r = self.client.chat.completions.create(
            model=self.served, max_tokens=32768, temperature=0.6,
            messages=[{"role": "user", "content": q["question"] + (PLAIN_MC if q["task_type"] == "science_mc"
                                                                    else PLAIN_MATH)}])
        cost = time.time() - t0
        ch = r.choices[0]
        cut = ch.finish_reason == "length"
        ans = None if cut else plain_answer(q["task_type"], ch.message.content or "")
        ok = label_loop.grade({"task_type": q["task_type"], "task": q["question"], "gold": q["gold"]}, ans)
        return with_costs({"correct": bool(ok), "cost_s": cost, "answer": ans, "hit_length": cut,
                           "tokens_in": r.usage.prompt_tokens, "tokens_out": r.usage.completion_tokens,
                           "model_calls": 1}, self.cost_unit, self.token_w)


def _mean_ci(x) -> tuple[float, float]:
    """95% normal CI, in points, of the mean over questions (each its mean over samples), clipped to 0-100."""
    m, se = 100 * float(np.mean(x)), 100 * float(np.std(x, ddof=1)) / math.sqrt(len(x))
    return max(0.0, m - 1.96 * se), min(100.0, m + 1.96 * se)


def scores(answers: list[dict], bench: str, rate: float) -> dict:
    """Per policy on one benchmark: accuracy (the mean over questions of each question's mean over its samples),
    paired gaps vs always-deep and vs plain Qwen (mean of per-question differences, 95% normal CI; McNemar's exact p
    with one sample), tokens and serial $ per answer. Only samples every question finished count (avg@k)."""
    rows = [a for a in answers if a["bench"] == bench]
    if not rows:
        return {}
    qids = sorted({a["qid"] for a in rows})
    samples = sorted({a["sample"] for a in rows})
    full = [s for s in samples if all(any(a["qid"] == q and a["sample"] == s and a["policy"] == p for a in rows)
                                      for q in qids for p in LABEL)]
    bad = {(a["qid"], a["sample"]) for a in rows if a.get("invalid")}
    use = [a for a in rows if a["sample"] in full]
    out = {"bench": bench, "n_questions": len(qids), "samples_used": len(full), "invalid_runs": len(bad), "rows": {}}
    per = {p: {q: [] for q in qids} for p in LABEL}
    for a in use:
        per[a["policy"]][a["qid"]].append(bool(a["correct"]) and (a["qid"], a["sample"]) not in bad)
    mean = {p: np.array([np.mean(per[p][q]) if per[p][q] else 0.0 for q in qids]) for p in LABEL}
    for p in LABEL:
        pr = [a for a in use if a["policy"] == p]
        acc = 100 * float(mean[p].mean()) if len(qids) else 0.0
        right = int(sum(bool(a["correct"]) for a in pr))
        r = {"label": LABEL[p], "accuracy": round(acc, 1), "right_answers": right, "answers": len(pr),
             "ci": [round(v, 1) for v in (wilson(right, len(pr)) if len(full) == 1 else _mean_ci(mean[p]))]
             if full else None,
             "tokens_per_q": round(float(np.mean([float(a["cost_tokens"] or 0) for a in pr])), 0) if pr else 0,
             "usd_per_q": round(float(np.mean([float(a["cost_s"] or 0) for a in pr])) / 3600 * rate, 4) if pr else 0,
             "cut": int(sum(bool(a.get("hit_length")) for a in pr))}
        for o in ("deep", "plain"):
            if o == p:
                continue
            d = 100 * (mean[p] - mean[o])
            se = d.std(ddof=1) / math.sqrt(len(d)) if len(d) > 1 else 0.0
            g = {"gap": round(float(d.mean()), 1), "ci": [round(float(d.mean() - 1.96 * se), 1),
                                                          round(float(d.mean() + 1.96 * se), 1)]}
            if len(full) == 1:
                b = int(sum(mean[p][i] > mean[o][i] for i in range(len(qids))))
                c = int(sum(mean[o][i] > mean[p][i] for i in range(len(qids))))
                g.update(only_this=b, only_other=c, mcnemar_p=round(mcnemar_p(b, c), 4))
            g["significant"] = bool(g["ci"][0] > 0 or g["ci"][1] < 0)
            r[f"vs_{o}"] = g
        if p == "s3":
            st = [a for a in pr]
            r["step1"] = {k: sum(a.get("step1") == k for a in st) for k in sorted({a.get("step1") for a in st} - {None})}
            r["escalated"] = sum(a.get("step2") not in (None, "stop") for a in st)
        out["rows"][p] = r
    return out


def run_bench(questions: list[dict], policy_path: str, env, embed, out_dir: str, stop_new_usd: float,
              concurrency: int = 8, aime_samples: int = 4, rate: float = 1.0, commit=None,
              resume: str | None = None) -> dict:
    """Order: 8 GPQA questions, AIME sample 1, the other GPQA questions, then AIME samples 2..aime_samples. Writes answers.jsonl, runs.jsonl,
    progress.json, summary.json and summary.md to out_dir. resume: an earlier job's answers.jsonl; its answers are
    kept and only the (question, sample) pairs missing from it run."""
    import joblib
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    blob = joblib.load(policy_path)
    l = lr.Learner(blob["policy"], CachedEnv.__new__(CachedEnv), [], embed, str(out / "unused"), window=1)
    l.state = {**blob["state"], "stage": 3}
    cenv = CachedEnv(env)
    l.env = cenv
    aime = [q for q in questions if q["bench"] == "aime2026"]
    gpqa = [q for q in questions if q["bench"] == "gpqa_diamond"]
    xs = dict(zip([q["id"] for q in questions], np.asarray(embed(questions))))
    # 8 GPQA questions first (they finish in minutes: an early check of the whole path), then AIME's first sample,
    # the rest of GPQA, then AIME's further samples one sample at a time
    jobs = ([(q, 1) for q in gpqa[:8]] + [(q, 1) for q in aime] + [(q, 1) for q in gpqa[8:]]
            + [(q, s) for s in range(2, aime_samples + 1) for q in aime])
    answers, lock, t_start = [], threading.Lock(), env.budget.spent_usd
    planned = len(jobs)
    if resume:
        assert Path(resume).resolve() != (out / "answers.jsonl").resolve(), "resume into a new out_dir"
        rows = [json.loads(x) for x in Path(resume).read_text().splitlines() if x.strip()]
        want = {(q["id"], s) for q, s in jobs}
        have = {}
        for r in rows:
            have.setdefault((r["qid"], r["sample"]), {})[r["policy"]] = r
        have = {k: v for k, v in have.items() if k in want and set(v) == set(LABEL)}
        answers = [r for v in have.values() for r in v.values()]
        jobs = [(q, s) for q, s in jobs if (q["id"], s) not in have]
        print(f"bench: resumed {len(have)} answered, {len(jobs)} to run", flush=True)

    def keep(q, rec):     # what a log may hold: no GPQA text or output, only its letter
        a = rec.get("answer") if q["bench"] == "aime2026" else rec.get("norm_answer", rec.get("answer"))
        if q["bench"] != "aime2026" and a is not None:
            a = str(a).strip().strip("()").upper()[:1] or None
        return a

    def one(job) -> list[dict]:
        q0, s = job
        q = {**q0, "id": q0["id"] + (f"#{s}" if s > 1 else "")}
        base = {"qid": q0["id"], "sample": s, "bench": q0["bench"], "task_type": q0["task_type"]}
        rows = []
        rd = cenv.run(q, "deep")
        rows.append({**base, "policy": "deep", "step1": "deep", "correct": bool(rd["correct"]),
                     "cost_tokens": rd.get("cost_tokens"), "cost_s": rd.get("cost_s"),
                     "hit_length": rd.get("hit_length"), "invalid": bool(rd.get("invalid"))})
        o = l.answer(q, [], x=xs[q0["id"]], obs=[], explore=False)
        rows.append({**base, "policy": "s3", **{f: o.get(f) for f in ("step1", "step1_correct", "step2",
                     "step2_correct", "step3", "final", "cost_tokens", "cost_s")},
                     "correct": bool(o["correct"]), "invalid": bool(o.get("invalid"))})
        rp_ = cenv.run(q, "plain")
        rows.append({**base, "policy": "plain", "step1": "plain", "correct": bool(rp_["correct"]),
                     "cost_tokens": rp_.get("cost_tokens"), "cost_s": rp_.get("cost_s"),
                     "hit_length": rp_.get("hit_length"), "invalid": bool(rp_.get("invalid") or rp_.get("failed"))})
        return rows

    def progress(halted=None):
        done = {(a["qid"], a["sample"]) for a in answers}
        (out / "progress.json").write_text(json.dumps({
            "t": time.time(), "spent_usd": round(env.budget.spent_usd, 3), "stop_new_usd": stop_new_usd,
            "done": len(done), "planned": planned, "runs": len(cenv.runs), "halted": halted,
            "by_bench": {b: len({d for d in done if d[0].startswith(b[:4])}) for b in ("aime2026", "gpqa_diamond")},
            "aime_by_sample": {s: sum(d[1] == s and d[0].startswith("aime") for d in done)
                               for s in range(1, aime_samples + 1)},
            "aime_samples_done": sorted({a["sample"] for a in answers if a["bench"] == "aime2026"})}, indent=1))
        if commit:
            commit()

    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
    todo, halted, last = list(jobs), None, 0.0
    with ThreadPoolExecutor(concurrency) as pool, open(out / "answers.jsonl", "w") as fa:
        for r in answers:
            fa.write(json.dumps(r, default=str) + "\n")
        fa.flush()
        futs = set()
        while True:
            while todo and len(futs) < concurrency and not halted:
                if env.budget.spent_usd >= stop_new_usd:
                    halted = f"spend ${env.budget.spent_usd:.2f} reached ${stop_new_usd:.2f}: no new question"
                    break
                futs.add(pool.submit(one, todo.pop(0)))
            if not futs:
                break
            fin, futs = wait(futs, timeout=60, return_when=FIRST_COMPLETED)
            for f in fin:
                try:
                    rows = f.result()
                except Exception as e:      # noqa: BLE001 - logged, the question is left out
                    print(f"bench: a question failed: {type(e).__name__}", flush=True)
                    continue
                with lock:
                    answers += rows
                    for r in rows:
                        fa.write(json.dumps(r, default=str) + "\n")
                    fa.flush()
            if time.time() - last > 120 or fin:
                last = time.time()
                progress(halted)
                print(f"bench: {len({(a['qid'], a['sample']) for a in answers})}/{planned} done, "
                      f"{len(cenv.runs)} runs, ${env.budget.spent_usd:.2f}", flush=True)
    qb = {q["id"]: q for q in questions}
    with open(out / "runs.jsonl", "w") as f:
        for (qid, route), rec in sorted(cenv.runs.items()):
            rec, q = rec or {}, qb[qid.split("#")[0]]
            f.write(json.dumps({"id": qid, "route": route, "answer": keep(q, rec),
                                **{k: rec.get(k) for k in ("correct", "cost_tokens", "cost_s", "tokens_in",
                                   "tokens_out", "hit_length", "failed", "invalid")}}, default=str) + "\n")
    s = {"halted": halted, "spend": {"start": round(t_start, 2), "end": round(env.budget.spent_usd, 2),
                                     "runs": len(cenv.runs)}, "usd_per_hour": rate,
         "aime2026": scores(answers, "aime2026", rate), "gpqa_diamond": scores(answers, "gpqa_diamond", rate)}
    (out / "summary.json").write_text(json.dumps(s, indent=1))
    (out / "summary.md").write_text(table_md(s))
    progress(halted)
    return s


def table_md(s: dict) -> str:
    L = ["| benchmark | policy | accuracy | vs always-deep (95% CI) | vs plain Qwen (95% CI) | tokens/q | $/q | cut |",
         "|---|---|---|---|---|---|---|---|"]
    for b in ("aime2026", "gpqa_diamond"):
        sc = s.get(b) or {}
        for p, r in (sc.get("rows") or {}).items():
            def g(k):
                v = r.get(k)
                return "-" if not v else (f"{v['gap']:+.1f} ({v['ci'][0]:+.1f}, {v['ci'][1]:+.1f})"
                                          + (f", {v['only_this']}/{v['only_other']}, p {v['mcnemar_p']}"
                                             if "mcnemar_p" in v else ""))
            L.append(f"| {b} (n {sc['n_questions']}, {sc['samples_used']} sample(s)) | {r['label']} | "
                     f"{r['accuracy']}" + (f" ({r['ci'][0]}-{r['ci'][1]})" if r.get("ci") else "")
                     + f" | {g('vs_deep')} | {g('vs_plain')} | {r['tokens_per_q']:,.0f} | {r['usd_per_q']:.4f} | "
                     f"{r['cut']} |")
    L += ["", f"Spend ${s['spend']['start']:.2f} -> ${s['spend']['end']:.2f}, {s['spend']['runs']} unique runs; "
              f"halted: {s['halted']}"]
    return "\n".join(L) + "\n"
