import importlib.util
import types
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "transport", Path(__file__).resolve().parents[1] / "artifacts" / "dofbot_transport_profile.py")
transport = importlib.util.module_from_spec(spec)
spec.loader.exec_module(transport)


class Arm:
    LOOK = [100, 0, 80, 90, 90]
    CORR = (0, 0, 0)
    WORKSPACE = {"x": (0, 350), "y": (-260, 260), "z": (5, 300)}
    GRIP_OPEN = 30
    K = types.SimpleNamespace(servo_to_q=lambda s: s, fk=lambda s: list(s[:3]) + [0])

    def __init__(self):
        self._last = self.LOOK[:] + [30]
        self.events = []
        self.feedback = 140
        self.reject_high = False

    def plan_xyz(self, x, y, z, roll=0):
        if self.reject_high and z >= 200:
            return None, "unreachable"
        return ([x, y, z, 90, roll + 90], 180), None

    def _send(self, s):
        self._last = list(s)
        self.events.append(("move", tuple(s)))

    def move_pose(self, s, t_ms=None):
        self._last = list(s) + [self._last[5]]
        self.events.append(("pose", tuple(s)))

    def pick(self, x, y, z_grasp, grip, lift, round_obj, roll):
        self.events.append(("pick", x, y, z_grasp, grip))
        self._last = [x, y, z_grasp + lift, 90, roll + 90, grip]
        return True

    def read_servos(self):
        return self._last[:5] + [self.feedback]

    def gripper(self, angle):
        self._last[5] = angle
        self.events.append(("gripper", angle))


def sorter(cup_geometry=False):
    s = types.SimpleNamespace(
        arm=Arm(), CARRY_Z=90, CUP_GRIP=160,
        GRASP={"square": (15, 170), "cup": (25, 120)},
        LIFT=65, DROP_ABOVE=5, ROUND_FWD=15, EMPTY_MARGIN=2,
        EMPTY_MARGIN_CLS={"cup": -999},
        DROP={"right": [(45, -215)], "left": [(45, 215)]},
        time=types.SimpleNamespace(sleep=lambda n: None))
    s.grasp_of = lambda o: (*s.GRASP[o["cls"]], False)
    s.roll_of = lambda o: 0
    s.side_of = lambda cls: "right"
    s.cup_grasp = lambda o: (200, 0, 35, s.CUP_GRIP, 90) if cup_geometry else None
    transport.apply(s)
    return s


class RaisedTransportTests(unittest.TestCase):
    def test_held_object_rises_at_source_before_sideways_motion(self):
        s = sorter()
        ok, _ = s.pick_and_place({"cls": "square", "x": 200, "y": 0}, 0)
        self.assertTrue(ok)
        i = next(i for i, e in enumerate(s.arm.events) if e[0] == "pick")
        moves = [e[1] for e in s.arm.events[i + 1:] if e[0] == "move"]
        sideways = next(i for i, p in enumerate(moves) if p[:2] != (200, 0))
        self.assertEqual(moves[sideways - 1][2], 200)
        self.assertTrue(all(p[:2] == (200, 0) for p in moves[:sideways]))
        self.assertEqual(moves[sideways][2], 200)
        # Return to calibrated camera pose also turns at clearance height.
        s.arm.move_pose(s.arm.LOOK)
        self.assertEqual(s.arm.events[-2][1][:3], (100, 0, 200))
        self.assertEqual(s.arm._last[:5], s.arm.LOOK)

    def test_cup_wall_uses_firmer_168_degree_command(self):
        s = sorter(cup_geometry=True)
        ok, _ = s.pick_and_place({"cls": "cup", "x": 210, "y": 0}, 0)
        self.assertTrue(ok)
        pick = next(e for e in s.arm.events if e[0] == "pick")
        self.assertEqual(pick[4], 168)

    def test_cup_fallback_is_firmer_without_changing_height(self):
        s = sorter(cup_geometry=False)
        self.assertEqual(s.GRASP["cup"], (25, 145))

    def test_unreachable_high_path_rejected_before_grasp_or_movement(self):
        s = sorter()
        s.arm.reject_high = True
        ok, why = s.pick_and_place({"cls": "square", "x": 200, "y": 0}, 0)
        self.assertFalse(ok)
        self.assertIn("unreachable", why)
        self.assertEqual(s.arm.events, [])

    def test_missing_grip_feedback_prevents_loaded_sideways_motion(self):
        s = sorter()
        s.arm.feedback = None
        ok, why = s.pick_and_place({"cls": "square", "x": 200, "y": 0}, 0)
        self.assertFalse(ok)
        self.assertIn("feedback unavailable", why)
        i = next(i for i, e in enumerate(s.arm.events) if e[0] == "pick")
        self.assertEqual(s.arm.events[i + 1:], [])


if __name__ == "__main__":
    unittest.main()
