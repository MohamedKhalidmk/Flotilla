#!/bin/bash
# Trillium twin of scripts/fir/lme_job.sbatch (2026-11-27): LongMemEval GPU job, optional GRAFT setup, then
# scripts/trillium/job.sbatch with the command. Identical to the Fir script except for paths:
#   - GRAFT's code is $SCRATCH/sgar/SGAR and its venv archive $SCRATCH/sgar/venv.tar (Trillium has no ~/projects or
#     ~/scratch links; home and /project are read-only on compute nodes, so GRAFT lives on scratch);
#   - node-local folder: $SLURM_TMPDIR, else /dev/shm/lme-$SLURM_JOB_ID (Trillium nodes have no local disk).
# Submit from trig-login01 with --export=ALL,... (Trillium drops the environment otherwise):
#   sbatch --gpus-per-node=h100:1 ... --export=ALL,GRAFT=1 scripts/trillium/lme_job.sbatch python -m ...
#SBATCH --account=def-sylu
#SBATCH --nodes=1
#SBATCH --output=%x-%j.out
set -euo pipefail
CODE=/project/def-sylu/khaledmk/flotilla
SGAR=${GRAFT_SRC:-$SCRATCH/sgar/SGAR}
SGAR_SCRATCH=$SCRATCH/sgar
export FLOTILLA_GRAFT_CACHE=${FLOTILLA_GRAFT_CACHE:-$SCRATCH/flotilla/lme/graft_cache}
if [[ "${GRAFT:-0}" == 1 ]]; then
  T=${SLURM_TMPDIR:-/dev/shm/lme-$SLURM_JOB_ID}
  [[ -z "${SLURM_TMPDIR:-}" ]] && mkdir -p "$T" && export SLURM_TMPDIR="$T"  # job.sbatch then uses it for its caches too
  t0=$(date +%s); L="$SLURM_TMPDIR/SGAR"; mkdir -p "$L"
  (cd "$SGAR" && tar cf - --warning=no-file-changed --exclude='./*.out' --exclude=./.venv --exclude=./envs \
     --exclude=./results --exclude=./data --exclude=./.git . || [[ $? == 1 ]]) | tar xf - -C "$L"
  for d in results data envs; do [[ -e "$SGAR/$d" ]] && ln -sfn "$SGAR/$d" "$L/$d"; done
  tar xf "$SGAR_SCRATCH/venv.tar" -C "$L"
  # GRAFT's module environment, captured in a subshell (readonly variables left out)
  ( module --force purge >/dev/null 2>&1 || true
    module load StdEnv/2023 gcc python/3.12 arrow/25.0.0
    export -p | grep -v -E '^declare -[a-zA-Z]*r' > "$SLURM_TMPDIR/graft.env"
    # GRAFT's gateway needs openai for its local vLLM backend; the packed venv lacks it (Qwen job 28252727 failed on it)
    "$L/.venv/bin/python" -c "import openai" 2>/dev/null || "$L/.venv/bin/python" -m pip install -q --no-index openai \
      || echo "WARNING: openai not installable into GRAFT's venv; GRAFT on Qwen will fail" )
  cat > "$SLURM_TMPDIR/graft_python" <<WRAP
#!/bin/bash
P="\${PYTHONPATH:-}"; source "$SLURM_TMPDIR/graft.env"; export PYTHONPATH="\$P"
export HF_HOME="$SCRATCH/flotilla/hf" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
exec "$L/.venv/bin/python" "\$@"
WRAP
  chmod +x "$SLURM_TMPDIR/graft_python"
  export GRAFT_REPO="$L" GRAFT_PYTHON="$SLURM_TMPDIR/graft_python" GRAFT_COMMIT="${GRAFT_COMMIT:-unknown}"
  (cd "$L" && PYTHONPATH="$L" "$GRAFT_PYTHON" -c "import torch, openai, my_method.agent, eval.methods, baselines.claude_gateway.server; print('[graft] imports ok, cuda', torch.cuda.is_available())") || { echo "[graft] env broken"; exit 3; }
  echo "[graft] code and venv on $SLURM_TMPDIR in $(( $(date +%s) - t0 )) s; commit $GRAFT_COMMIT; cache $FLOTILLA_GRAFT_CACHE"
fi
# Trillium compute nodes have no internet: outside connections hang until they time out (as in GRAFT's
# scripts/trillium/common.sh, nltk.download in memoryagentbench's utils stalled ~8 min per process). Point web traffic
# at a closed local port so it fails at once; every server here is on 127.0.0.1, which is exempt.
export http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 \
       no_proxy=127.0.0.1,localhost NO_PROXY=127.0.0.1,localhost
exec bash "$CODE/scripts/trillium/job.sbatch" "$@"
