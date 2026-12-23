"""flotilla/rl: the training stream builder, the chain policy, the learner loop (dry run on a fake env), the metrics
server and the monitor page."""
import json
import sys
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "colab"))
import overlap_check as oc  # noqa: E402

from flotilla.rl import dataset as ds  # noqa: E402
from flotilla.rl import learner as lr  # noqa: E402
from flotilla.rl import metrics  # noqa: E402
from flotilla.rl.env import Budget, ReplayEnv  # noqa: E402
from flotilla.rl.policy import Ensemble, Policy, signal_vector  # noqa: E402

ROUTES = ["fast", "tools", "deep", "vote", "forced_code", "forced_rules", "self_check"]


def test_dedupe_drops_exact_and_near_copies_of_benchmarks_and_itself():
    """Checks the MinHash dedupe: an exact copy (case and punctuation changed) and a near copy (one word changed in a long question) of a benchmark question are dropped and attributed to their set, a repeat within the candidates is dropped, an unrelated question is kept.
    Guards against: benchmark questions leaking into the live RL stream through reformatting."""
    bench = ("A train leaves the station at 3 pm travelling at 60 miles per hour towards a city that is 240 miles "
             "away, and a second train leaves the city at 4 pm travelling at 80 miles per hour; when do they meet?")
    idx = ds.Index()
    idx.add("gsm8k_platinum", [bench])
    idx.add("ifeval", ["Write a poem about the sea in all lowercase letters."])
    near = bench.replace("second train", "second express train")
    cands = [ds.row("a", "deepscaler", "math", bench.upper().replace(",", " ;")),
             ds.row("b", "deepscaler", "math", near),
             ds.row("c", "deepscaler", "math", "Find the number of positive divisors of 2024 that are perfect squares."),
             ds.row("d", "deepscaler", "math", "Find the number of positive divisors of 2024 that are perfect squares!")]
    kept, rep = ds.dedupe(cands, idx)
    assert [r["id"] for r in kept] == ["c"]
    assert rep["dropped"] == {"gsm8k_platinum": 2} and rep["self_duplicates"] == 1
    assert ds.jaccard_est(ds.MinHasher().signature(bench), ds.MinHasher().signature(near)) >= ds.NEAR


def test_source_rows_are_in_the_pool_format_and_grade_with_the_pool_graders():
    """Checks the source adapters: APPS stdin tests converted and call-based problems skipped, ARC and SciQ as lettered multiple choice with the right gold letter, RLVR-IFeval with its ground truth, math with its answer; each graded right and wrong by overlap_check.grade.
    Guards against: stream questions the pool's graders cannot grade, or grade wrongly."""
    apps = ds.from_apps({"problem_id": 7, "question": "Read n and print 2n.",
                         "input_output": json.dumps({"inputs": ["3\n", "5\n"], "outputs": ["6\n", "10\n"]})})
    assert ds.from_apps({"problem_id": 8, "question": "q", "input_output": json.dumps(
        {"fn_name": "f", "inputs": [[1]], "outputs": [2]})}) is None
    tests = {apps["id"]: json.loads(apps["tests"])}
    assert oc.grade(apps, "n = int(input())\nprint(2 * n)", tests) and not oc.grade(apps, "print(0)", tests)
    arc = ds.from_arc({"id": "x1", "question": "Which is a mammal?", "answerKey": "3",
                       "choices": {"label": ["1", "2", "3"], "text": ["shark", "trout", "whale"]}})
    assert arc["gold"] == "C" and "\n\nA. shark\nB. trout\nC. whale" in arc["question"]
    assert oc.grade(arc, "C") and not oc.grade(arc, "A")
    sq = ds.from_sciq({"question": "What gas do plants take in?", "correct_answer": "carbon dioxide",
                       "distractor1": "oxygen", "distractor2": "helium", "distractor3": "neon"}, 0)
    assert json.loads(sq["options"])[ds.LETTERS.index(sq["gold"])] == "carbon dioxide" and oc.grade(sq, sq["gold"])
    m = ds.from_deepscaler({"problem": "What is 1/2 + 1/4?", "answer": "\\frac{3}{4}"}, 0)
    assert oc.grade(m, "0.75") and not oc.grade(m, "1/2")
    ins = ds.from_rlvr_ifeval({"messages": [{"role": "user", "content": "Say hi in lowercase only."}],
                               "ground_truth": json.dumps({"func_name": "validate_lowercase"})}, 0)
    row = {**ins, "ground_truth": json.loads(ins["ground_truth"])}
    assert oc.grade(row, "hi there") and not oc.grade(row, "Hi There")


def test_build_mix_is_shuffled_across_types_and_refuses_gpqa():
    """Checks build: per-source dedupe report, the requested count per task type, a stream position on every row, types interleaved, and a GPQA row refused.
    Guards against: a stream ordered by type (stages would see one type at a time) or GPQA text in the stream."""
    cands = {"deepscaler": [ds.row(f"m{i}", "deepscaler", "math", f"Compute {i} plus {i * 7} times {i + 3} now.")
                            for i in range(30)],
             "sciq": [ds.row(f"s{i}", "sciq", "science_mc", f"Which organ number {i} pumps blood {i * 3} ways?")
                      for i in range(30)]}
    rows, rep = ds.build(cands, {"gsm8k_platinum": ["Compute 1 plus 7 times 4 now."]},
                         counts={"math": 10, "science_mc": 10})
    assert rep["sources"]["deepscaler"]["dropped"] == {"gsm8k_platinum": 1} and rep["stream"]["rows"] == 20
    assert rep["stream"]["by_type"] == {"math": 10, "science_mc": 10} or rep["stream"]["by_type"] == {
        "science_mc": 10, "math": 10}
    assert [r["stream_pos"] for r in rows] == list(range(20))
    types = [r["task_type"] for r in rows]
    assert types != sorted(types) and types != sorted(types, reverse=True)
    with pytest.raises(ValueError, match="GPQA"):
        ds.refuse_gpqa([ds.row("gpqa-1", "gpqa", "science_mc", "x")])


def test_pool_overlap_counts_copies_by_source_without_changing_the_pool():
    """Checks pool_overlap: pool questions copying a target set are counted by source (multiple choice matched on the stem too), others not.
    Guards against: an overlap report that misses MMLU-Pro copies because the pool appends the options to the stem."""
    stem = "An automobile battery produces a potential difference of 12 volts between its terminals; what current flows?"
    pool = [{"id": "mmlupro-1", "source": "mmlu_pro", "task_type": "science_mc", "question": stem + "\n\nA. 1\nB. 2"},
            {"id": "gsm-1", "source": "gsm8k", "task_type": "math", "question": "Tom has 3 apples and eats one."}]
    before = json.dumps(pool)
    rep = ds.pool_overlap(pool, {"mmlu_pro_test": [stem], "ifeval": ["Write in lowercase."]})
    assert rep["mmlu_pro_test"]["overlapping"] == 1 and rep["mmlu_pro_test"]["by_source"] == {"mmlu_pro": 1}
    assert rep["ifeval"]["overlapping"] == 0 and json.dumps(pool) == before


def test_policy_thompson_picks_learn_from_data_and_escalate_on_low_confidence():
    """Checks the ensemble policy: with data where only vote is right, the greedy pick is vote; Thompson draws differ only through the bootstrap copies; the stage-2 threshold escalates when P(right) is below it; signals become 12 numbers.
    Guards against: a learner that ignores its observations or escalates regardless of the flip model."""
    rng = np.random.default_rng(0)
    pol = Policy(ROUTES[:4], lam=0.0001, seed=1)
    for _ in range(60):
        x = rng.normal(size=4)
        for r in ROUTES[:4]:
            pol.observe(x, r, {"correct": r == "vote", "cost_s": 10.0, "verifier_verdict": "accept"})
    pol.fit()
    assert pol.pick(rng.normal(size=4), explore=False) == ("vote", False)
    assert pol.escalate(rng.normal(size=4), "deep", {"verifier_verdict": "reject"}, ["vote"], threshold=1.01)[0] == "vote"
    assert pol.escalate(rng.normal(size=4), "deep", {"verifier_verdict": "reject"}, ["vote"], threshold=0.0)[0] == "stop"
    assert signal_vector({"verifier_verdict": "reject", "tokens_out": 100, "self_check_failed": True}).shape == (12,)
    e = Ensemble("clf", 5).fit(np.eye(4)[[0, 1, 0, 1] * 5], np.array([1, 0] * 10))
    assert e.all(np.eye(4)[:2]).shape == (5, 2)


