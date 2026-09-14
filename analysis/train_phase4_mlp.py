#!/usr/bin/env python3
"""Train and evaluate the phase 4 MLP using only the Python standard library."""
import argparse
import hashlib
import json
import math
import random
from pathlib import Path


def load_rows(path):
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    rows = [row for row in rows if row.get("measurement_available")]
    if not rows:
        raise ValueError("dataset has no training-ready records")
    return rows


def grouped_split(rows, fraction, seed):
    groups = sorted({(r["workload"], r["ratio"], r["scenario"]) for r in rows})
    if len(groups) < 2:
        raise ValueError("grouped validation requires at least two workload/ratio/scenario groups")
    shuffled = groups[:]
    random.Random(seed).shuffle(shuffled)
    count = max(1, min(len(groups) - 1, round(len(groups) * fraction)))
    validation_groups = set(shuffled[:count])
    validation = [r for r in rows if (r["workload"], r["ratio"], r["scenario"]) in validation_groups]
    training = [r for r in rows if r not in validation]
    return training, validation, sorted(validation_groups)


def fit_scaler(matrix):
    means = [sum(row[j] for row in matrix) / len(matrix) for j in range(len(matrix[0]))]
    scales = []
    for j, mean in enumerate(means):
        variance = sum((row[j] - mean) ** 2 for row in matrix) / len(matrix)
        scales.append(math.sqrt(variance) or 1.0)
    return {"mean": means, "scale": scales}


def transform(matrix, scaler):
    return [[(value - scaler["mean"][j]) / scaler["scale"][j]
             for j, value in enumerate(row)] for row in matrix]


def init_model(sizes, rng):
    layers = []
    for fan_in, fan_out in zip(sizes, sizes[1:]):
        std = math.sqrt(2.0 / fan_in)
        weights = [[rng.gauss(0.0, std) for _ in range(fan_in)] for _ in range(fan_out)]
        layers.append({"weights": weights, "bias": [0.0] * fan_out})
    return layers


def forward(layers, vector):
    activations = [vector]
    preactivations = []
    for index, layer in enumerate(layers):
        z = [sum(w * x for w, x in zip(row, activations[-1])) + bias
             for row, bias in zip(layer["weights"], layer["bias"])]
        preactivations.append(z)
        activations.append(z if index == len(layers) - 1 else [max(0.0, value) for value in z])
    return activations, preactivations


def loss(layers, xs, ys):
    return sum(sum((p - y) ** 2 for p, y in zip(forward(layers, x)[0][-1], target))
               for x, target in zip(xs, ys) for y in [target]) / (len(xs) * len(ys[0]))


def gradients(layers, xs, ys):
    grads = [{"weights": [[0.0] * len(row) for row in layer["weights"]],
              "bias": [0.0] * len(layer["bias"])} for layer in layers]
    factor = 2.0 / (len(xs) * len(ys[0]))
    for x, target in zip(xs, ys):
        acts, zs = forward(layers, x)
        delta = [factor * (p - y) for p, y in zip(acts[-1], target)]
        for layer_index in range(len(layers) - 1, -1, -1):
            for out_index, value in enumerate(delta):
                grads[layer_index]["bias"][out_index] += value
                for in_index, activation in enumerate(acts[layer_index]):
                    grads[layer_index]["weights"][out_index][in_index] += value * activation
            if layer_index:
                delta = [sum(layers[layer_index]["weights"][out][inside] * delta[out]
                             for out in range(len(delta))) * (1.0 if zs[layer_index - 1][inside] > 0 else 0.0)
                         for inside in range(len(acts[layer_index]))]
    return grads


def adam_update(layers, grads, state, step, rate):
    beta1, beta2, epsilon = 0.9, 0.999, 1e-8
    for li, layer in enumerate(layers):
        for kind in ("weights", "bias"):
            values, gs = layer[kind], grads[li][kind]
            if kind == "weights":
                iterator = ((i, j) for i in range(len(values)) for j in range(len(values[i])))
            else:
                iterator = ((i, None) for i in range(len(values)))
            for i, j in iterator:
                gradient = gs[i][j] if j is not None else gs[i]
                key = (li, kind, i, j)
                m, v = state.get(key, (0.0, 0.0))
                m = beta1 * m + (1 - beta1) * gradient
                v = beta2 * v + (1 - beta2) * gradient * gradient
                change = rate * (m / (1 - beta1 ** step)) / (math.sqrt(v / (1 - beta2 ** step)) + epsilon)
                if j is None:
                    values[i] -= change
                else:
                    values[i][j] -= change
                state[key] = (m, v)


