import unittest
import json
import os

from grasp_targets import anchor_xy_at_height, explicit_grasp_height, midpoint_height, upright_target
from grasp_targets import profile_grasp_z

IDENTITY = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


class GeometryTests(unittest.TestCase):
    def test_configured_upright_heights_and_surface_offset(self):
        with open(os.path.join(os.path.dirname(__file__), "object_profiles.json")) as source:
            profiles = json.load(source)
        with self.assertRaises(ValueError):
            profile_grasp_z(profiles, "bita500", "upright")
        profiles["surface_z_base_mm"] = 10
        for name, height in (("bita500", 65), ("cup", 35), ("AA", 25),
                             ("ball", 20), ("square", 25), ("eraser", 20)):
            self.assertEqual(profile_grasp_z(profiles, name, "upright"), 10 + height)
            with self.assertRaises(ValueError):
                profile_grasp_z(profiles, name, "lying")
        for name in ("defective", "unknown"):
            with self.assertRaises(ValueError):
                profile_grasp_z(profiles, name, "upright")
        self.assertEqual(profile_grasp_z(profiles, "vita500", "upright"), 75)
        self.assertEqual(profile_grasp_z(profiles, "paper_cup", "upright"), 45)

    def test_user_grasp_heights_are_not_halved_again(self):
        self.assertEqual(explicit_grasp_height(60, 0), 60)
        self.assertEqual(explicit_grasp_height(40, 0), 40)
        self.assertEqual(explicit_grasp_height(60, 20), 80)
        target = upright_target("vita500", 120, 0, IDENTITY, [100, 30], 120,
                                [0, 0, 300], 0, grasp_height_from_surface_mm=60)
        self.assertEqual(target["class_name"], "bita500")
        self.assertEqual(target["grasp_center_base_mm"][2], 60)
        with self.assertRaises(ValueError):
            upright_target("cup", 40, 0, IDENTITY, [50, 30], 40,
                           [0, 0, 300], 0, grasp_height_from_surface_mm=40)

    def test_object_top_anchor_and_midpoint_are_different_heights(self):
        # Synthetic geometry, not measurements of this robot or its objects.
        target = upright_target("bita500", 100, 0, IDENTITY, [100, 30], 100, [0, 0, 300], 0)
        self.assertAlmostEqual(target["grasp_center_base_mm"][0], 200.0 / 3)
        self.assertAlmostEqual(target["grasp_center_base_mm"][1], 20)
        self.assertEqual(target["grasp_center_base_mm"][2], 50)
        self.assertEqual(target["approach_center_base_mm"][2], 130)
        self.assertTrue(target["planning_only"])

    def test_camera_and_reference_plane_are_in_the_same_base_frame(self):
        xy = anchor_xy_at_height(IDENTITY, [100, 50], [10, 20, 320], 120, 20)
        self.assertAlmostEqual(xy[0], 70)
        self.assertAlmostEqual(xy[1], 40)
        self.assertEqual(midpoint_height(100, 20), 70)

    def test_homography_scale_does_not_change_projection(self):
        H = [[1e-7, 0, 0], [0, 1e-7, 0], [0, 0, 1e-7]]
        self.assertEqual(anchor_xy_at_height(H, [50, 20], [0, 0, 200], 0, 0), (50, 20))

    def test_missing_measurement_is_not_treated_as_zero(self):
        for height in (None, 0, -1, float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                midpoint_height(height, 0)
        with self.assertRaises(ValueError):
            upright_target("cup", 80, 0, IDENTITY, [50, 50], None, [0, 0, 300], 0)

    def test_ambiguous_defective_class_has_no_fixed_height(self):
        with self.assertRaises(ValueError):
            upright_target("defective", 80, 0, IDENTITY, [50, 50], 80, [0, 0, 300], 0)

    def test_unusable_geometry_is_rejected(self):
        for H, camera, anchor_z in (
            ([[0, 0, 0]] * 3, [0, 0, 300], 50),
            (IDENTITY, None, 50),
            (IDENTITY, [0, 0, 300], 300),
            (IDENTITY, [0, 0, 300], -1),
            (IDENTITY, [0, 0, float("nan")], 50),
        ):
            with self.assertRaises(ValueError):
                anchor_xy_at_height(H, [50, 50], camera, anchor_z, 0)


if __name__ == "__main__":
    unittest.main()