def _fake_env(n=240, seed=0):
    rng = np.random.default_rng(seed)
    ids = [f"q{i}" for i in range(n)]
    rows = []
    for i in ids:
        hard = rng.random() < 0.3
        for r in ROUTES:
            good = {"fast": 0.6, "tools": 0.7, "deep": 0.9, "vote": 0.95}.get(r, 0.8) - (0.3 if hard else 0)
            rows.append({"id": i, "route": r, "correct": bool(rng.random() < good), "has_run": True,
                         "cost_s": {"fast": 10.0, "tools": 30.0, "deep": 100.0, "vote": 400.0}.get(r, 60.0),
                         "norm_answer": "a" if rng.random() < 0.8 else "b",
                         "verifier_verdict": "reject" if hard else "accept", "verifier_attempts": 1 + hard,
                         "hit_length": False, "tokens_out": 100, "tokens_in": 50, "model_calls": 1, "tool_calls": 0,
                         "self_check_rounds": None, "self_check_failed": None, "self_check_revised": None})
    runs = pd.DataFrame(rows).set_index(["id", "route"])
    env = {"ids": ids, "train_ids": ids[:80], "test_ids": ids[80:120], "routes": ROUTES,
           "task_type": {i: "math" for i in ids}, "runs": runs, "table": None}
    X = {i: rng.normal(size=6) for i in ids}
    return env, X


def test_dry_run_goes_through_the_stages_and_writes_metrics_checkpoints_and_decisions(tmp_path):
    """Checks the learner on a fake saved-run env: offline start, every window's metrics row with the monitor's field names, a checkpoint per window that restores, stage moves logged with a reason, and the final decision recorded.
    Guards against: a live run whose loop, metrics names or checkpoints break only once the GPU is paid for."""
    env, X = _fake_env()
    hist = lr.dry_run("unused", str(tmp_path), window=20, ref_frac=0.2, env=env, X=X, passes=3, seed=3)
    assert len(hist) >= 3
    rows = metrics.read_rows(tmp_path)
    for f in metrics.FIELDS:
        assert all(f in r for r in rows), f
    assert set(rows[-1]["pick_share"]) == set(ROUTES) and rows[-1]["budget_limit_usd"] == 167.45
    assert rows[-1]["questions_done"] == 20 * len(rows) and "always_deep_same_questions" in rows[-1]
    assert len(list((tmp_path / "checkpoints").glob("w*.joblib"))) == len(rows)
    dec = [json.loads(l) for l in open(tmp_path / "decisions.jsonl")]
    assert all(d.get("reason") or d["kind"] == "decision" for d in dec)
    assert {r["route"] for r in map(json.loads, open(tmp_path / "runs.jsonl"))} <= set(ROUTES)
    pol = Policy(ROUTES)
    l2 = lr.Learner(pol, ReplayEnv(env, Budget(100, 1.0)), [], X, str(tmp_path))
    l2.restore()
    assert l2.state["window"] == rows[-1]["window"] and l2.policy.round > 1


def test_pause_hook_is_called_and_the_learner_waits_for_the_decision_file(tmp_path):
    """Checks a decision point: the learner checkpoints, writes pending_decision.json, calls the pause hook, reads decision.json and applies it (next stage), and the budget limit pauses too.
    Guards against: a live run that keeps spending while waiting for a decision, or loses its place when the instance is stopped."""
    env, X = _fake_env(60)
    calls = []
    stream = [{"id": i, "task_type": "math"} for i in env["ids"][:20]]
    learn = lr.Learner(Policy(ROUTES), ReplayEnv(env, Budget(0.01, 1.0)), stream, X, str(tmp_path), window=10,
                       pause_hook=lambda: (calls.append(1), (tmp_path / "decision.json").write_text('{"action": "next"}')))
    learn.wait_for_decision = lambda poll_s=0: lr.Learner.wait_for_decision(learn, poll_s=0)
    learn.run(max_windows=1)
    assert calls == [1] and learn.state["stage"] == 2 and not (tmp_path / "pending_decision.json").exists()
    assert "budget limit reached" in learn.state["last_decision"] and (tmp_path / "checkpoints/latest.joblib").exists()


def test_metrics_server_serves_rows_and_the_monitor_page_in_its_style(tmp_path):
    """Checks GET /metrics.json (a list of window rows, CORS open) and the monitor page on its own port, and the page's style: the given colors, fonts and 30 s refresh, no blue and no dark background.
    Guards against: the deploy monitor reading other field names, or a page off the requested style."""
    (tmp_path / "metrics.jsonl").write_text(json.dumps({"window": 1, "stage": 1}) + "\n")
    servers = metrics.serve_background(tmp_path, 0, 0)
    try:
        mp, pp = servers[0].server_address[1], servers[1].server_address[1]
        r = urllib.request.urlopen(f"http://127.0.0.1:{mp}/metrics.json")
        assert json.loads(r.read()) == [{"window": 1, "stage": 1}] and r.headers["Access-Control-Allow-Origin"] == "*"
        page = urllib.request.urlopen(f"http://127.0.0.1:{pp}/").read().decode()
        assert json.loads(urllib.request.urlopen(f"http://127.0.0.1:{pp}/metrics.json").read())[0]["window"] == 1
    finally:
        for s in servers:
            s.shutdown()
    for c in ("#fbf8f3", "#f5f5f7", "#1d1d1f", "#e8531f", "#ffece4", "#197e10", "#e5f3e3", "JetBrains Mono",
              "Inter", "800", "30000", "last_decision", "108"):
        assert c in page, c
    import re
    for h in re.findall(r"#[0-9a-fA-F]{6}", page):
        r_, g_, b_ = (int(h[i:i + 2], 16) for i in (1, 3, 5))
        assert not (b_ > r_ + 20 and b_ > g_), f"blue-ish {h}"
    assert "background: #000" not in page and "emoji" not in page.lower()


def test_stage_gate_is_paired_with_deep_from_stage_3_and_uses_the_reference_slice_in_stages_1_and_2(tmp_path):
    """Checks beats_deep: from stage 3 the chain is compared with deep's own step-1 answers on the same questions (95% CI of the paired accuracy difference above 0, positive reward difference); a tie or a noisy gain does not pass; stages 1 and 2 use the pooled reference slice; since 2026-12-13 every stage uses it and the router picks step 1 everywhere (the paired gate is kept for a deep-first stage set in DEEP_FIRST).
    Guards against: moving stages on the noise of a small always-deep sample, as the first dry run did."""
    env, X = _fake_env(60)
    learn = lr.Learner(Policy(ROUTES), ReplayEnv(env, Budget(100, 1.0)), [], X, str(tmp_path))
    monkey_deep_first = lr.DEEP_FIRST
    lr.DEEP_FIRST = (3, 4)          # the paired gate, kept for a deep-first stage (none since 2026-12-13)
    learn.state["stage"] = 3
    last = [{"window": 1, "n_policy": 40, "accuracy": 95, "reward": 0.9}]
    learn.state["paired"] = [{"window": 1, "stage": 3, "d_acc": 1.0 if k < 12 else 0.0, "d_reward": 0.2}
                             for k in range(40)]
    assert learn.beats_deep(last)[0] is True and "paired on 40 questions" in learn.beats_deep(last)[1]
    learn.state["paired"] = [{"window": 1, "stage": 3, "d_acc": [1.0, -1.0, 0.0][k % 3], "d_reward": 0.0}
                             for k in range(40)]
    assert learn.beats_deep(last)[0] is False
    learn.state["paired"] = [{"window": 1, "stage": 3, "d_acc": 1.0 if k < 2 else 0.0, "d_reward": 0.05}
                             for k in range(40)]
    assert learn.beats_deep(last)[0] is False           # +5 points on 40 questions: CI includes 0
    learn.state["stage"] = 1
    learn.state["ref"] = [{"window": 1, "correct": k % 10 != 0, "cost_s": 100.0} for k in range(40)]
    ok, why = learn.beats_deep(last)
    assert ok is False and "vs reference 90.0 on 40 questions" in why
    learn.state["stage"] = 2
    assert "vs reference 90.0 on 40 questions" in learn.beats_deep(last)[1]
    learn.state["stage"] = 3
    log = []
    out = learn.answer({"id": "q1", "task_type": "math"}, log)
    assert out["step1"] == "deep" and log[0]["route"] == "deep" and "deep_correct" in out
    lr.DEEP_FIRST = monkey_deep_first
    assert lr.DEEP_FIRST == () and "vs reference" in learn.beats_deep(last)[1]
    assert lr.REF_FRAC == 0.25 and lr.LAM == 3e-4


