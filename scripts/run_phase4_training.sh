#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
dataset=${1:-/home/hjy/projects/HotPageScheduling-results/phase3-expanded-socket1-W21-dataset.jsonl}
output_dir=${2:-/home/hjy/projects/HotPageScheduling-results/phase4-expanded-socket1-W21}

python3 "$root/analysis/validate_phase3_dataset.py" "$dataset"
python3 "$root/analysis/train_phase4_mlp.py" "$dataset" \
    --config "$root/configs/phase4_mlp.json" --output-dir "$output_dir"
python3 "$root/analysis/evaluate_phase4_loso.py" "$dataset" \
    --config "$root/configs/phase4_mlp.json" --output "$output_dir/loso-evaluation.json"
