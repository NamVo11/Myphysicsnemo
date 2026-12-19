"""Regression tests for all-sample plots and per-step aggregation."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PostProcessing.plotting.plot_error import (
    plot_run_errors, plot_mean_over_sample, plot_mean_over_step
)


class AllSamplePlotTests(unittest.TestCase):
    @unittest.skipUnless(__import__("importlib").util.find_spec("matplotlib"),
                         "Matplotlib not installed")
    def test_plots_every_run_in_flat_directory(self):
        records = []
        for name, bias in (("Run012", 1.0), ("Run123", 2.0), ("Run176", 3.0), ("Run200", 4.0)):
            for step in (1, 2):
                for field in ("disp", "stress", "strain"):
                    records.append({
                        "run": name, "step": step, "field": field,
                        "relative_l2_percent": bias + step
                    })
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "relative_l2"
            files = plot_run_errors(records, ["disp", "stress", "strain"], root)
            self.assertEqual(len(files), 4)
            self.assertEqual(
                {file.name for file in files},
                {"Run012.png", "Run123.png", "Run176.png", "Run200.png"}
            )
            self.assertTrue(all(file.parent == root and file.is_file() for file in files))
            self.assertFalse((root / "plots").exists())

            output = root / "mean_over_sample.png"
            plot_mean_over_sample(records, ["disp", "stress", "strain"], output)
            self.assertTrue(output.is_file())

            summary_rows = [
                {"run": run, "field": field, "mean_percent": bias + 1.5}
                for run, bias in (
                    ("Run012", 1.0), ("Run123", 2.0),
                    ("Run176", 3.0), ("Run200", 4.0)
                )
                for field in ("disp", "stress", "strain")
            ]
            summary_image = root / "mean_over_step.png"
            plot_mean_over_step(
                summary_rows, ["disp", "stress", "strain"], summary_image
            )
            self.assertTrue(summary_image.is_file())


if __name__ == "__main__":
    unittest.main()