def test_dry_run_reports_each_pass_and_marks_seen_questions(tmp_path):
    """Checks the dry run's passes: every window row carries its pass and seen_questions, passes.json summarizes each pass separately, and passes 2+ are marked as seen questions.
    Guards against: replayed questions the policy has already learned from being read as live performance."""
    env, X = _fake_env()
    lr.dry_run("unused", str(tmp_path), window=20, env=env, X=X, passes=2, seed=5)
    rows = metrics.read_rows(tmp_path)
    assert {r["pass"] for r in rows} == {1, 2} and all(r["seen_questions"] == (r["pass"] > 1) for r in rows)
    summ = json.loads((tmp_path / "passes.json").read_text())
    assert [p["pass"] for p in summ] == [1, 2] and [p["seen_questions"] for p in summ] == [False, True]
    assert all(p["windows"] > 0 and p["accuracy"] > 0 for p in summ)


def test_chain_outcomes_are_logged_per_question_and_counted_per_window(tmp_path):
    """Checks the stage 2-4 chain log: each question's step-1 and step-2 routes and verdicts and its outcome (fixed, broke, wasted, both_wrong, missed, kept) in chains.jsonl, the per-window counts in metrics.jsonl, and the monitor's fixed and broke chart.
    Guards against: escalations that look fine on accuracy while breaking as many answers as they fix."""
    assert [lr.outcome(*a) for a in [(False, True, True), (True, True, False), (True, True, True),
                                     (False, True, False), (False, False, False), (True, False, True)]] == list(lr.OUTCOMES)
    env, X = _fake_env()
    lr.dry_run("unused", str(tmp_path), window=20, env=env, X=X, passes=3, seed=3)
    chains = [json.loads(l) for l in open(tmp_path / "chains.jsonl")]
    assert chains and all(c["stage"] >= 2 and c["outcome"] in lr.OUTCOMES for c in chains)
    for c in chains:
        assert c["outcome"] == lr.outcome(c["step1_correct"], c["step2"] != "stop", c["correct"])
        assert (c["step2_correct"] is None) == (c["step2"] == "stop")
    rows = metrics.read_rows(tmp_path)
    by_w = {}
    for c in chains:
        by_w.setdefault(c["window"], []).append(c["outcome"])
    for r in rows:
        assert sum(r[k] for k in lr.OUTCOMES) == len(by_w.get(r["window"], []))
        assert r["fixed"] == by_w.get(r["window"], []).count("fixed")
    page = (Path(lr.__file__).with_name("monitor.html")).read_text()
    assert "Fixed and broke" in page and "r.fixed" in page and "r.broke" in page


def test_spend_ledger_charges_instance_uptime_plus_disk_and_is_what_the_budget_reads(tmp_path):
    """Checks the spend ledger: running time counted between close ticks, a stop (long gap) not charged, the disk charged for every day since creation, check's exit code at the limit, and a live Budget reporting the ledger's number rather than summed question seconds.
    Guards against: a budget that sums per-question seconds (overcounting batched questions, missing idle and boot time) or an auto-shutdown that disagrees with the learner."""
    import subprocess
    from flotilla.rl.spend import Ledger
    led = Ledger(tmp_path / "spend.json", usd_per_hour=1.861, disk_gb=150, created=0.0)
    led.tick(now=0)
    for t in range(60, 3601, 60):
        led.tick(now=t)                      # one hour running
    led.tick(now=3600 + 86400)               # stopped a day: only one tick interval counted
    assert abs(led.running_hours() - (3600 + 60) / 3600) < 1e-9
    disk_day = 150 * 0.08 * 12 / 365
    assert abs(led.spent_usd(now=3600 + 86400) - ((3660 / 3600) * 1.861 + (3600 + 86400) / 86400 * disk_day)) < 1e-9
    assert Ledger(tmp_path / "spend.json").state["ticks"] == 62    # saved and re-read
    import time
    b = Budget(10.0, 1.861, ledger=Ledger(tmp_path / "live.json", created=time.time()))
    b.charge(5000)                           # a question's own seconds do not count toward spend
    assert b.seconds == 5000 and b.spent_usd < 5000 / 3600 * 1.861
    led2 = tmp_path / "chk.json"
    run = lambda lim: subprocess.run([sys.executable, "-m", "flotilla.rl.spend", "check", "--ledger", str(led2),
                                      "--limit", str(lim)], capture_output=True, text=True)
    assert run(1000).returncode == 0 and run(0).returncode == 3
    assert "spent_usd" in json.loads(run(1000).stdout)
    before = Ledger(led2, 2.0).spent_usd()
    seeded = subprocess.run([sys.executable, "-m", "flotilla.rl.spend", "seed", "--ledger", str(led2), "--prior-usd",
                             "7.5"], capture_output=True, text=True)
    assert seeded.returncode == 0 and json.loads(seeded.stdout)["prior_usd"] == 7.5
    assert abs(Ledger(led2, 2.0).spent_usd() - before - 7.5) < 0.01     # carried spend counts toward the limit
    assert run(before + 7.4).returncode == 3 and run(before + 8).returncode == 0


def test_cost_sensitivity_reports_flags_for_predicted_costs_and_labels():
    """Checks the cost sensitivity run on a fake env: every route x0.8/x1.2 and all together for predicted costs, each forced route's labels x0.8/x1.2, picks and escalations changed, accuracy and cost deltas, oracle coverage and cost, and the flag rule (5% picks, 1 point, 10% cost).
    Guards against: launching the live run on a starting policy whose picks flip with small errors in the cost labels."""
    from flotilla.rl import sensitivity as sv
    env, X = _fake_env(120)
    rep = sv.run(env, X, lam=3e-4, k=2)
    assert set(rep["a"]) == {f"{r} x{f}" for f in (0.8, 1.2) for r in ROUTES + ["all"]}
    assert set(rep["b"]) == {f"{r} labels x{f}" for r in sv.FORCED for f in (0.8, 1.2)}
    for v in list(rep["a"].values()) + list(rep["b"].values()):
        assert 0 <= v["picks_changed_pct"] <= 100 and isinstance(v["flagged"], list)
    assert all(v["route_set_unchanged"] for v in rep["b"].values())
    assert sv.flags({"picks_changed_pct": 6, "policy": {"d_accuracy": 0, "d_cost_pct": 12}}) == [
        "picks changed 6.0%", "policy cost +12.0%"]
    assert rep["any_flagged"] == sorted(k for p in ("a", "b") for k, v in rep[p].items() if v["flagged"])


