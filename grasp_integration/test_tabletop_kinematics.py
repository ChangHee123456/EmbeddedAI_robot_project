import copy
import math
import unittest

from tabletop_kinematics import forward, geometry_from_profiles, inverse, plan_hover


PROFILES = {"unit": "mm", "vertical_geometry": {
    "joint2_axis_height_from_surface_mm": 128,
    "joint4_axis_to_jaw_contact_center_mm": 190},
    "objects": {"square": {"measured_height_mm": 30,
        "width_at_grasp_height_mm": 30, "grasp_height_from_surface_mm": 25}}}


class TabletopKinematicsTests(unittest.TestCase):
    def test_reported_geometry_has_explicit_tabletop_origin(self):
        g = geometry_from_profiles(PROFILES)
        result = forward([90, 90, 90, 90, 90, 30], g)
        self.assertAlmostEqual(result["tcp_tabletop_xyz_mm"][0], 0)
        self.assertAlmostEqual(result["tcp_tabletop_xyz_mm"][2], 483.7)

    def test_hover_and_grasp_round_trip_use_25mm_without_halving(self):
        before = copy.deepcopy(PROFILES)
        result = plan_hover([84, 137, 0, 1, 90, 30], [250, -4], PROFILES)
        self.assertEqual(PROFILES, before)
        self.assertEqual(result["grasp_target_xyz_mm"], [250, -4, 25])
        for pose, target in ((result["hover_pose_deg"], result["hover_target_xyz_mm"]),
                             (result["descent_poses_deg"][-1], result["grasp_target_xyz_mm"])):
            xyz = forward(pose, result["geometry"])["tcp_tabletop_xyz_mm"]
            self.assertLessEqual(math.sqrt(sum((a-b)**2 for a,b in zip(xyz,target))), 2)
            self.assertTrue(all(3 <= angle <= 177 for angle in pose[:4]))
        self.assertTrue(result["planning_only"])
        self.assertFalse(result["physical_accuracy_verified"])

    def test_workspace_boundary_is_not_clamped_or_raised(self):
        with self.assertRaisesRegex(ValueError, "workspace"):
            plan_hover([84, 137, 0, 1, 90, 30], [305.3, -4], PROFILES)

    def test_sampled_approach_maintains_table_clearance_and_gripper(self):
        result = plan_hover([84, 137, 0, 1, 90, 30], [250, 0], PROFILES)
        last = result["start_pose_deg"]
        for pose in result["approach_steps_deg"]:
            self.assertLessEqual(max(abs(a-b) for a,b in zip(pose,last)), 2)
            fk = forward(pose, result["geometry"])
            self.assertGreaterEqual(fk["tcp_tabletop_xyz_mm"][2], 60)
            self.assertEqual(pose[5], 30)
            last = pose

    def test_missing_or_invalid_measurements_are_rejected(self):
        for key, value in (("joint2_axis_height_from_surface_mm", None),
                           ("joint4_axis_to_jaw_contact_center_mm", True),
                           ("joint4_axis_to_jaw_contact_center_mm", -190)):
            profiles = copy.deepcopy(PROFILES)
            profiles["vertical_geometry"][key] = value
            with self.assertRaises(ValueError):
                geometry_from_profiles(profiles)

    def test_closed_gripper_and_insufficient_hover_are_rejected(self):
        for pose, hover in (([84,137,0,1,90,135],80), ([84,137,0,1,90,30],40)):
            with self.assertRaises(ValueError):
                plan_hover(pose,[250,0],PROFILES,hover)

    def test_unreachable_pose_returns_no_solution(self):
        self.assertIsNone(inverse([300, 260, 300], -75, geometry_from_profiles(PROFILES)))


if __name__ == "__main__":
    unittest.main()