def predict(layers, xs, output_scaler):
    scaled = [forward(layers, x)[0][-1] for x in xs]
    return [[value * output_scaler["scale"][j] + output_scaler["mean"][j]
             for j, value in enumerate(row)] for row in scaled]


def metrics(actual, predicted, keys):
    result = {}
    for j, key in enumerate(keys):
        errors = [pred[j] - row[j] for row, pred in zip(actual, predicted)]
        result[key] = {"mae": sum(abs(x) for x in errors) / len(errors),
                       "rmse": math.sqrt(sum(x * x for x in errors) / len(errors))}
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--config", type=Path, default=Path("configs/phase4_mlp.json"))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    rows = load_rows(args.dataset)
    training, validation, validation_groups = grouped_split(
        rows, config["validation_fraction"], config["seed"])
    feature_keys, label_keys = config["feature_keys"], config["label_keys"]
    raw_x = [[float(r["features"][key]) for key in feature_keys] for r in training]
    raw_y = [[float(r["label"][key]) for key in label_keys] for r in training]
    val_x_raw = [[float(r["features"][key]) for key in feature_keys] for r in validation]
    val_y = [[float(r["label"][key]) for key in label_keys] for r in validation]
    input_scaler, output_scaler = fit_scaler(raw_x), fit_scaler(raw_y)
    xs, ys = transform(raw_x, input_scaler), transform(raw_y, output_scaler)
    val_x = transform(val_x_raw, input_scaler)
    model = init_model(config["architecture"], random.Random(config["seed"]))
    state, history = {}, []
    for epoch in range(1, config["epochs"] + 1):
        adam_update(model, gradients(model, xs, ys), state, epoch, config["learning_rate"])
        if epoch == 1 or epoch % config["evaluation_interval"] == 0:
            history.append({"epoch": epoch, "train_mse_scaled": loss(model, xs, ys),
                            "validation_mse_scaled": loss(model, val_x, transform(val_y, output_scaler))})
    predictions = predict(model, val_x, output_scaler)
    baseline = [output_scaler["mean"][:] for _ in validation]
    bounds = config["output_bounds"]
    clipped = sum(any(value < bounds[key][0] or value > bounds[key][1]
                      for key, value in zip(label_keys, row)) for row in predictions)
    dataset_hash = hashlib.sha256(args.dataset.read_bytes()).hexdigest()
    checkpoint = {"format": "phase4-mlp-json-v1", "architecture": config["architecture"],
                  "feature_keys": feature_keys, "label_keys": label_keys, "layers": model,
                  "input_scaler": input_scaler, "output_scaler": output_scaler,
                  "output_bounds": bounds, "seed": config["seed"], "dataset_sha256": dataset_hash}
    report = {"dataset": str(args.dataset.resolve()), "dataset_sha256": dataset_hash,
              "records": len(rows), "training_records": len(training),
              "validation_records": len(validation), "validation_groups": [list(g) for g in validation_groups],
              "training_groups": [list(g) for g in sorted({(r['workload'], r['ratio'], r['scenario']) for r in training})],
              "metrics": metrics(val_y, predictions, label_keys),
              "mean_baseline_metrics": metrics(val_y, baseline, label_keys),
              "clipped_predictions": clipped, "history": history,
              "limitations": ["Only six socket0 groups and five repeats per group are available.",
                              "A single grouped holdout is diagnostic, not a robust generalization estimate."]}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "parampredictor.pt").write_text(json.dumps(checkpoint, indent=2, sort_keys=True) + "\n")
    (args.output_dir / "scaler.json").write_text(json.dumps({"input": input_scaler, "output": output_scaler}, indent=2) + "\n")
    (args.output_dir / "training-curve.json").write_text(json.dumps(history, indent=2) + "\n")
    (args.output_dir / "evaluation.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output_dir": str(args.output_dir), "validation_groups": report["validation_groups"],
                      "metrics": report["metrics"]}, sort_keys=True))


if __name__ == "__main__":
    main()