def test_token_cost_relabels_replay_and_live_runs_while_the_budget_still_charges_wall_seconds(tmp_path):
    """Checks the GPU-independent cost: a saved run's cost is tokens_out + W * tokens_in in the tokens unit (wall seconds in the seconds unit), the offline policy's cost heads learn tokens, a live API record's cost comes from its token counts while the budget and the spend ledger are charged its wall seconds, the window metrics and chains carry wall seconds, $, tokens and H100-equivalent seconds (always-deep too), the monitor's cost chart plots H100-equivalent seconds with tokens on a second axis, and the default lam is per token.
    Guards against: a reward whose lam silently changes with the GPU, or a budget or shutdown driven by tokens."""
    from flotilla.rl import env as E
    from flotilla.rl.policy import LAM_TOKENS, lam_for
    env, X = _fake_env(60)
    rec = {"tokens_out": 1000, "tokens_in": 500, "cost_s": 42.0}
    assert E.cost_tokens(rec, 0.2) == 1100.0 and E.cost_tokens({"tokens_out": None, "tokens_in": None}) is None
    assert E.with_costs(dict(rec), "seconds")["cost"] == 42.0
    t = E.with_costs(dict(rec), "tokens", 0.2)
    assert t["cost"] == 1100.0 and t["h100_equiv_s"] == E.H100_S_PER_TOKEN * 1100 + E.H100_S_PER_RUN
    b = Budget(100, 3600.0)
    rp = ReplayEnv(env, b, "tokens", 0.5)
    r = rp.run({"id": "q0"}, "deep")
    assert r["cost"] == 100 + 0.5 * 50 and r["cost_s"] == 100.0 and b.seconds == 100.0 and b.spent_usd == 100.0
    assert ReplayEnv(env, Budget(100, 1.0), "seconds").run({"id": "q0"}, "vote")["cost"] == 400.0
    pol = lr.offline_policy(env, X, env["train_ids"])
    assert pol.cost_unit == "tokens" and pol.lam == LAM_TOKENS == lam_for("tokens") and lam_for("seconds") == lr.LAM
    assert all(c == 100 + E.TOKEN_W * 50 for d in pol.data.values() for _, _, c, *_ in d)
    assert lr.offline_policy(env, X, env["train_ids"], cost_unit="seconds").data["vote"][0][2] == 400.0
    import time
    from flotilla.rl.spend import Ledger
    lb = Budget(10.0, 1.861, ledger=Ledger(tmp_path / "spend.json", created=time.time()))
    live = E.LiveEnv("http://unused", ROUTES, lb, grade=lambda it, ans: ans == "4")
    q = {"id": "q1", "question": "2+2", "task_type": "math", "ground_truth": "4"}
    api = {"final_answer": "4", "wall_seconds": 300.0, "tokens_out": 2000, "tokens_in": 1000}
    lb.charge(api["wall_seconds"])              # what LiveEnv.run charges: the record's wall seconds
    out = live.record(q, api, 300.0)
    assert out["correct"] and out["cost"] == 2000 + E.TOKEN_W * 1000 and out["cost_s"] == 300.0
    assert lb.seconds == 300.0 and lb.spent_usd < 300 / 3600 * 1.861     # the ledger, not tokens or seconds
    est = live.record(q, {"final_answer": "4", "wall_seconds": 100.0}, 100.0)
    assert est["cost_tokens_estimated"] and abs(est["h100_equiv_s"] - 100.0) < 1e-9
    env, X = _fake_env()
    lr.dry_run("unused", str(tmp_path / "dry"), window=20, env=env, X=X, passes=1, seed=3)
    rows = metrics.read_rows(tmp_path / "dry")
    for k in ("cost_s", "wall_seconds", "cost_tokens", "h100_equiv_s", "always_deep_cost_s", "always_deep_cost_tokens",
              "always_deep_h100_equiv_s", "serial_cost_usd", "always_deep_serial_cost_usd"):
        assert all(k in m for m in rows), k
    chains = [json.loads(l) for l in open(tmp_path / "dry" / "chains.jsonl")]
    assert chains and all(k in c for c in chains for k in ("wall_seconds", "serial_cost_usd", "cost_tokens",
                                                            "h100_equiv_s"))
    page = (Path(lr.__file__).with_name("monitor.html")).read_text()
    for k in ("r.h100_equiv_s", "r.always_deep_h100_equiv_s", "r.cost_tokens", '" tok"', '" s"', "DEEP_COST = 108"):
        assert k in page, k
    assert rows[0]["cost_unit"] == "tokens" and rows[0]["lam"] == LAM_TOKENS
    run = json.loads(open(tmp_path / "dry" / "runs.jsonl").readline())
    assert run["cost"] == run["cost_tokens"] == 100 + E.TOKEN_W * 50 and run["wall_seconds"] > 0


# windows of the fake-env dry run (window 20, ref_frac 0.2, passes 3, seed 3) from the serial learner before
# --concurrency (commit 5c8f3ce): window, stage, accuracy, cost_s, cost_tokens, escalation_share, explore_share
SERIAL_GOLDEN = [[1, 1, 93.75, 292.5, 109.0, 0.0, 31.2], [2, 1, 87.5, 277.5, 109.0, 0.0, 18.8],
                 [3, 1, 81.25, 275.0, 109.0, 0.0, 37.5], [4, 1, 81.25, 235.62, 109.0, 0.0, 25.0],
                 [5, 1, 68.75, 235.62, 109.0, 0.0, 6.2], [6, 2, 85.0, 240.0, 147.2, 35.0, 0.0],
                 [7, 2, 95.0, 340.0, 174.4, 60.0, 10.0], [8, 2, 85.0, 320.0, 168.9, 55.0, 0.0],
                 [9, 2, 85.0, 340.0, 174.4, 60.0, 10.0], [10, 2, 95.0, 340.0, 174.4, 60.0, 5.0],
                 [11, 3, 85.0, 295.0, 185.3, 70.0, 25.0], [12, 3, 75.0, 381.0, 218.0, 100.0, 40.0],
                 [13, 3, 85.0, 275.0, 179.8, 65.0, 30.0], [14, 3, 85.0, 255.0, 174.4, 60.0, 25.0],
                 [15, 3, 85.0, 309.0, 179.8, 65.0, 25.0], [16, 3, 75.0, 351.0, 201.7, 85.0, 30.0],
                 [17, 3, 90.0, 389.0, 201.7, 85.0, 15.0], [18, 3, 50.0, 225.5, 190.8, 75.0, 35.0],
                 [19, 4, 75.0, 355.0, 201.7, 70.0, 30.0], [20, 4, 80.0, 249.0, 163.5, 50.0, 15.0],
                 [21, 4, 85.0, 352.0, 196.2, 70.0, 20.0], [22, 4, 80.0, 349.5, 196.2, 75.0, 20.0],
                 [23, 4, 90.0, 260.0, 152.6, 40.0, 5.0], [24, 4, 90.0, 253.5, 174.4, 50.0, 20.0]]


def _window_ids(run_dir):
    by = {}
    for r in map(json.loads, open(Path(run_dir) / "runs.jsonl")):
        by.setdefault(r["window"], set()).add(r["id"])
    return by


def test_concurrency_1_is_the_serial_learner_and_8_answers_the_same_windows(tmp_path):
    """Checks --concurrency: 1 reproduces the serial learner's dry run exactly (every window's stage, accuracy, costs, escalation and exploration as before the change); 8 in flight with per-question generators answers the same questions in every window with near-identical metrics; with the same per-question generators and no mid-window refit, 1 and 8 give identical results.
    Guards against: batching the live run silently changing what the learner decides, or mixing up which question a result belongs to."""
    env, X = _fake_env()
    kw = dict(window=20, ref_frac=0.2, env=env, X=X, passes=3, seed=3)
    lr.dry_run("unused", str(tmp_path / "c1"), concurrency=1, **kw)
    rows = metrics.read_rows(tmp_path / "c1")
    got = [[r["window"], r["stage"], r["accuracy"], r["cost_s"], r["cost_tokens"], r["escalation_share"],
            r["explore_share"]] for r in rows]
    assert got[:5] == SERIAL_GOLDEN[:5]      # stage 1 unchanged; stage 2's step 1 is the router's since 2026-12-13
    assert [g[1] for g in got[5:10]] == [2] * 5 and any(r["pick_share"]["deep"] < 100 for r in rows[5:10])
    lr.dry_run("unused", str(tmp_path / "c8"), concurrency=8, **kw)
    r8 = metrics.read_rows(tmp_path / "c8")
    w1, w8 = _window_ids(tmp_path / "c1"), _window_ids(tmp_path / "c8")
    common = min(len(rows), len(r8))
    assert common >= 20 and all(w1[w] == w8[w] for w in range(1, common + 1))
    acc = lambda rs: np.mean([r["accuracy"] for r in rs[:common]])
    assert abs(acc(rows) - acc(r8)) < 5
    out = {}
    for c in (1, 8):
        pol = lr.offline_policy(env, X, env["train_ids"], seed=3)
        stream = [{"id": i, "task_type": "math"} for i in env["ids"][80:200]]
        learn = lr.Learner(pol, ReplayEnv(env, Budget(1e9, 1.0)), stream, X, str(tmp_path / f"q{c}"), window=20,
                           ref_frac=0.2, auto_decision="next", seed=3, concurrency=c, refit_every=0,
                           question_rng=True)
        out[c] = [{k: m[k] for k in ("accuracy", "cost_s", "cost_tokens", "pick_share", "escalation_share")}
                  for m in learn.run()]
        out[c, "runs"] = [(r["id"], r["route"]) for r in map(json.loads, open(tmp_path / f"q{c}" / "runs.jsonl"))]
    assert out[1] == out[8] and out[1, "runs"] == out[8, "runs"]


