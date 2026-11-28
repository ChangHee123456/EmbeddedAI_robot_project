"""Geometry and input checks for the printed landscape calibration sheet."""
import copy
import json
import math
from pathlib import Path
import unittest

from printed_sheet import MARKER_LOCAL_XY_MM, marker_centers


def placement(distance=100, center_y=0, yaw=0):
    return {"unit": "mm", "near_edge_x_mm": distance,
            "near_edge_center_y_mm": center_y, "yaw_deg": yaw,
            "placement_verified": False, "print_scale_verified": False}


class PrintedSheetTests(unittest.TestCase):
    def test_original_100_mm_placement_reproduces_world_coordinates(self):
        self.assertEqual(marker_centers(placement()),
                         {0: [127.0, 86.5], 1: [283.0, 86.5],
                          2: [283.0, -86.5], 3: [127.0, -86.5]})

    def test_200_mm_placement_moves_x_by_100_only(self):
        original = marker_centers(placement(100))
        moved = marker_centers(placement(200))
        for marker_id in original:
            self.assertEqual(moved[marker_id][0] - original[marker_id][0], 100)
            self.assertEqual(moved[marker_id][1], original[marker_id][1])
        self.assertEqual(moved[0], [227.0, 86.5])
        self.assertEqual(moved[1], [383.0, 86.5])

    def test_sideways_translation_changes_y_by_actual_offset(self):
        original = marker_centers(placement(200))
        moved = marker_centers(placement(200, -24))
        for marker_id in original:
            self.assertEqual(moved[marker_id][0], original[marker_id][0])
            self.assertEqual(moved[marker_id][1], original[marker_id][1] - 24)

    def test_yaw_90_rotates_about_near_edge_center(self):
        rotated = marker_centers(placement(200, 10, 90))
        for marker_id, (local_x, local_y) in MARKER_LOCAL_XY_MM.items():
            self.assertAlmostEqual(rotated[marker_id][0], 200 - local_y)
            self.assertAlmostEqual(rotated[marker_id][1], 10 + local_x)

    def test_negative_y_and_clockwise_yaw_are_valid(self):
        rotated = marker_centers(placement(200, -10, -90))
        self.assertAlmostEqual(rotated[0][0], 286.5)
        self.assertAlmostEqual(rotated[0][1], -37)

    def test_invalid_unit_missing_values_and_negative_distance_are_rejected(self):
        for unit in (None, "cm", "m", True):
            spec = placement()
            spec["unit"] = unit
            with self.subTest(unit=unit), self.assertRaises(ValueError):
                marker_centers(spec)
        with self.assertRaises(ValueError):
            marker_centers(placement(-1))
        for field in ("near_edge_x_mm", "near_edge_center_y_mm", "yaw_deg"):
            spec = placement()
            del spec[field]
            with self.subTest(missing=field), self.assertRaises(ValueError):
                marker_centers(spec)

    def test_non_numeric_boolean_and_non_finite_values_are_rejected(self):
        for field in ("near_edge_x_mm", "near_edge_center_y_mm", "yaw_deg"):
            for bad in (True, False, None, "200", [], {},
                        math.nan, math.inf, -math.inf, 10 ** 1000):
                spec = placement()
                spec[field] = bad
                with self.subTest(field=field, value_type=type(bad).__name__), \
                        self.assertRaises(ValueError):
                    marker_centers(spec)
        for bad in (None, [], "placement"):
            with self.subTest(placement_type=type(bad).__name__), \
                    self.assertRaises(ValueError):
                marker_centers(bad)

    def test_input_and_unverified_flags_are_not_modified(self):
        spec = placement(200)
        spec["provenance"] = {"distance": "unmeasured estimate"}
        before = copy.deepcopy(spec)
        result = marker_centers(spec)
        self.assertEqual(spec, before)
        self.assertFalse(spec["placement_verified"])
        self.assertFalse(spec["print_scale_verified"])
        result[0][0] = -1
        self.assertEqual(marker_centers(spec)[0][0], 227)
        for field in ("placement_verified", "print_scale_verified"):
            invalid = placement()
            invalid[field] = 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                marker_centers(invalid)

    def test_checked_in_estimate_is_explicitly_unverified(self):
        path = Path(__file__).with_name("printed_sheet_placement.json")
        with path.open(encoding="utf-8") as source:
            spec = json.load(source)
        self.assertEqual(spec["distance_source"], "user_estimate_2026-11-21")
        self.assertEqual(spec["near_edge_x_mm"], 200)
        self.assertEqual(spec["near_edge_center_y_mm"], 0)
        self.assertEqual(spec["yaw_deg"], 0)
        self.assertIs(spec["placement_verified"], False)
        self.assertIs(spec["print_scale_verified"], False)
        self.assertIn("print_scale", spec["provenance"])
        self.assertTrue(spec["assumptions"])
        self.assertEqual(marker_centers(spec)[3], [227.0, -86.5])


if __name__ == "__main__":
    unittest.main()
