#!/usr/bin/env bash
# Segment one image on an HPC node with the Apptainer image of Bioimage Agent Studio (task_0008).
#
#   sbatch --export=ALL,BIA_REF=idr:6001240 deploy/slurm/segment.sbatch
#   sbatch --export=ALL,BIA_REF=file:demo/f2_synthetic.ome.tif,BIA_DEMO_DATA=1 deploy/slurm/segment.sbatch
#
# Settings (environment, all optional except BIA_REF):
#   BIA_REF        image reference: idr:<id>, zarr:https://..., or file:<path below BIA_WORK_DIR/data>
#   BIA_SIF        Apptainer image built from deploy/apptainer.def (default: ./bia-cuda.sif when it
#                  exists, else ./bia-cpu.sif)
#   BIA_WORK_DIR   host directory with runs/ (run store) and data/ (input images); default: the
#                  submit directory. Runs are immutable; prune them with `bia runs prune`.
#   BIA_ENGINE     cellpose (default), bioimageio or baseline
#   BIA_DEMO_DATA  1 = write the synthetic demo image F2 into data/ first (no input needed)
#   BIA_EXTRA_ARGS more `bia segment` options, e.g. "--channel 1 --level 2"
#
# The partition and GPU request below are site-specific; edit them or override them on the
# sbatch command line (for example `-p cpu --gres=none` for a CPU-only run of bia-cpu.sif).
#SBATCH --job-name=bia-segment
#SBATCH --partition=gpu
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=00:30:00
#SBATCH --output=bia-segment-%j.out

set -euo pipefail

: "${BIA_REF:?set BIA_REF to the image reference, e.g. sbatch --export=ALL,BIA_REF=idr:6001240 ...}"
work_dir="${BIA_WORK_DIR:-${SLURM_SUBMIT_DIR:-$PWD}}"
engine="${BIA_ENGINE:-cellpose}"
if [[ -n "${BIA_SIF:-}" ]]; then
  sif="$BIA_SIF"
elif [[ -f "$work_dir/bia-cuda.sif" ]]; then
  sif="$work_dir/bia-cuda.sif"
else
  sif="$work_dir/bia-cpu.sif"
fi
if [[ ! -f "$sif" ]]; then
  echo "Apptainer image $sif not found; build it with: apptainer build bia-cpu.sif deploy/apptainer.def" >&2
  exit 2
fi

container="apptainer"
if ! command -v "$container" > /dev/null 2>&1; then
  container="singularity"  # older sites ship the same runtime under its previous name
fi

mkdir -p "$work_dir/runs" "$work_dir/data"
bind="$work_dir/runs:/runs,$work_dir/data:/data"

gpu_flag=()
if [[ -n "${SLURM_GPUS_ON_NODE:-}${CUDA_VISIBLE_DEVICES:-}" ]]; then
  gpu_flag=(--nv)  # bind the host NVIDIA driver; a CPU image simply ignores the GPU
fi

# Unquoted on purpose: BIA_EXTRA_ARGS holds several options.
# shellcheck disable=SC2206
extra_args=(${BIA_EXTRA_ARGS:-})

# ${arr[@]+"${arr[@]}"}: an empty array is "unbound" under `set -u` in bash < 4.4 (RHEL 7 ships 4.2).
echo "bia-segment: job ${SLURM_JOB_ID:-local} on $(hostname), image $sif, ref $BIA_REF, engine $engine"
if [[ "${BIA_DEMO_DATA:-0}" == "1" ]]; then
  "$container" run ${gpu_flag[@]+"${gpu_flag[@]}"} --bind "$bind" "$sif" demo-data --json
fi
# --env overrides the image's own environment (BIA_DEVICE=auto selects the GPU only when CUDA works).
exec "$container" run ${gpu_flag[@]+"${gpu_flag[@]}"} --bind "$bind" --env "BIA_DEVICE=${BIA_DEVICE:-auto}" "$sif" \
  segment "$BIA_REF" --engine "$engine" ${extra_args[@]+"${extra_args[@]}"} --json