class _SlowEnv(ReplayEnv):
    """ReplayEnv whose runs take time and count how many overlap; ids in drain answer 503 once."""

    def __init__(self, env, budget, sleep_s=0.03, drain=()):
        super().__init__(env, budget)
        import threading
        self.sleep_s, self.lock, self.now, self.peak, self.calls = sleep_s, threading.Lock(), 0, 0, []
        self.drain = set(drain)

    def run(self, q, route):
        import time
        from flotilla.rl.env import Draining
        with self.lock:
            if q["id"] in self.drain:
                self.drain.discard(q["id"])
                raise Draining(q["id"])
            self.now += 1
            self.peak = max(self.peak, self.now)
            self.calls.append((q["id"], route))
        time.sleep(self.sleep_s)
        with self.lock:
            self.now -= 1
        return super().run(q, route)


def test_concurrent_window_overlaps_runs_records_each_once_and_retries_a_drained_question(tmp_path):
    """Checks the concurrent window with a slow env: up to N runs overlap, every run is logged once and observed once, every question of the window is answered once and in question-index order, and a question whose API answered 503 (draining) is not counted, stops new starts, and is retried first in the next window.
    Guards against: lost or doubled results under threads, or a draining instance's half-answered question counted as answered."""
    env, X = _fake_env(60)
    stream = [{"id": i, "task_type": "math"} for i in env["ids"][:40]]
    slow = _SlowEnv(env, Budget(1e9, 1.0))
    learn = lr.Learner(Policy(ROUTES), slow, stream, X, str(tmp_path / "a"), window=20, ref_frac=0.2,
                       auto_decision="next", concurrency=4)
    learn.run(max_windows=2)
    assert 1 < slow.peak <= 4
    runs = [(r["id"], r["route"]) for r in map(json.loads, open(tmp_path / "a" / "runs.jsonl"))]
    assert sorted(runs) == sorted(slow.calls) and len(runs) == len(set(runs))
    assert sum(len(d) for d in learn.policy.data.values()) == len(runs)
    ids = [r["id"] for r in map(json.loads, open(tmp_path / "a" / "runs.jsonl"))]
    assert list(dict.fromkeys(ids)) == [q["id"] for q in stream]
    assert learn.state["questions_done"] == 40
    slow2 = _SlowEnv(env, Budget(1e9, 1.0), drain=[stream[5]["id"]])
    l2 = lr.Learner(Policy(ROUTES), slow2, stream, X, str(tmp_path / "b"), window=20, ref_frac=0.2,
                    auto_decision="repeat", concurrency=4)
    m = l2.step_window()
    assert "draining" in m["halted"] and l2.state["retry"][0]["id"] == stream[5]["id"]
    assert m["questions_done"] < 20 and stream[5]["id"] not in {i for i, _ in slow2.calls}
    l2.step_window()
    assert stream[5]["id"] in {i for i, _ in slow2.calls} and not l2.state["retry"]


def test_budget_rule_stops_new_questions_mid_window_and_keeps_the_rest_queued(tmp_path):
    """Checks the dispatch rule: a question starts only while spent + (in flight + 1) x the running mean cost of a finished question stays within the limit; once it fails no new run starts, the questions in flight finish, the unstarted ones stay in the stream for later, and the learner pauses for a decision.
    Guards against: concurrent questions pushing spend past the budget, or a budget stop silently dropping questions."""
    env, X = _fake_env(60)
    stream = [{"id": i, "task_type": "math"} for i in env["ids"][:20]]
    calls = []
    for c in (1, 4):
        slow = _SlowEnv(env, Budget(0.02, 1.0), sleep_s=0.01)   # $1/h: fast's 10 s = $0.0028
        learn = lr.Learner(Policy(ROUTES), slow, stream, X, str(tmp_path / f"c{c}"), window=20, ref_frac=0,
                           pause_hook=lambda: calls.append(1), concurrency=c)
        learn.wait_for_decision = lambda poll_s=0: "stop"
        learn.run(max_windows=1)
        started = len({i for i, _ in slow.calls})
        assert 0 < started < 20 and learn.state["pos"] == started and learn.state["done"]
        assert "budget limit reached" in learn.state["last_decision"]
        assert slow.budget.spent_usd <= 0.02 + 4 * 400 / 3600   # at most the questions in flight past the limit


def _stand_in_api(slow=(), broken=(), sleep_s=2.0):
    """A stand-in route API on a free local port: ids in slow answer after sleep_s (past the client timeout), ids in
    broken answer 500, the rest answer "4" at once. Returns (server, url)."""
    import http.server
    import threading
    import time as _t

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if body["id"] in broken:
                self.send_response(500)
                self.end_headers()
                return
            if body["id"] in slow:
                _t.sleep(sleep_s)
            out = json.dumps({"final_answer": "4", "wall_seconds": 5.0, "tokens_out": 100, "tokens_in": 50}).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(out)
            except OSError:
                pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_a_timeout_or_api_error_is_one_failed_run_with_reward_0_not_a_crash(tmp_path):
    """Checks the live learner against a stand-in API where some questions time out and one answers 500: the window finishes, each such run is logged once as failed (wrong, reward 0, cost 0 in tokens, its error kept, wall seconds charged), the heads never observe it, and every other question is answered and observed as usual.
    Guards against: one slow answer killing the whole live run and losing the window (the 2026-12-12 L4 crash)."""
    from flotilla.rl.env import LiveEnv
    env, X = _fake_env(20)
    ids = env["ids"][:10]
    srv, url = _stand_in_api(slow={ids[2], ids[7]}, broken={ids[4]})
    try:
        live = LiveEnv(url, ROUTES, Budget(1e9, 1.0), timeout_s=0.5, grade=lambda it, ans: ans == "4")
        stream = [{"id": i, "question": "2+2", "task_type": "math", "ground_truth": "4"} for i in ids]
        learn = lr.Learner(Policy(ROUTES), live, stream, X, str(tmp_path), window=10, ref_frac=0.2,
                           auto_decision="next", concurrency=4)
        m = learn.step_window()
    finally:
        srv.shutdown()
    runs = [json.loads(l) for l in open(tmp_path / "runs.jsonl")]
    failed = [r for r in runs if r.get("failed")]
    assert sorted(r["id"] for r in failed) == sorted([ids[2], ids[4], ids[7]])
    assert all(r["correct"] is False and r["reward"] == 0.0 and r["cost"] == 0.0 and r["cost_tokens"] == 0.0
               for r in failed)
    assert any("timed out" in r["error"].lower() for r in failed) and any("500" in r["error"] for r in failed)
    assert all(r["wall_seconds"] >= 0.4 for r in failed if r["id"] != ids[4])
    assert sum(len(d) for d in learn.policy.data.values()) == len(runs) - 3
    assert m["questions_done"] == 10 and learn.state["questions_done"] == 10
    assert all(r["correct"] for r in runs if not r.get("failed"))


class _Crash(BaseException):
    """The learner process dying mid-window (not an Exception: nothing in the learner catches it)."""


class _CrashingEnv(_SlowEnv):
    def __init__(self, env, budget, crash_at, **kw):
        super().__init__(env, budget, **kw)
        self.crash_at = crash_at

    def run(self, q, route):
        with self.lock:
            if len(self.calls) + 1 >= self.crash_at:
                raise _Crash()
        return super().run(q, route)


