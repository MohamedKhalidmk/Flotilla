"""The final benchmark on Modal (2026-12-20): one L40S running vLLM 0.32.0 with the L40S live run's flags
(terraform profile l40s: 131,072 context so the full 32,768-token output fits, KV cache 24e9 bytes, the Fir parsers),
the same route API (flotilla-deploy aws/instance/route_api) and flotilla.rl.bench_test, 8 questions in flight.

    modal run scripts/modal/bench_app.py::fetch          # weights, the stage-3 policy and bge-small into the volume
    modal run --detach scripts/modal/bench_app.py --prior-usd X --stop-new-usd Y --hard-stop-usd Z

The HF token goes to the containers as an ephemeral secret built from the local HF login: never in a file, log or
argument. The route API's traces go to the container's own /tmp (gone with it); only flotilla.rl.bench_test's logs
(no GPQA text) reach the volume.
"""
import os
import subprocess
import time
import urllib.request

import modal

from pathlib import Path

_up = Path(__file__).resolve().parents     # in the container this file is /root/bench_app.py: no parents[2]
FL = os.environ.get("FLOTILLA_DIR", str(_up[min(2, len(_up) - 1)]))     # this checkout
RA = os.environ.get("ROUTE_API_DIR", str(Path(FL).parent / "flotilla-deploy-aws/aws/instance/route_api"))
WEIGHTS = "mohamedkhaledmk7/qwen3.8-27b-w4a16-flotilla"
STREAM = "mohamedkhaledmk7/flotilla-rl-stream"
POLICY = "runs/l40s-live-rl-2026-12/policies/s3_stage3_w0025.joblib"
ENCODER = "BAAI/bge-small-en-v1.5"
VLLM_ARGS = ("--max-model-len 131072 --kv-cache-memory 24000000000 --max-num-seqs 256 --limit-mm-per-prompt.image 0 "
             "--limit-mm-per-prompt.video 0 --safetensors-load-strategy=prefetch --reasoning-parser qwen3 "
             "--enable-auto-tool-choice --tool-call-parser qwen3_coder")
CPU, MEM_MIB = 4, 40960
# modal.com/pricing (2026-12-20): L40S $0.000553/s, CPU $0.0000131/core/s, memory $0.00000222/GiB/s
USD_PER_HOUR = round(3600 * (0.000553 + CPU * 0.0000131 + MEM_MIB / 1024 * 0.00000222), 4)

app = modal.App("flotilla-bench")
vol = modal.Volume.from_name("flotilla-bench", create_if_missing=True)


def _hf_secret():
    if modal.is_local():
        from pathlib import Path   # the local HF login's token file (huggingface_hub.get_token's default place)
        f = Path(os.environ.get("HF_HOME", Path.home() / ".cache/huggingface")) / "token"
        tok = f.read_text().strip() if f.exists() else None
        assert tok, "no local HF login"
        return modal.Secret.from_dict({"HF_TOKEN": tok})
    return modal.Secret.from_dict({})


hf = _hf_secret()

image = (
    modal.Image.from_registry("vllm/vllm-openai:v0.32.0")
    .entrypoint([])
    .run_commands("which -a python python3 vllm uv || true; python3 --version; head -1 \"$(which vllm)\"",
                  "ln -sf \"$(which python3)\" /usr/local/bin/python && python --version",
                  "python3 -m pip install -q uv || pip install -q uv")
    .add_local_file(f"{RA}/requirements.txt", "/tmp/api-req.txt", copy=True)
    .run_commands(
        "uv venv /opt/apienv --python 3.12",
        "uv pip install --python /opt/apienv/bin/python torch --index-url https://download.pytorch.org/whl/cpu",
        "uv pip install --python /opt/apienv/bin/python -r /tmp/api-req.txt datasets",
        "/opt/apienv/bin/python -c \"import nltk; nltk.download('punkt', quiet=True); "
        "nltk.download('punkt_tab', quiet=True)\"")
    .env({"PYTHONUNBUFFERED": "1", "HF_HOME": "/vol/hf"})
    .add_local_dir(FL, "/opt/flotilla", ignore=[".git", "experiments", "results", "reports", "docs", ".venv",
                                                "**/__pycache__"])
    .add_local_dir(RA, "/opt/route_api", ignore=["**/__pycache__"])
)


@app.function(image=image, volumes={"/vol": vol}, secrets=[hf], cpu=2, memory=4096, timeout=3600)
def fetch():
    from huggingface_hub import hf_hub_download, snapshot_download
    tok = os.environ["HF_TOKEN"]
    w = "/vol/weights"
    if not os.path.exists(f"{w}/.complete"):
        snapshot_download(WEIGHTS, local_dir=w, token=tok)
        if os.path.exists(f"{w}/SHA256SUMS"):
            subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=w, check=True)
        open(f"{w}/.complete", "w").close()
    hf_hub_download(STREAM, POLICY, repo_type="dataset", local_dir="/vol/policy", token=tok)
    snapshot_download(ENCODER)
    vol.commit()
    out = subprocess.run(["du", "-sh", w, "/vol/policy", "/vol/hf"], capture_output=True, text=True).stdout
    print(out)
    return out


