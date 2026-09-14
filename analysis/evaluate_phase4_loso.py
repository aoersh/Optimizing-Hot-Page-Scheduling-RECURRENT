#!/usr/bin/env python3
"""Evaluate the phase 4 MLP with leave-one-scenario-out cross-validation."""
import argparse
import json
import math
import random
from pathlib import Path

from train_phase4_mlp import (adam_update, fit_scaler, gradients, init_model,
                              load_rows, metrics, predict, transform)


def group_key(row):
    return row["workload"], row["ratio"], row["scenario"]


def aggregate(actual, predicted, baseline, keys):
    model_metrics = metrics(actual, predicted, keys)
    baseline_metrics = metrics(actual, baseline, keys)
    return {
        "metrics": model_metrics,
        "mean_baseline_metrics": baseline_metrics,
        "outputs_better_than_baseline": sum(
            model_metrics[key]["mae"] < baseline_metrics[key]["mae"] for key in keys),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--config", type=Path, default=Path("configs/phase4_mlp.json"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    rows = load_rows(args.dataset)
    groups = sorted({group_key(row) for row in rows})
    if len(groups) < 2:
        parser.error("LOSO evaluation requires at least two groups")
    feature_keys, label_keys = config["feature_keys"], config["label_keys"]
    feature_stats = {}
    for key in feature_keys:
        values = [float(row["features"][key]) for row in rows]
        mean = sum(values) / len(values)
        feature_stats[key] = {"mean": mean,
                              "standard_deviation": math.sqrt(sum(
                                  (value - mean) ** 2 for value in values) / len(values)),
                              "minimum": min(values), "maximum": max(values)}
    evaluation_epochs = sorted(set([config["epochs"]] + list(
        range(config["evaluation_interval"], config["epochs"] + 1,
              config["evaluation_interval"]))))
    by_epoch = {epoch: {"actual": [], "predicted": [], "baseline": []}
                for epoch in evaluation_epochs}
    folds = []
    for fold_index, held_out in enumerate(groups):
        training = [row for row in rows if group_key(row) != held_out]
        validation = [row for row in rows if group_key(row) == held_out]
        raw_x = [[float(row["features"][key]) for key in feature_keys] for row in training]
        raw_y = [[float(row["label"][key]) for key in label_keys] for row in training]
        val_raw_x = [[float(row["features"][key]) for key in feature_keys] for row in validation]
        val_y = [[float(row["label"][key]) for key in label_keys] for row in validation]
        input_scaler, output_scaler = fit_scaler(raw_x), fit_scaler(raw_y)
        xs, ys = transform(raw_x, input_scaler), transform(raw_y, output_scaler)
        val_x = transform(val_raw_x, input_scaler)
        model = init_model(config["architecture"], random.Random(config["seed"] + fold_index))
        state = {}
        fold_epochs = {}
        for epoch in range(1, config["epochs"] + 1):
            adam_update(model, gradients(model, xs, ys), state, epoch, config["learning_rate"])
            if epoch in by_epoch:
                predictions = predict(model, val_x, output_scaler)
                baseline = [output_scaler["mean"][:] for _ in validation]
                by_epoch[epoch]["actual"].extend(val_y)
                by_epoch[epoch]["predicted"].extend(predictions)
                by_epoch[epoch]["baseline"].extend(baseline)
                fold_epochs[str(epoch)] = aggregate(val_y, predictions, baseline, label_keys)
        folds.append({"held_out_group": list(held_out), "records": len(validation),
                      "epochs": fold_epochs})
    epoch_results = {str(epoch): aggregate(values["actual"], values["predicted"],
                                            values["baseline"], label_keys)
                     for epoch, values in by_epoch.items()}
    best_epoch = min(evaluation_epochs, key=lambda epoch: sum(
        epoch_results[str(epoch)]["metrics"][key]["mae"] /
        max(epoch_results[str(epoch)]["mean_baseline_metrics"][key]["mae"], 1e-12)
        for key in label_keys) / len(label_keys))
    report = {
        "records": len(rows), "groups": len(groups), "folds": folds,
        "feature_statistics": feature_stats,
        "constant_features": [key for key, stats in feature_stats.items()
                              if stats["standard_deviation"] == 0.0],
        "evaluation_epochs": epoch_results, "selected_diagnostic_epoch": best_epoch,
        "selection_rule": "lowest mean per-output MAE divided by mean-baseline MAE",
        "fixed_200_epoch_result": epoch_results[str(config["epochs"])],
        "diagnostic_epoch_result": epoch_results[str(best_epoch)],
        "limitations": [
            "Each fold contains only five repeated records from one held-out scenario.",
            "The diagnostic epoch is selected on cross-validation and is not an independent test result."
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"groups": len(groups), "selected_diagnostic_epoch": best_epoch,
                      "fixed_200_epoch_result": report["fixed_200_epoch_result"],
                      "diagnostic_epoch_result": report["diagnostic_epoch_result"]}, sort_keys=True))


if __name__ == "__main__":
    main()