def test_mid_window_checkpoint_every_25_answers_and_resume_reruns_only_unfinished_questions(tmp_path):
    """Checks --checkpoint-every: a window of 60 with up to 4 in flight checkpoints after every 25 finished answers; the process dies at the 56th run; a fresh learner restored from the latest checkpoint resumes inside the same window, keeps the 50 finished answers, runs only the other 10 (those in flight at the crash included) and finishes the window with all 60 answered once, then moves on.
    Guards against: a crash or reboot losing up to a whole window of paid GPU time, or a resume answering questions twice."""
    env, X = _fake_env(120)
    stream = [{"id": i, "task_type": "math"} for i in env["ids"][:100]]
    pol = lr.offline_policy(env, X, env["train_ids"], seed=1)
    first = _CrashingEnv(env, Budget(1e9, 1.0), crash_at=56, sleep_s=0.005)
    l1 = lr.Learner(pol, first, stream, X, str(tmp_path), window=60, ref_frac=0, auto_decision="next",
                    concurrency=4, checkpoint_every=25)
    with pytest.raises(_Crash):
        l1.step_window()
    assert (tmp_path / "checkpoints" / "w0001-p050.joblib").exists() and not (tmp_path / "runs.jsonl").exists()
    second = _SlowEnv(env, Budget(1e9, 1.0), sleep_s=0.005)
    l2 = lr.Learner(lr.offline_policy(env, X, env["train_ids"], seed=1), second, stream, X, str(tmp_path),
                    window=60, ref_frac=0, auto_decision="next", concurrency=4, checkpoint_every=25)
    l2.restore()
    kept = set(l2.state["partial"]["results"])
    assert len(kept) == 50 and l2.state["window"] == 1 and l2.state["pos"] == 0
    m = l2.step_window()
    rerun = {i for i, _ in second.calls}
    assert len(second.calls) == 10 and rerun == {stream[i]["id"] for i in range(60) if i not in kept}
    runs = [json.loads(l) for l in open(tmp_path / "runs.jsonl")]
    assert sorted(r["id"] for r in runs) == sorted(q["id"] for q in stream[:60]) and m["window"] == 1
    assert l2.state["pos"] == 60 and "partial" not in l2.state and l2.state["questions_done"] == 60
    m2 = l2.step_window()
    assert m2["window"] == 2 and l2.state["pos"] == 100


def test_auto_rules_answer_the_learners_pauses_and_log_each_decision_with_its_reason(tmp_path):
    """Checks --auto-decide rules for the unattended live run: the budget limit stops, a stage that kept losing accuracy moves to the next stage (stage 4 repeats), the end of stage 4 repeats it, anything else repeats; each is logged to decisions.jsonl with its rule and reason, and the pause hook is never called.
    Guards against: an unattended run hanging on a decision nobody answers, or stopping on anything but the budget."""
    assert lr.auto_rules("budget limit reached ($167.50 of $167.45)", True, 3)[0] == "stop"
    assert lr.auto_rules("stage 2 stopped: accuracy fell 3 windows in a row", False, 2)[0] == "next"
    assert lr.auto_rules("stage 4 stopped: accuracy fell 3 windows in a row", False, 4)[0] == "repeat"
    assert lr.auto_rules("x beats always-deep; stage 4 is the last stage", True, 4)[0] == "repeat"
    assert lr.auto_rules("API draining: 503", False, 1)[0] == "repeat"
    env, X = _fake_env(40)
    hook = []
    learn = lr.Learner(Policy(ROUTES), ReplayEnv(env, Budget(1e9, 1.0)), [], X, str(tmp_path),
                       pause_hook=lambda: hook.append(1), auto_decision=lr.auto_rules)
    learn.state["stage"] = 2
    learn.need_decision("stage 2 stopped: accuracy fell 3 windows in a row (80 > 79 > 78 > 77)")
    assert learn.state["stage"] == 3 and not learn.state["done"]
    learn.need_decision("budget limit reached ($168.00 of $167.45) in stage 3", final=True)
    assert learn.state["done"] and not hook
    d = [json.loads(l) for l in open(tmp_path / "decisions.jsonl")]
    auto = [x for x in d if x["kind"] == "auto_decision"]
    assert [x["action"] for x in auto] == ["next", "stop"] and all(x["rule"] and x["reason"] for x in auto)


def test_code_rows_keep_their_tests_in_the_stream_file_and_a_row_without_them_is_graded_by_id_or_public_tests(tmp_path):
    """Checks the stream file keeps every column any row has (code rows keep tests and difficulty after a math row), and a code row without tests is graded by the stream's tests for its id, then its public tests, else fails as one failed run.
    Guards against: every code run of the live stream failing with KeyError: 'tests', so code is never learned."""
    import pyarrow.parquet as pq
    from flotilla.rl.env import LiveEnv
    rows = [{"id": "m1", "task_type": "math", "question": "1+1"},
            {"id": "c1", "task_type": "code", "question": "echo", "tests": '[{"input": "1", "output": "1"}]',
             "public_tests": '[{"input": "1", "output": "1"}]', "difficulty": "intro"}]
    pq.write_table(ds.to_table(rows), tmp_path / "s.parquet")
    back = pq.read_table(tmp_path / "s.parquet").to_pylist()
    assert back[1]["tests"] == rows[1]["tests"] and back[1]["difficulty"] == "intro" and back[0]["tests"] is None
    live = LiveEnv("http://unused", ["deep"], Budget(1e9, 1.0), tests_by_id={"c2": "[2]"})
    assert live.code_tests({"id": "c1", "tests": "[1]"}) == "[1]"
    assert live.code_tests({"id": "c2"}) == "[2]"
    assert live.code_tests({"id": "c3", "public_tests": "[3]"}) == "[3]"
    with pytest.raises(KeyError):
        live.code_tests({"id": "c4"})


class _OldGradeEnv:
    """A LiveEnv stand-in as before GradeError: code rows fail with a bare KeyError: 'tests' (failed, not invalid);
    the rest are right when their number is even. Wall seconds differ per question, as on the instance."""
    def __init__(self, budget):
        from flotilla.rl.env import LiveEnv
        self.budget, self.live = budget, LiveEnv("http://unused", ROUTES, budget, grade=lambda it, a: a == "4")

    def has(self, qid, route):
        return True

    def run(self, q, route):
        n = int(q["id"].split("-")[1])
        if q["task_type"] == "code":
            self.budget.charge(10.0 + n)
            raise KeyError("tests")
        return self.live.record(q, {"final_answer": "4" if n % 2 == 0 else "5", "wall_seconds": 10.0 + n,
                                    "tokens_out": 100 + n, "tokens_in": 50}, 10.0 + n)