def _get(url: str, timeout: float = 5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:   # noqa: BLE001
        return False


def _tail(path: str, keep=("ERROR", "Error", "Traceback", "startup complete", "Avg prompt throughput", "KV cache",
                           "Maximum concurrency", "Loading weights took")) -> str:
    """Status lines of a log (never request contents)."""
    try:
        lines = open(path, errors="replace").read().splitlines()
    except OSError:
        return ""
    return "\n".join(l[:300] for l in lines if any(k in l for k in keep))[-3000:]


@app.function(image=image, gpu="L40S", cpu=CPU, memory=MEM_MIB, volumes={"/vol": vol}, secrets=[hf],
              timeout=13 * 3600)
def bench(prior_usd: float, stop_new_usd: float, hard_stop_usd: float, samples: int = 4, tag: str = "modal-bench",
          resume_tag: str = ""):
    t0 = time.time()
    spent = lambda: prior_usd + (time.time() - t0) / 3600 * USD_PER_HOUR   # noqa: E731
    env = {**os.environ}
    vlog, alog, dlog = open("/tmp/vllm.log", "w"), open("/tmp/api.log", "w"), open("/tmp/driver.log", "w")
    procs = {}
    procs["vllm"] = subprocess.Popen(["vllm", "serve", "/vol/weights", "--served-model-name", "qwen_w4a16", "--host",
                                      "127.0.0.1", "--port", "8001", *VLLM_ARGS.split()], env=env, stdout=vlog,
                                     stderr=subprocess.STDOUT)
    procs["api"] = subprocess.Popen(
        ["/opt/apienv/bin/uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8000"], cwd="/opt/route_api",
        env={**env, "PYTHONPATH": "/opt/flotilla:/opt/route_api", "DATA": "/tmp/data", "SERVED_NAME": "qwen_w4a16",
             "OD_USD_HOUR": str(USD_PER_HOUR), "GPU_PROFILE": "modal-l40s", "INSTANCE_TYPE": "modal-L40S",
             "FLOTILLA_REF": "rl-three-way+bench"}, stdout=alog, stderr=subprocess.STDOUT)
    status = {"usd_per_hour": USD_PER_HOUR}

    def stop_all():
        for p in procs.values():
            if p.poll() is None:
                p.terminate()
        for p in procs.values():
            try:
                p.wait(60)
            except subprocess.TimeoutExpired:
                p.kill()

    try:
        while not _get("http://127.0.0.1:8000/ready"):
            if procs["vllm"].poll() is not None or procs["api"].poll() is not None or spent() > hard_stop_usd \
                    or time.time() - t0 > 3600:
                status["error"] = "servers did not start"
                print(_tail("/tmp/vllm.log"), _tail("/tmp/api.log"), sep="\n", flush=True)
                return status
            time.sleep(15)
        status["ready_after_s"] = round(time.time() - t0)
        print(f"ready after {status['ready_after_s']} s, ${spent():.2f}\n{_tail('/tmp/vllm.log')}", flush=True)
        out = f"/vol/out/{tag}"
        procs["driver"] = subprocess.Popen(
            ["/opt/apienv/bin/python", "/opt/flotilla/scripts/modal/bench_driver.py", "--out", out, "--policy",
             f"/vol/policy/{POLICY}", "--prior-usd", f"{spent():.4f}", "--stop-new-usd", str(stop_new_usd),
             "--usd-per-hour", str(USD_PER_HOUR), "--samples", str(samples),
             *(["--resume", f"/vol/out/{resume_tag}/answers.jsonl"] if resume_tag else [])],
            env={**env, "PYTHONPATH": "/opt/flotilla"}, stdout=dlog, stderr=subprocess.STDOUT)
        last = 0.0
        while procs["driver"].poll() is None:
            time.sleep(20)
            if spent() >= hard_stop_usd:
                status["hard_stop"] = f"${spent():.2f} reached the hard stop ${hard_stop_usd:.2f}"
                procs["driver"].kill()
                break
            if procs["vllm"].poll() is not None:
                status["error"] = "vLLM exited"
                procs["driver"].kill()
                break
            if time.time() - last > 300:
                last = time.time()
                vol.commit()
                print(f"${spent():.2f}: " + open("/tmp/driver.log", errors="replace").read()[-400:], flush=True)
        status["driver_exit"] = procs["driver"].returncode
        status["driver_tail"] = open("/tmp/driver.log", errors="replace").read()[-6000:]
        return status
    finally:
        stop_all()
        status["spent_usd"] = round(spent(), 2)
        vol.commit()
        print(status, flush=True)


@app.local_entrypoint()
def main(prior_usd: float = 0.0, stop_new_usd: float = 25.8, hard_stop_usd: float = 27.8, samples: int = 4,
         tag: str = "modal-bench", resume_tag: str = ""):
    print(f"USD/h {USD_PER_HOUR}")
    s = bench.remote(prior_usd, stop_new_usd, hard_stop_usd, samples, tag, resume_tag)
    print({k: v for k, v in s.items() if k != "driver_tail"})
    print(s.get("driver_tail", ""))
