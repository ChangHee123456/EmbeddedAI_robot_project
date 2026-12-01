"""Synthetic geometry checks; not measured robot accuracy. Requires NumPy."""
import copy
import unittest

from calibrate_plane import calibrate


def example():
    # Synthetic affine camera model with independent off-grid check points.
    pairs = [(40, 30), (500, 40), (490, 350), (30, 340), (170, 140), (340, 240)]
    return {"unit": "mm", "coordinate_frame": "robot_base",
            "observation_pose_id": "synthetic_pose", "image_size_px": [640, 480],
            "camera_fixed_during_samples": True, "pixel_convention": "raw",
            "reference_plane_z_base_mm": 12, "max_check_error_mm": 0.1,
            "points": [{"id": str(i), "role": "fit" if i < 4 else "check",
                        "pixel_uv": [u, v], "base_xy_mm": [0.5*u + 10, 0.4*v - 70]}
                       for i, (u, v) in enumerate(pairs)]}


class PlaneCalibrationTests(unittest.TestCase):
    def test_independent_checks_pass_without_enabling_robot(self):
        result = calibrate(example())
        self.assertTrue(result["plane_checks_passed"])
        self.assertFalse(result["validated"])
        self.assertTrue(result["planning_only"])
        self.assertEqual(result["reference_plane_z_base_mm"], 12)
        self.assertIsNone(result["camera_optical_center_base_mm"])

    def test_four_fitted_points_are_not_independent_validation(self):
        spec = example()
        spec["points"] = spec["points"][:4]
        self.assertFalse(calibrate(spec)["plane_checks_passed"])

    def test_bad_independent_measurement_fails_checks(self):
        spec = example()
        spec["points"][-1]["base_xy_mm"][0] += 12
        self.assertFalse(calibrate(spec)["plane_checks_passed"])

    def test_missing_metadata_does_not_become_assumed_measurement(self):
        for field in ("observation_pose_id", "image_size_px", "reference_plane_z_base_mm",
                      "pixel_convention", "max_check_error_mm", "camera_fixed_during_samples"):
            spec = example()
            spec[field] = None
            with self.subTest(field=field), self.assertRaises(ValueError):
                calibrate(spec)

    def test_collinear_and_duplicate_points_are_rejected(self):
        spec = example()
        for i, point in enumerate(spec["points"][:4]):
            point["pixel_uv"] = [40 + i*100, 50]
        with self.assertRaises(ValueError):
            calibrate(spec)
        spec = example()
        spec["points"][-1] = copy.deepcopy(spec["points"][0])
        spec["points"][-1].update(id="separate_name", role="check")
        with self.assertRaises(ValueError):
            calibrate(spec)

    def test_projective_mapping_is_recovered(self):
        spec = example()
        for point in spec["points"]:
            u, v = point["pixel_uv"]
            w = 1 + 0.0004*u + 0.0002*v
            point["base_xy_mm"] = [(0.5*u + 0.03*v + 20)/w,
                                   (-0.01*u + 0.4*v - 80)/w]
        self.assertTrue(calibrate(spec)["plane_checks_passed"])


if __name__ == "__main__":
    unittest.main()