def test_invalid_runs_leave_every_window_stat_and_the_reference_and_old_ones_are_invalidated_after_the_fact(tmp_path):
    """Checks a grading error (GradeError: a code row with no tests) is logged invalid and left out of the window's accuracy, costs, picks and the always-deep reference; and invalidate, run on two stage-1 windows where code runs failed with a bare KeyError: 'tests', marks them invalid in runs.jsonl, drops them from the reference and recomputes each window's accuracy, reward, costs and reference from what is left (checked against runs.jsonl), leaving the heads' data unchanged.
    Guards against: ungradable runs counting as wrong answers in the stage gate and the reported numbers."""
    from flotilla.rl.env import LiveEnv
    env, X = _fake_env(80)
    ids = env["ids"][:40]
    stream = [{"id": f"{i}", "question": "2+2", "task_type": "code" if k % 4 == 1 else "math", "ground_truth": "4"}
              for k, i in enumerate(ids)]
    Xs = {f"{i}": X[i] for i in ids}
    srv, url = _stand_in_api()
    try:
        live = LiveEnv(url, ROUTES, Budget(1e9, 1.0), grade=lambda it, ans: ans == "4")
        new = lr.Learner(Policy(ROUTES), live, stream[:20], Xs, str(tmp_path / "new"), window=20, ref_frac=0.25,
                         auto_decision="next", concurrency=4)
        m = new.step_window()
    finally:
        srv.shutdown()
    runs = [json.loads(l) for l in open(tmp_path / "new" / "runs.jsonl")]
    bad = [r for r in runs if r.get("invalid")]
    assert len(bad) == 5 and all(r["task_type"] == "code" and r["error"].startswith("GradeError") for r in bad)
    assert m["invalid"] == 5 and m["accuracy"] == 100.0 and m["n_policy"] + len(new.state["ref"]) == 15
    assert all(e["correct"] for e in new.state["ref"])

    rows = [{**r, "id": f"q-{k}"} for k, r in enumerate(stream)]
    Xq = {f"q-{k}": X[i] for k, i in enumerate(ids)}
    old = lr.Learner(Policy(ROUTES), _OldGradeEnv(Budget(1e9, 1.0)), rows, Xq, str(tmp_path / "old"), window=20,
                     ref_frac=0.25, auto_decision="next", concurrency=4)
    old.step_window()
    old.step_window()
    rd = tmp_path / "old"
    before = [json.loads(l) for l in open(rd / "runs.jsonl")]
    assert sum(1 for r in before if r.get("failed")) == 10 and not any(r.get("invalid") for r in before)
    n_obs = sum(len(d) for d in old.policy.data.values())
    import joblib
    blob = joblib.load(rd / "checkpoints" / "latest.joblib")      # as on the instance: reference entries had no id
    blob["state"]["ref"] = [{k: v for k, v in e.items() if k != "id"} for e in blob["state"]["ref"]]
    joblib.dump(blob, rd / "checkpoints" / "latest.joblib")
    s = lr.invalidate(str(rd), "KeyError: 'tests'")
    assert s["invalidated"] == 10 and s["failed_reference_left"] == 0 and s["reference"] + s["policy"] == 10
    st = joblib.load(rd / "checkpoints" / "latest.joblib")
    assert sum(len(d) for d in st["policy"].data.values()) == n_obs
    after = [json.loads(l) for l in open(rd / "runs.jsonl")]
    assert sum(1 for r in after if r.get("invalid")) == 10
    ref = st["state"]["ref"]
    assert all(e["cost_tokens"] > 0 for e in ref)
    for m in st["state"]["history"]:
        w = m["window"]
        ok = [r for r in after if r["window"] == w and not r.get("invalid")]
        rw = [e for e in ref if e["window"] == w]
        n_pol = len(ok) - len(rw)
        assert m["n_policy"] == n_pol
        assert m["accuracy"] == pytest.approx(100 * (sum(r["correct"] for r in ok) - sum(e["correct"] for e in rw))
                                              / n_pol, abs=0.01)
        assert m["cost_s"] == pytest.approx((sum(r["wall_seconds"] for r in ok) - sum(e["cost_s"] for e in rw))
                                            / n_pol, abs=0.01)
        ra = [e for e in ref if e["window"] <= w]
        assert m["always_deep_accuracy"] == pytest.approx(100 * sum(e["correct"] for e in ra) / len(ra), abs=0.01)
    sw = st["state"]["stage_windows"]
    assert (st["state"]["stage_best"], st["state"]["since_best"]) == lr.replay_stage_best(sw)
    assert lr.replay_stage_best([{"accuracy": a} for a in (88.89, 79.71, 80.0, 72.0)]) == (
        pytest.approx((88.89 + 79.71) / 2), 2)
    met = [json.loads(l) for l in open(rd / "metrics.jsonl")]
    assert [x["accuracy"] for x in met] == [x["accuracy"] for x in st["state"]["history"]]
    assert lr.invalidate(str(rd), "KeyError: 'tests'") == {"invalidated": 0}


_STALL = """
import sys, time
sys.path[:0] = [{root!r}, {tests!r}]
import test_rl as T
from flotilla.rl import learner as lr
from flotilla.rl.env import Budget
env, X = T._fake_env(40)
stream = [{{"id": i, "task_type": "math"}} for i in env["ids"][:12]]
pol = lr.offline_policy(env, X, env["train_ids"], seed=1)
if {hang}:
    pol.fit = lambda: time.sleep(30)      # the main thread stuck mid-window
l = lr.Learner(pol, T._SlowEnv(env, Budget(1e9, 1.0), sleep_s=0.01), stream, X, {rd!r}, window=12, ref_frac=0,
               auto_decision="next", concurrency=4, stall_s=1.5)
l.run(max_windows=1)
time.sleep(3)                              # after the run: serving the monitor is not a stall
print("finished")
"""


@pytest.mark.parametrize("hang", [True, False])
def test_the_stall_watchdog_dumps_every_threads_stack_and_exits_1_when_the_learner_stops_making_progress(tmp_path, hang):
    """Checks --stall-s: with the main thread stuck (a refit that never returns), the learner prints every thread's stack and exits 1 within seconds, so systemd restarts it from its checkpoint; a learner that keeps finishing questions, then idles after its run, is never killed.
    Guards against: the learner hanging for 16 hours with the GPU idle and nothing in the logs (2026-12-13)."""
    import subprocess
    root = Path(__file__).resolve().parents[1]
    code = _STALL.format(root=str(root), tests=str(root / "tests"), rd=str(tmp_path), hang=hang)
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    if hang:
        assert p.returncode == 1 and "Timeout" in p.stderr and "most recent call first" in p.stderr
        assert "finished" not in p.stdout
    else:
        assert p.returncode == 0 and "finished" in p.stdout, p.stderr[-2000:]


def test_live_weighting_calibration_stratified_reference_and_recalibrate(tmp_path):
    """Checks the 2026-12-13 corrections: offline rows share a total weight that follows the live count (floor, full, shrinking to a quarter at 300 live rows); calibration learns stacked logit offsets from live rows so an overconfident route on a harder live task type is pulled down to its live accuracy; the reference slice keeps the window's task mix; stage 2's step 1 is the router's; recalibrate tags an old checkpoint's live rows, undoes a fresh move to stage 2 and restarts stage 1's gate for 3 windows.
    Guards against: the stage-1 failure of the first live windows (heads fit almost only on the easier offline pool, deep predicted 90% right on live math where it got 62%)."""
    import joblib
    from flotilla.rl import policy as P
    assert P.offline_total(0) == P.OFF_FLOOR and P.offline_total(80) == 80 and P.offline_total(400) == 100
    w = P.row_weights([False] * 100 + [True] * 300)
    assert abs(w[:100].sum() - 75) < 1e-9 and (w[100:] == 1).all()
    rng = np.random.default_rng(0)
    pol = Policy(["deep", "fast"], lam=0.0)
    for k in range(400):        # offline: deep right 90% everywhere
        pol.observe(rng.normal(size=4), "deep", {"correct": rng.random() < 0.9, "cost": 1.0})
        pol.observe(rng.normal(size=4), "fast", {"correct": rng.random() < 0.5, "cost": 1.0})
    for k in range(120):        # live math: deep right 60%
        pol.observe(rng.normal(size=4), "deep", {"correct": rng.random() < 0.6, "cost": 1.0, "task_type": "math"},
                    live=True)
    pol.fit()
    before = np.mean([pol.route_scores(rng.normal(size=4), explore=False, task="math")["deep"][2] for _ in range(50)])
    pol.live_weighting = pol.calibrate = True
    pol.fit()
    after = np.mean([pol.route_scores(rng.normal(size=4), explore=False, task="math")["deep"][2] for _ in range(50)])
    live_acc = np.mean([t[1] for t in pol.data["deep"] if t[3]])
    assert before > 0.75 and abs(after - live_acc) < 0.08 and pol.cal["*"]["math"] < 0
    probs = pol.pick_probs(rng.normal(size=4), task="math")
    assert abs(sum(probs.values()) - 1) < 1e-9
    qs = [{"id": f"q{i}", "task_type": ["math", "code", "code", "instruction"][i % 4]} for i in range(100)]
    ref = lr.stratified_ref(qs, 25, __import__("random").Random(1))
    from collections import Counter
    assert len(ref) == 25 and Counter(qs[i]["task_type"] for i in ref) == {"code": 13, "math": 6, "instruction": 6}
    env, X = _fake_env(60)
    learn = lr.Learner(lr.offline_policy(env, X, env["train_ids"]), ReplayEnv(env, Budget(100, 1.0)), [], X,
                       str(tmp_path / "s2"))
    learn.state["stage"] = 2
    learn.log_props = True
    out = learn.answer({"id": "q1", "task_type": "math"}, [])
    assert "propensity" in out and out["propensity"] == out["pick_probs"][out["step1"]]
    # recalibrate on a pre-2026-12-13 style checkpoint: rows without live flags, then a fresh move to stage 2
    rd = tmp_path / "rc"
    (rd / "checkpoints").mkdir(parents=True)
    old = lr.offline_policy(env, X, env["train_ids"])
    old.data = {r: [t[:3] for t in d] for r, d in old.data.items()}
    old.flip_data = [t[:2] for t in old.flip_data]
    runs = []
    for i in env["ids"][40:60]:
        rec = ReplayEnv(env, Budget(100, 1.0)).run({"id": i}, "deep")
        rec.update(id=i, route="deep", task_type="math", window=1, cost_tokens=rec["cost"])
        old.observe(np.asarray(X[i]), "deep", rec)
        old.data["deep"][-1] = old.data["deep"][-1][:3]
        old.flip_data[-1] = old.flip_data[-1][:2]
        runs.append(rec)
    (rd / "runs.jsonl").write_text("".join(json.dumps(r, default=str) + "\n" for r in runs))
    (rd / "metrics.jsonl").write_text("")
    st = {"pos": 20, "window": 1, "stage": 2, "stage_windows": [], "history": [{"window": 1, "stage": 1}],
          "done": False, "ref": [], "paired": [], "questions_done": 20, "last_decision": "moved to stage 2"}
    joblib.dump({"policy": old, "state": st, "budget_seconds": 0.0, "rng": __import__("random").Random(0).getstate()},
                rd / "checkpoints" / "latest.joblib")
    rep = lr.recalibrate(str(rd))
    blob = joblib.load(rd / "checkpoints" / "latest.joblib")
    s = blob["state"]
    assert rep["undid_stage_2"] and s["stage"] == 1 and s["min_windows"] == 3 and s["ref_from_window"] == 2
    assert s["ref_stratified"] and rep["rows"]["deep"] == {"offline": 60, "live": 20}
    assert blob["policy"].live_weighting and blob["policy"].calibrate and (rd / "checkpoints" / "latest.joblib.before-calibrate").exists()


