# Fir

Fir runs the same Slurm submit scripts as Nibi (`scripts/nibi/`, account def-yourgroup_gpu via `sbatch_opts.sh`) and the
same job script (`scripts/trillium/job.sbatch`, which finds the code under `~/projects/def-yourgroup` on Fir). Caches go to
node-local disk (`$SLURM_TMPDIR`).
