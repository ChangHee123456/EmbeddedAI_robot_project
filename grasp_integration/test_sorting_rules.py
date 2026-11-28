# -*- coding: utf-8 -*-
"""Behavior checks for detector-label routing; no hardware imports."""
import unittest

from sorting_rules import sorting_decision


class SortingRulesTests(unittest.TestCase):
    def test_all_six_object_labels_share_the_normal_bin(self):
        # Physical object category must not choose a different quality bin.
        for name in ("AA", "ball", "bita500", "cup", "eraser", "square"):
            with self.subTest(name=name):
                result = sorting_decision(name)
                self.assertEqual(result["quality"], "normal")
                self.assertEqual(result["destination_bin"], "normal")
                self.assertEqual(result["object_class"], name)
                self.assertEqual(result["action"], "route")

    def test_generic_defect_routes_without_inventing_a_grasp_profile(self):
        result = sorting_decision("defective")
        self.assertEqual(result["quality"], "defective")
        self.assertEqual(result["destination_bin"], "defective")
        self.assertIsNone(result["object_class"])
        self.assertEqual(result["action"], "route")
        self.assertNotIn("grasp_height_from_surface_mm", result)
        self.assertNotIn("grasp_center_base_mm", result)

    def test_unknown_labels_hold_instead_of_guessing_quality(self):
        # Similar names and case changes require an explicit model contract.
        for name in ("", "unknown", "vita500", "battery", "aa", "AA_defective",
                     "defective_cup", "normal", " defective ", None, 1, {}, []):
            with self.subTest(name=name):
                result = sorting_decision(name)
                self.assertEqual(result["action"], "hold")
                self.assertEqual(result["quality"], "unknown")
                self.assertIsNone(result["destination_bin"])
                self.assertIsNone(result["object_class"])

    def test_every_decision_still_requires_geometry_and_bin_measurement(self):
        for name in ("bita500", "defective", "unrecognized"):
            with self.subTest(name=name):
                result = sorting_decision(name)
                self.assertTrue(result["requires_geometry"])
                self.assertTrue(result["planning_only"])
                self.assertIsNone(result["destination_base_mm"])
                self.assertEqual(result["quality_basis"], "detector_label_only")


if __name__ == "__main__":
    unittest.main()