def test_three_way_stage_escalates_up_to_twice_and_switch_stage_keeps_the_runs_state(tmp_path):
    """Checks stage 5 (research's three-way chain, 2026-12-15): step 3 is the flip model's decision on step 2's answer, to a route not yet run, never a forced vote; step-3 outcomes are counted against step 2; switch-stage puts an earlier checkpoint's policy under the run's own state (window, stream position, reference) and stop_usd becomes the stage's budget stop; stage 5 is the last stage for the auto rules.
    Guards against: a third step that reruns a route, a switch that restarts the window count or the stream, or a last stage that moves past itself."""
    env, X = _fake_env()
    run = tmp_path / "run"
    stream = [{"id": i, "task_type": "math"} for i in env["ids"][80:200]]
    pol = lr.offline_policy(env, X, env["train_ids"], seed=3)
    pol.lam = 0.0          # free escalations: step 3 happens often enough to check
    learn = lr.Learner(pol, ReplayEnv(env, Budget(1e9, 1.0)), stream, X, str(run), window=20, ref_frac=0.2,
                       auto_decision=lr.auto_rules, seed=3)
    learn.state["stage"] = 3
    learn.run(max_windows=2)
    early = run / "checkpoints" / "w0001.joblib"
    out = lr.switch_stage(str(run), str(early), stop_usd=147.0)
    assert out["window"] == 2 and out["pos"] == 40 and out["stage"] == lr.THREE_WAY
    d = [json.loads(l) for l in open(run / "decisions.jsonl")]
    assert d[-1]["kind"] == "switch_stage" and d[-1]["policy_from"] == "w0001.joblib"
    l2 = lr.Learner(Policy(ROUTES), ReplayEnv(env, Budget(1e9, 1.0)), stream, X, str(run), window=20, ref_frac=0.2,
                    auto_decision=lr.auto_rules, seed=3)
    l2.restore()
    assert l2.state["stage"] == 5 and l2.state["window"] == 2 and l2.state["budget_stop_usd"] == 147.0
    l2.policy.lam = 0.0
    rows = l2.run(max_windows=4)
    assert [r["window"] for r in rows[-4:]] == [3, 4, 5, 6] and all(r["stage"] == 5 for r in rows[-4:])
    chains = [json.loads(l) for l in open(run / "chains.jsonl") if json.loads(l)["stage"] == 5]
    three = [c for c in chains if c["step3"] not in (None, "stop")]
    assert three, "no step 3 in 80 questions"
    for c in three:
        assert c["step2"] != "stop" and len({c["step1"], c["step2"], c["step3"]}) == 3 and c["final"] == c["step3"]
    assert all(c["step2"] == "stop" and c["step3"] is None for c in chains if c["step2"] == "stop")
    for r in rows[-4:]:
        w3 = [c for c in three if c["window"] == r["window"]]
        assert r["step3_fixed"] == sum(not c["step2_correct"] and c["correct"] for c in w3)
        assert r["step3_broke"] == sum(c["step2_correct"] and not c["correct"] for c in w3)
        assert sum(r[f"step3_{k}"] for k in ("fixed", "broke", "wasted", "both_wrong")) == len(w3)
    runs = [json.loads(l) for l in open(run / "runs.jsonl") if json.loads(l)["stage"] == 5]
    per = {}
    for x in runs:
        per.setdefault((x["window"], x["id"]), []).append(x["route"])
    assert all(len(v) == len(set(v)) <= 3 for v in per.values())
    assert lr.auto_rules("stage 5 stopped: accuracy fell 3 windows in a row", False, 5)[0] == "repeat"
    l2.next_stage("stage 5 levelled off")
    assert l2.state["stage"] == 5
    assert lr.auto_rules("budget limit reached ($147.01 of $147.00) in stage 5", True, 5)[0] == "stop"


def test_final_test_is_paired_with_one_run_per_question_and_route_and_learns_nothing(tmp_path):
    """Checks the final comparison (flotilla.rl.final_test): fresh questions only (none in the run's logs or before its stream position), per_type of each task type, every policy and always-deep on the same questions with exploration off, each (question, route) run once and shared, no policy observing anything, and a summary with paired gaps.
    Guards against: a final test on questions a stage learned from, unpaired rows, or a test run that keeps training."""
    from flotilla.rl import final_test as ft
    env, X = _fake_env()
    for i in env["ids"]:
        env["task_type"][i] = "math" if int(i[1:]) % 2 else "code"
    run = tmp_path / "run"
    stream = [{"id": i, "task_type": env["task_type"][i]} for i in env["ids"][80:240]]
    pol = lr.offline_policy(env, X, env["train_ids"], seed=3)
    learn = lr.Learner(pol, ReplayEnv(env, Budget(1e9, 1.0)), stream, X, str(run), window=20, ref_frac=0.2,
                       auto_decision=lr.auto_rules, seed=3)
    learn.state["stage"] = 3
    learn.run(max_windows=2)
    lr.switch_stage(str(run), str(run / "checkpoints" / "w0001.joblib"))
    cp = run / "checkpoints"
    n_obs = {k: sum(len(v) for v in __import__("joblib").load(cp / f)["policy"].data.values())
             for k, f in (("s1", "w0001.joblib"), ("s5", "latest.joblib"))}
    calls = []

    class Counting(ReplayEnv):
        def run(self, q, route):
            calls.append((q["id"], route))
            return super().run(q, route)

    s = ft.run_test(str(run), stream, {"s1": cp / "w0001.joblib", "s3": cp / "w0002.joblib", "s5": cp / "latest.joblib"},
                    Counting(env, Budget(1e9, 1.0)), X, str(tmp_path / "ft"), per_type=10, concurrency=4)
    q = json.loads((tmp_path / "ft" / "questions.json").read_text())
    asked = {json.loads(l)["id"] for l in open(run / "runs.jsonl")}
    assert len(q["ids"]) == 20 and q["by_type"] == {"code": 10, "math": 10} and not set(q["ids"]) & asked
    assert all(i not in [x["id"] for x in stream[:40]] for i in q["ids"])
    assert len(calls) == len(set(calls)) and all((i, "deep") in calls for i in q["ids"])
    ans = [json.loads(l) for l in open(tmp_path / "ft" / "answers.jsonl")]
    assert {a["policy"] for a in ans} == {"s1", "s3", "s5", "deep"} and len(ans) == 80
    assert s["n_questions"] == 20 and set(s["rows"]) == {"s1", "s3", "s5", "deep"}
    for k in ("s1", "s3", "s5"):
        r = s["rows"][k]
        assert r["vs_deep"]["only_this"] - r["vs_deep"]["only_other"] == r["right"] - s["rows"]["deep"]["right"]
    assert all(a["step2"] in (None, "stop") for a in ans if a["policy"] == "s1")
    after = {k: sum(len(v) for v in __import__("joblib").load(cp / f)["policy"].data.values())
             for k, f in (("s1", "w0001.joblib"), ("s5", "latest.joblib"))}
    assert after == n_obs
    assert "| always-deep |" in (tmp_path / "ft" / "summary.md").read_text()
