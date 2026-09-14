#!/usr/bin/env python3
"""Load a phase 4 JSON checkpoint and produce executable migration parameters."""
import argparse
import json
import math
from pathlib import Path

from train_phase4_mlp import forward


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("features", type=Path)
    args = parser.parse_args()
    checkpoint = json.loads(args.checkpoint.read_text())
    features = json.loads(args.features.read_text())
    keys = checkpoint["feature_keys"]
    scaler = checkpoint["input_scaler"]
    vector = [(float(features[key]) - scaler["mean"][j]) / scaler["scale"][j]
              for j, key in enumerate(keys)]
    scaled = forward(checkpoint["layers"], vector)[0][-1]
    output_scaler = checkpoint["output_scaler"]
    raw = [value * output_scaler["scale"][j] + output_scaler["mean"][j]
           for j, value in enumerate(scaled)]
    result = {"raw": {}, "effective": {}, "clipped": {}}
    for key, value in zip(checkpoint["label_keys"], raw):
        if not math.isfinite(value):
            raise ValueError(f"non-finite prediction for {key}")
        low, high = checkpoint["output_bounds"][key]
        effective = int(round(min(high, max(low, value))))
        result["raw"][key] = value
        result["effective"][key] = effective
        result["clipped"][key] = value < low or value > high
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
