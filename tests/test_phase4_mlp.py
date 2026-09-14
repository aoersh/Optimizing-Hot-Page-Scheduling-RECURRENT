#!/usr/bin/env python3
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from analysis.train_phase4_mlp import grouped_split


ROOT = Path(__file__).resolve().parents[1]


class Phase4MlpTest(unittest.TestCase):
    def test_grouped_split_never_leaks_repeats(self):
        rows = [{"workload": workload, "ratio": ratio, "scenario": "s", "repeat": repeat}
                for workload in ("W21", "W23", "W27") for ratio in ("90:10", "75:25")
                for repeat in range(1, 6)]
        training, validation, _ = grouped_split(rows, 0.2, 7)
        train_groups = {(r["workload"], r["ratio"], r["scenario"]) for r in training}
        validation_groups = {(r["workload"], r["ratio"], r["scenario"]) for r in validation}
        self.assertFalse(train_groups & validation_groups)
        self.assertEqual(len(training) + len(validation), 30)

    def test_training_is_reproducible_and_checkpoint_predicts(self):
        dataset = ROOT.parent / "HotPageScheduling-results" / "phase3-minimal-dataset.jsonl"
        if not dataset.exists():
            self.skipTest("phase 3 persistent dataset is unavailable")
        with tempfile.TemporaryDirectory() as directory:
            first, second = Path(directory) / "first", Path(directory) / "second"
            command = ["python3", str(ROOT / "analysis/train_phase4_mlp.py"), str(dataset),
                       "--config", str(ROOT / "configs/phase4_mlp.json"), "--output-dir"]
            subprocess.run(command + [str(first)], check=True, capture_output=True, text=True)
            subprocess.run(command + [str(second)], check=True, capture_output=True, text=True)
            self.assertEqual((first / "parampredictor.pt").read_bytes(),
                             (second / "parampredictor.pt").read_bytes())
            feature_path = json.loads(dataset.read_text().splitlines()[0])["source_artifacts"][2]
            result = subprocess.run(["python3", str(ROOT / "analysis/predict_phase4_mlp.py"),
                                     str(first / "parampredictor.pt"), feature_path],
                                    check=True, capture_output=True, text=True)
            prediction = json.loads(result.stdout)
            self.assertEqual(set(prediction["effective"]),
                             {"max_migrations", "access_diff_threshold", "migration_interval_ms"})

    def test_loso_evaluates_every_group(self):
        dataset = ROOT.parent / "HotPageScheduling-results" / "phase3-minimal-dataset.jsonl"
        if not dataset.exists():
            self.skipTest("phase 3 persistent dataset is unavailable")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "loso.json"
            subprocess.run(["python3", str(ROOT / "analysis/evaluate_phase4_loso.py"),
                            str(dataset), "--config", str(ROOT / "configs/phase4_mlp.json"),
                            "--output", str(output)], check=True, capture_output=True, text=True)
            report = json.loads(output.read_text())
            self.assertEqual(report["groups"], 6)
            self.assertEqual(len(report["folds"]), 6)
            self.assertEqual(sum(fold["records"] for fold in report["folds"]), 30)
            self.assertIn(str(report["selected_diagnostic_epoch"]), report["evaluation_epochs"])


if __name__ == "__main__":
    unittest.main()
