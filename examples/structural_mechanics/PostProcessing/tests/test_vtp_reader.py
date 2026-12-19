"""Reader tests with in-memory mock meshes; PyVista not required here."""
import unittest
from types import SimpleNamespace

import numpy as np

from PostProcessing.readers.vtp_reader import extract_frame_fields


class VtpFieldTests(unittest.TestCase):
    def test_disp_and_scalar_fields(self):
        x0 = np.array([[100, 0, 0], [200, 0, 0]], dtype=float)
        u = np.array([[2, 0, 0], [3, 4, 0]], dtype=float)
        up = np.array([[3, 0, 0], [3, 0, 0]], dtype=float)
        cells = np.array([2, 0, 1])
        pred = SimpleNamespace(
            n_points=2, n_cells=1, faces=cells, lines=np.array([]),
            points=x0 + up, point_data={"pred_stress_vm": [10, 20], "pred_strain_vm": [0.1, 0.2], "displacement": u}
        )
        exact = SimpleNamespace(
            n_points=2, n_cells=1, faces=cells, lines=np.array([]),
            points=x0 + u, point_data={"displacement": u, "exact_stress_vm": [8, 22], "exact_strain_vm": [0.1, 0.3]}
        )
        fields = extract_frame_fields(pred, exact, ["disp", "disp_x", "disp_mag", "stress", "strain"])
        np.testing.assert_allclose(fields["disp"][0], up)
        np.testing.assert_allclose(fields["disp"][1], u)
        np.testing.assert_allclose(fields["disp_mag"][0], np.linalg.norm(up, axis=1))
        np.testing.assert_allclose(fields["stress"][0], [10, 20])
        np.testing.assert_allclose(fields["strain"][1], [0.1, 0.3])

    def test_connectivity_mismatch_fails(self):
        a = SimpleNamespace(n_points=2, n_cells=1, faces=np.array([2, 0, 1]), lines=np.array([]), points=np.zeros((2, 3)), point_data={})
        b = SimpleNamespace(n_points=2, n_cells=1, faces=np.array([2, 1, 0]), lines=np.array([]), points=np.zeros((2, 3)), point_data={})
        with self.assertRaises(ValueError):
            extract_frame_fields(a, b, ["stress"])


if __name__ == "__main__":
    unittest.main()
