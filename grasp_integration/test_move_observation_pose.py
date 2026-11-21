import unittest

from move_observation_pose import LOOK, move_to_look, plan_steps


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
