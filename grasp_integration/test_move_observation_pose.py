import unittest

from move_observation_pose import LOOK, move_to_look, move_to_pose, plan_steps


class FakeArm:
    def __init__(self, pose):
        self.pose = list(pose)
        self.commands = []

    def Arm_serial_servo_read(self, servo):
        return self.pose[servo - 1]

    def Arm_serial_servo_write6(self, *command):
        self.commands.append(command)
        self.pose = list(command[:6])


class ObservationMoveTests(unittest.TestCase):
    def test_default_only_reads_and_preserves_gripper(self):
        arm = FakeArm([60, 60, 60, 31, 30, 89])
        move_to_look(arm, sleep=lambda _: None)
        self.assertEqual(arm.commands, [])
        steps = plan_steps(arm.pose)
        self.assertEqual(steps[-1], LOOK + [89])
        previous = arm.pose
        for step in steps:
            self.assertEqual(step[5], 89)
            self.assertLessEqual(max(abs(a-b) for a, b in zip(previous, step)), 2)
            previous = step

    def test_explicit_move_verifies_feedback(self):
        arm = FakeArm([60, 60, 60, 31, 30, 89])
        self.assertEqual(move_to_look(arm, True, lambda _: None), LOOK + [89])

    def test_expected_start_mismatch_prevents_all_commands(self):
        arm = FakeArm([89, 121, 0, 1, 89, 30])
        with self.assertRaises(RuntimeError):
            move_to_pose(arm, [89, 124, 0, 1, 89], execute=True,
                         sleep=lambda _: None,
                         expected_start=[89, 118, 0, 1, 89, 30],
                         max_change_deg=5)
        self.assertEqual(arm.commands, [])

    def test_adjustment_over_limit_prevents_all_commands(self):
        start = [89, 121, 0, 1, 89, 30]
        arm = FakeArm(start)
        with self.assertRaises(ValueError):
            move_to_pose(arm, [89, 127, 0, 1, 89], execute=True,
                         sleep=lambda _: None, expected_start=start,
                         max_change_deg=5)
        self.assertEqual(arm.commands, [])

    def test_custom_target_preserves_measured_gripper_at_limit(self):
        start = [89, 121, 0, 1, 89, 30]
        target = [89, 126, 0, 1, 89]
        arm = FakeArm(start)
        planned = plan_steps(start, target)
        self.assertEqual(planned[-1], target + [30])
        result = move_to_pose(arm, target, execute=True, sleep=lambda _: None,
                              expected_start=start, max_change_deg=5)
        self.assertEqual(result, target + [30])
        self.assertTrue(arm.commands)
        previous = start
        for command in arm.commands:
            self.assertEqual(command[5], 30)
            self.assertLessEqual(max(abs(a-b) for a, b in
                                     zip(previous, command[:6])), 2)
            previous = command[:6]

    def test_invalid_target_is_rejected_before_any_write(self):
        invalid_targets = (
            [89, 124, 0, 1],
            [89, 124, 0, 1, 89, 30],
            [-1, 124, 0, 1, 89],
            [181, 124, 0, 1, 89],
            [89, 124, 0, 1, 271],
            [89, float("nan"), 0, 1, 89],
        )
        for target in invalid_targets:
            with self.subTest(target=target):
                arm = FakeArm([89, 121, 0, 1, 89, 30])
                with self.assertRaises(ValueError):
                    plan_steps(arm.pose, target)
                with self.assertRaises(ValueError):
                    move_to_pose(arm, target, execute=True,
                                 sleep=lambda _: None)
                self.assertEqual(arm.commands, [])

    def test_missing_feedback_prevents_all_commands(self):
        arm = FakeArm([60, None, 60, 31, 30, 89])
        with self.assertRaises(ValueError):
            move_to_look(arm, True, lambda _: None)
        self.assertEqual(arm.commands, [])

    def test_sdk_error_stops_instead_of_reporting_success(self):
        class BrokenArm(FakeArm):
            def Arm_serial_servo_write6(self, *command):
                self.commands.append(command)
                print("Arm_serial_servo_write6 I2C error")
        arm = BrokenArm([60, 60, 60, 31, 30, 89])
        with self.assertRaises(RuntimeError):
            move_to_look(arm, True, lambda _: None)
        self.assertEqual(len(arm.commands), 1)


if __name__ == "__main__":
    unittest.main()
