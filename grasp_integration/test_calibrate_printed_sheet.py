# -*- coding: utf-8 -*-
"""Synthetic geometry checks only; no saved image, camera, or robot is opened."""
import copy
import unittest

import numpy as np

from calibrate_printed_sheet import build_draft


PLACEMENT = {
    "unit": "mm",
    "near_edge_x_mm": 200.0,
    "near_edge_center_y_mm": 0.0,
    "yaw_deg": 0.0,
    "placement_verified": False,
    "print_scale_verified": False,
}

# Independent explicit expectation for the supplied PDF at D=200 mm, yaw=0.
WORLD_CENTERS = {
    0: [227.0, 86.5],
    1: [383.0, 86.5],
    2: [383.0, -86.5],
    3: [227.0, -86.5],
}
PROJECTIVE_H = np.array([[0.5, 0.025, 100.0],
                         [0.01, -0.5, 150.0],
                         [0.0001, 0.00005, 1.0]])


def project(H, point):
    value = H.dot([point[0], point[1], 1.0])
    return (value[:2] / value[2]).tolist()


def synthetic_report(H=None):
    H = PROJECTIVE_H if H is None else H
    inverse = np.linalg.inv(H)
    return {
        "image_size_px": [1280, 720],
        "minimum_margin_px": 12,
        "all_four_visible_with_margin": True,
        "visible_ids_with_margin": [0, 1, 2, 3],
        # Deliberately scrambled: ID, rather than list order, defines matching.
        "markers": [
            {"id": marker_id,
             "center_uv": project(inverse, WORLD_CENTERS[marker_id]),
             "margin_px": 20.0,
             "with_margin": True}
            for marker_id in (2, 0, 3, 1)
        ],
    }


class PrintedSheetCalibrationTests(unittest.TestCase):
    def test_affine_and_projective_fits_remap_independent_grid(self):
        affine = np.array([[0.5, 0.025, 100.0],
                           [0.01, -0.5, 150.0],
                           [0.0, 0.0, 1.0]])
        for expected in (affine, PROJECTIVE_H):
            with self.subTest(projective=bool(expected[2, 0])):
                draft = build_draft(synthetic_report(expected),
                                    copy.deepcopy(PLACEMENT), "synthetic-pose")
                fitted = np.asarray(draft["H_pixel_to_estimated_base_plane_mm"])
                for u in (150.0, 350.0, 650.0):
                    for v in (80.0, 300.0, 600.0):
                        np.testing.assert_allclose(project(fitted, [u, v]),
                                                   project(expected, [u, v]),
                                                   rtol=0, atol=1e-7)

    def test_four_fit_points_remain_an_unvalidated_estimate(self):
        report = synthetic_report()
        placement = copy.deepcopy(PLACEMENT)
        before = copy.deepcopy((report, placement))
        draft = build_draft(report, placement, "fixed-pose", "undistorted")
        self.assertEqual((report, placement), before)
        self.assertEqual(draft["coordinate_frame"], "robot_base_estimate")
        self.assertEqual(draft["observation_pose_id"], "fixed-pose")
        self.assertEqual(draft["pixel_convention"], "undistorted")
        self.assertIn("H_pixel_to_estimated_base_plane_mm", draft)
        self.assertNotIn("H_pixel_to_plane_mm", draft)
        self.assertFalse(draft["validated"])
        self.assertTrue(draft["planning_only"])
        self.assertFalse(draft["plane_checks_passed"])
        self.assertEqual(draft["check_errors_mm"], [])
        self.assertIsNone(draft["reference_plane_z_base_mm"])
        self.assertIsNone(draft["camera_optical_center_base_mm"])
        self.assertLess(max(p["error_mm"] for p in draft["fit_errors_mm"]), 1e-7)

    def test_incomplete_visibility_is_rejected(self):
        missing = synthetic_report()
        missing["markers"].pop()
        flagged = synthetic_report()
        flagged["all_four_visible_with_margin"] = False
        for report in (missing, flagged):
            with self.subTest(report=report):
                with self.assertRaises(ValueError):
                    build_draft(report, PLACEMENT, "fixed-pose")

    def test_duplicate_ids_and_duplicate_locations_are_rejected(self):
        repeated_id = synthetic_report()
        repeated_id["markers"][1]["id"] = repeated_id["markers"][0]["id"]
        repeated_center = synthetic_report()
        repeated_center["markers"][1]["center_uv"] = list(
            repeated_center["markers"][0]["center_uv"])
        extra_detection = synthetic_report()
        extra_detection["markers"].append(copy.deepcopy(extra_detection["markers"][0]))
        for report in (repeated_id, repeated_center, extra_detection):
            with self.subTest(report=report):
                with self.assertRaises(ValueError):
                    build_draft(report, PLACEMENT, "fixed-pose")

    def test_collinear_centers_cannot_determine_a_plane_mapping(self):
        report = synthetic_report()
        for index, marker in enumerate(report["markers"]):
            marker["center_uv"] = [100.0 + index * 100, 100.0 + index * 100]
        with self.assertRaises(ValueError):
            build_draft(report, PLACEMENT, "fixed-pose")

    def test_crossed_ids_and_concave_perimeters_are_rejected(self):
        crossed = synthetic_report()
        by_id = {marker["id"]: marker for marker in crossed["markers"]}
        by_id[1]["center_uv"], by_id[2]["center_uv"] = (
            by_id[2]["center_uv"], by_id[1]["center_uv"])
        concave = synthetic_report()
        by_id = {marker["id"]: marker for marker in concave["markers"]}
        # Move ID 1 strictly inside the triangle of the other three IDs.
        by_id[1]["center_uv"] = [
            sum(by_id[i]["center_uv"][axis] for i in (0, 2, 3)) / 3.0
            for axis in (0, 1)
        ]
        for name, report in (("crossed IDs", crossed), ("concave quad", concave)):
            with self.subTest(arrangement=name):
                with self.assertRaisesRegex(ValueError, "convex perimeter"):
                    build_draft(report, PLACEMENT, "fixed-pose")

    def test_margin_claims_are_checked_before_fitting(self):
        bad_margin = synthetic_report()
        bad_margin["markers"][0]["margin_px"] = 11.99
        false_flag = synthetic_report()
        false_flag["markers"][0]["with_margin"] = False
        no_minimum = synthetic_report()
        no_minimum["minimum_margin_px"] = 0
        nonfinite_margin = synthetic_report()
        nonfinite_margin["markers"][0]["margin_px"] = float("nan")
        for report in (bad_margin, false_flag, no_minimum, nonfinite_margin):
            with self.subTest(report=report):
                with self.assertRaises(ValueError):
                    build_draft(report, PLACEMENT, "fixed-pose")

    def test_off_image_or_nonfinite_centers_are_rejected(self):
        for center in ([-0.1, 100.0], [1280.0, 100.0], [100.0, 720.0],
                       [100.0, float("inf")], [float("nan"), 100.0]):
            with self.subTest(center=center):
                report = synthetic_report()
                report["markers"][0]["center_uv"] = center
                with self.assertRaises(ValueError):
                    build_draft(report, PLACEMENT, "fixed-pose")


if __name__ == "__main__":
    unittest.main()
