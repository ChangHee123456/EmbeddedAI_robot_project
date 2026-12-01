"""Use the real main planner and launcher guards without hardware imports."""
import ast
import math
from pathlib import Path
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]


def functions(path, names, namespace):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(nodes) == len(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)


def obj(cls, x, score=0.9):
    return {"cls": cls, "x": x, "y": 0.0, "score": score}


class FrontOrderTests(unittest.TestCase):
    def setUp(self):
        main = dict(MIN_SCORE=0.5, MAX_X=290, LIFT=65, FAILED=[], SKIP=set(),
                    grasp_of=lambda o: (20, 170, False),
                    arm=types.SimpleNamespace(plan_xyz=lambda *args: (([90]*5, 180), None)))
        functions(ROOT / "main-latest/jetson/ctrl/sort_l2.py", {"plan"}, main)
        self.main = main
        self.ns = dict(math=math, BITA_FORWARD_MM=30, results=[],
                       front_state={"pending": [], "active": None},
                       args=types.SimpleNamespace(only=None, single=False, forward_mm=None),
                       added={"left": 0, "right": 0}, original_plan=main["plan"],
                       original_log=lambda row: None,
                       sorter=types.SimpleNamespace(
                           detect_bridge=types.SimpleNamespace(read_dets=lambda **kw: None),
                           side_of=lambda cls: "left" if cls == "defective" else "right",
                           FAILED=main["FAILED"], DROP={"left": [1], "right": [1]}))
        functions(ROOT / "artifacts/dofbot_sort_remaining.py",
                  {"front_first_object", "remembered_front", "finish_front", "guarded_plan", "record_result"}, self.ns)

    def plan(self, objects):
        return self.ns["guarded_plan"](objects)

    def test_vita_offset_cannot_put_rear_cup_first(self):
        front, rear = obj("bita500", 170), obj("cup", 185)
        _, selected = self.plan([rear, front])
        self.assertIs(selected, front)
        self.assertEqual(front["x"], 200)
        self.assertIn("skip", rear)
        self.assertIs(self.ns["front_first_object"]([front, rear]), front)

    def test_global_outward_30_is_applied_once_and_not_added_to_vita(self):
        self.ns["args"].forward_mm = 30
        front = obj("defective", 180)
        self.plan([front])
        self.assertEqual(front["x"], 210)
        self.plan([front])
        self.assertEqual(front["x"], 210)
        bottle = obj("bita500", 180)
        self.ns["front_state"] = {"pending": [], "active": None}
        self.plan([bottle])
        self.assertEqual(bottle["x"], 210)

    def test_global_offset_preserves_radial_direction(self):
        self.ns["args"].forward_mm = 30
        front = obj("defective", 120)
        front["y"] = -90
        self.plan([front])
        self.assertAlmostEqual(front["x"], 144)
        self.assertAlmostEqual(front["y"], -108)

    def test_cup_rim_moves_with_global_offset(self):
        self.ns["args"].forward_mm = 30
        front = obj("cup", 180)
        front["cup"] = {"rim_center": [180, 0]}
        self.plan([front])
        self.assertEqual(front["cup"]["rim_center"], [210, 0])
        self.plan([front])
        self.assertEqual(front["cup"]["rim_center"], [210, 0])

    def test_failed_front_stops_even_if_next_frame_only_shows_rear(self):
        self.plan([obj("AA", 170), obj("cup", 240)])
        self.ns["finish_front"](self.ns["front_state"], False)
        self.ns["results"].append({"result": "fail"})
        _, selected = self.plan([obj("cup", 240)])
        self.assertIsNone(selected)

    def test_one_empty_grasp_retries_same_front(self):
        self.plan([obj("AA", 170), obj("cup", 240)])
        self.ns["finish_front"](self.ns["front_state"], False)
        self.ns["results"].append({"result": "fail"})
        front = obj("AA", 172)
        _, selected = self.plan([front, obj("cup", 240)])
        self.assertIs(selected, front)

    def test_two_empty_grasps_stop_before_rear_even_if_label_changes(self):
        self.plan([obj("AA", 170), obj("cup", 240)])
        self.ns["finish_front"](self.ns["front_state"], False)
        self.plan([obj("AA", 171), obj("cup", 240)])
        self.ns["finish_front"](self.ns["front_state"], False)
        _, selected = self.plan([obj("defective", 172), obj("cup", 240)])
        self.assertIsNone(selected)

    def test_result_logging_does_not_double_count_main_failure(self):
        self.plan([obj("AA", 170), obj("cup", 240)])
        self.ns["record_result"](["00:00:00", "AA", .9, 170, 0, "right", "fail", "빈손"])
        self.assertEqual(self.main["FAILED"], [])
        self.main["FAILED"].append(("AA", 170, 0))  # Main appends after logging.
        front = obj("AA", 172)
        _, selected = self.plan([front, obj("cup", 240)])
        self.assertIs(selected, front)

    def test_low_confidence_front_does_not_allow_jump_to_rear(self):
        rows, selected = self.plan([obj("bita500", 170, 0.3), obj("cup", 220)])
        self.assertIsNone(selected)
        self.assertTrue(all(why is not None for _, why in rows))

    def test_corrected_front_outside_main_reach_stops(self):
        _, selected = self.plan([obj("bita500", 280), obj("cup", 285)])
        self.assertIsNone(selected)

    def test_historical_failure_at_front_does_not_select_rear(self):
        self.main["FAILED"].extend([("bita500", 200, 0)] * 2)
        _, selected = self.plan([obj("bita500", 170), obj("cup", 220)])
        self.assertIsNone(selected)

    def test_success_then_front_disappears_allows_next(self):
        first, rear = obj("bita500", 170), obj("cup", 220)
        self.plan([first, rear])
        self.ns["finish_front"](self.ns["front_state"], True)
        self.ns["results"].append({"result": "ok"})
        rear = obj("cup", 220)
        _, selected = self.plan([rear])
        self.assertIs(selected, rear)

    def test_explicit_class_filter_is_respected(self):
        self.ns["args"].only = ["bita500"]
        front = obj("bita500", 170)
        _, selected = self.plan([obj("AA", 150), front])
        self.assertIs(selected, front)

    def test_missing_known_front_blocks_rear_after_previous_success(self):
        self.plan([obj("bita500", 170), obj("cup", 220), obj("ball", 270)])
        self.ns["finish_front"](self.ns["front_state"], True)
        self.ns["results"].append({"result": "ok"})
        _, selected = self.plan([obj("ball", 270)])
        self.assertIsNone(selected)
        self.assertEqual(min(p["xy"][0] for p in self.ns["front_state"]["pending"]), 220)
        cup = obj("cup", 220)
        _, selected = self.plan([cup, obj("ball", 270)])
        self.assertIs(selected, cup)

    def test_label_change_near_remembered_front_keeps_position_priority(self):
        self.plan([obj("bita500", 170), obj("cup", 220), obj("ball", 270)])
        self.ns["finish_front"](self.ns["front_state"], True)
        changed = obj("defective", 222)
        _, selected = self.plan([obj("ball", 270), changed])
        self.assertIs(selected, changed)


if __name__ == "__main__":
    unittest.main()
