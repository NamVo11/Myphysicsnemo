"""Test matching inference VTP files across rank directories."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PostProcessing.readers.vtp_reader import find_frame_pairs


class DiscoverTests(unittest.TestCase):
    def _make(self, root: Path, category: str, rank: str, run: str, step: int, kind: str):
        folder = root / category / rank / run
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"frame_{step:03d}_{kind}.vtp").touch()

    def test_multiple_ranks_pair_by_run(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make(root, "predicted_vtps", "rank0", "Run001", 1, "pred")
            self._make(root, "predicted_vtps", "rank1", "Run002", 1, "pred")
            self._make(root, "exact_vtps", "rank1", "Run001", 1, "exact")
            self._make(root, "exact_vtps", "rank0", "Run002", 1, "exact")
            pairs = find_frame_pairs(root)
            self.assertEqual([(p.run, p.step) for p in pairs], [("Run001", 1), ("Run002", 1)])

    def test_missing_frame_fails(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make(root, "predicted_vtps", "rank0", "Run001", 1, "pred")
            self._make(root, "exact_vtps", "rank0", "Run001", 2, "exact")
            with self.assertRaises(ValueError):
                find_frame_pairs(root)

    def test_duplicate_run_across_ranks_fails(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make(root, "predicted_vtps", "rank0", "Run001", 1, "pred")
            self._make(root, "predicted_vtps", "rank1", "Run001", 1, "pred")
            self._make(root, "exact_vtps", "rank0", "Run001", 1, "exact")
            with self.assertRaises(ValueError):
                find_frame_pairs(root)


if __name__ == "__main__":
    unittest.main()
