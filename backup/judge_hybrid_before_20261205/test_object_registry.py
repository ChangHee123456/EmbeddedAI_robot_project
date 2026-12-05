"""object_registry 시험 (12/4). 실행: .venv/Scripts/python.exe -m unittest tests.test_object_registry -v"""
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "object_registry", Path(__file__).resolve().parents[1] / "vlm_control_v3" / "object_registry.py")
reg_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reg_mod)
ObjectRegistry = reg_mod.ObjectRegistry


def det(cls, x, y, score=0.9, **kw):
    d = {"cls": cls, "x": x, "y": y, "score": score}
    d.update(kw)
    return d


def look_view(x, y):          # 관측 자세 시야 (가정): 바닥 x 150~300, |y| <= 80
    return 150 <= x <= 300 and abs(y) <= 80


def left_view(x, y):          # 왼쪽 옆 시선 시야 (가정): y 40~160
    return 150 <= x <= 300 and 40 <= y <= 160


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.r = ObjectRegistry()

    def test_new_ids_and_stable_with_class_flicker(self):
        ids = self.r.update([det("bita500", 200, 0), det("cup", 250, 50)], in_view=look_view)
        self.assertEqual(ids, [0, 1])
        # 한 프레임 판정이 튀고, 위치도 몇 mm 흔들림 -> 번호 그대로, 다수결은 bita500
        ids = self.r.update([det("cup", 252, 48), det("defective", 203, 2, 0.6)], in_view=look_view)
        self.assertEqual(ids, [1, 0])
        for _ in range(3):
            self.r.update([det("bita500", 201, -1), det("cup", 250, 50)], in_view=look_view)
        self.assertEqual(self.r.get(0)["cls"], "bita500")
        self.assertEqual(len(self.r.snapshot()), 2)

    def test_out_of_view_is_kept(self):
        self.r.update([det("ball", 200, 0), det("AA", 220, 120)], source="look", in_view=look_view)
        # 왼쪽 옆 시선: AA 만 보임, 공(y=0)은 이 시선 시야 밖 -> 유지
        ids = self.r.update([det("AA", 221, 119)], source="side_L", in_view=left_view)
        self.assertEqual(ids, [1])
        ball = self.r.get(0)
        self.assertEqual(ball["status"], "out_of_view")
        # 관측 자세로 돌아오면 같은 번호
        ids = self.r.update([det("ball", 199, 1)], source="look", in_view=look_view)
        self.assertEqual(ids, [0])
        self.assertEqual(self.r.get(0)["status"], "seen")
        self.assertEqual(self.r.get(1)["status"], "out_of_view")   # AA(y=120)는 관측 시야 밖 -> 지우지 않고 '시야 밖'
        self.assertEqual(len(self.r.snapshot()), 2)

    def test_missing_in_view_becomes_check_not_deleted(self):
        # 두 번 이상 관측된(확인된) 물체는 시야 안에서 안 보여도 지우지 않고 check
        self.r.update([det("square", 230, 10)], in_view=look_view)
        self.r.update([det("square", 230, 10)], in_view=look_view)
        for _ in range(3):
            self.r.update([], in_view=look_view)
        o = self.r.get(0)
        self.assertIsNotNone(o)
        self.assertEqual(o["status"], "check")
        # 다시 보이면 원래 번호
        self.assertEqual(self.r.update([det("square", 231, 9)], in_view=look_view), [0])

    def test_unknown_view_never_marks_check(self):
        self.r.update([det("square", 230, 10)])
        for _ in range(5):
            self.r.update([])
        self.assertEqual(self.r.get(0)["status"], "seen")

    def test_two_same_class_get_different_ids_and_dont_swap(self):
        ids = self.r.update([det("ball", 200, 0), det("ball", 200, 45)], in_view=look_view)
        self.assertEqual(ids, [0, 1])
        for _ in range(5):   # 순서를 바꿔 넣어도 각자 번호 유지
            ids = self.r.update([det("ball", 201, 44), det("ball", 199, 1)], in_view=look_view)
            self.assertEqual(ids, [1, 0])

    def test_one_to_one_when_close(self):
        # 두 물체가 같은 기존 번호에 둘 다 가까워도 하나만 그 번호를 받는다
        self.r.update([det("ball", 200, 0)], in_view=look_view)
        ids = self.r.update([det("ball", 205, 0), det("ball", 190, 0)], in_view=look_view)
        self.assertEqual(sorted(ids), [0, 1])
        self.assertEqual(ids[0], 0)   # 더 가까운 쪽이 원래 번호

    def test_or_fusion_with_wrist_raise(self):
        # 관측 자세: 뚜껑이 화면 밖이라 bita500, 손목 올림: 뚜껑 없음 defective
        for _ in range(3):
            self.r.update([det("bita500", 240, -30, 0.91)], in_view=look_view)
        self.assertEqual(self.r.get(0)["cls"], "bita500")
        self.r.add_judgement(0, "high", "defective", 0.94)
        o = self.r.get(0)
        self.assertEqual(o["cls"], "defective")
        self.assertEqual(o["decided_by"], "high")

    def test_or_ignores_weak_defective(self):
        # 손목 올림에서 겹친 약한 defective(0.67)는 OR 에 안 들어감 (12/3 ZERO 병 실측)
        self.r.update([det("bita500", 240, -30, 0.88)], in_view=look_view)
        self.r.add_judgement(0, "high", "defective", 0.67)
        self.assertEqual(self.r.get(0)["cls"], "bita500")

    def test_label_damage_seen_only_at_look(self):
        # 앞줄 라벨 손상 병: 관측 자세 defective, 손목 올림은 라벨이 화면 밖이라 bita500 -> OR 로 defective
        self.r.update([det("defective", 180, 0, 0.88)], in_view=look_view)
        self.r.add_judgement(0, "high", "bita500", 0.9)
        self.assertEqual(self.r.get(0)["cls"], "defective")

    def test_no_or_for_non_bottle(self):
        # 정상 컵: 관측 자세 cup 여러 번, 옆 시선에서 한 번 defective(위가 잘려 cup+defective 겹침 등) -> OR 안 함, cup
        for _ in range(3):
            self.r.update([det("cup", 230, 40, 0.9)], source="look", in_view=look_view)
        self.r.update([det("defective", 231, 41, 0.9)], source="side_L", in_view=left_view)
        o = self.r.get(0)
        self.assertEqual(o["cls"], "cup")
        self.assertEqual(o["decided_by"], "vote")

    def test_non_bottle_defective_by_majority(self):
        # 찌그러진 공: 대부분의 표가 defective -> defective
        for _ in range(3):
            self.r.update([det("defective", 200, 0, 0.85)], source="look", in_view=look_view)
        self.r.update([det("ball", 201, 1, 0.6)], source="side_R")
        self.assertEqual(self.r.get(0)["cls"], "defective")

    def test_bottle_known_from_real_cls(self):
        # 관측 자세에서 defective 로만 보였어도 제어가 원래 물체를 bita500 으로 알려주면 병 -> 손목 올림과 OR
        self.r.update([det("defective", 180, 0, 0.88, real_cls="bita500")], in_view=look_view)
        self.r.add_judgement(0, "high", "bita500", 0.95)
        self.r.add_judgement(0, "high", "bita500", 0.95)
        self.assertEqual(self.r.get(0)["cls"], "defective")

    # ---- 12/5: 오검출 거르기 (관측 한 번 = 프레임 여러 장) ----
    def test_one_frame_ghost_is_filtered(self):
        # 3프레임 중 1프레임에만 허공 '불량품' -> 번호 안 줌, 계획기 목록에도 없음
        frames = [[det("cup", 230, 40)], [det("cup", 231, 40), det("defective", 180, -50, 0.7)], [det("cup", 230, 41)]]
        res = self.r.update_frames(frames, in_view=look_view)
        self.assertEqual([(o["id"], o["det"]["cls"], o["frames"]) for o in res], [(0, "cup", 3)])
        self.assertEqual(len(self.r.snapshot()), 1)

    def test_two_frame_ghost_gets_id_then_removed_as_noise(self):
        frames = [[det("cup", 230, 40), det("defective", 180, -50, 0.7)],
                  [det("cup", 230, 40), det("defective", 181, -50, 0.7)], [det("cup", 230, 40)]]
        res = self.r.update_frames(frames, in_view=look_view)
        self.assertEqual(sorted(o["id"] for o in res), [0, 1])
        # 다음 관측: 허공에 아무것도 없음 -> 한 번만 보였던 기록은 잡음으로 삭제, 컵은 유지
        res = self.r.update_frames([[det("cup", 230, 40)]] * 3, in_view=look_view)
        self.assertEqual([o["id"] for o in res], [0])
        self.assertEqual([o["id"] for o in self.r.snapshot()], [0])

    def test_noise_not_removed_when_view_unknown_or_out_of_view(self):
        self.r.update_frames([[det("AA", 220, 120)]] * 2, source="side_L", in_view=left_view)
        self.r.update_frames([[]] * 3, source="look", in_view=look_view)   # 관측 자세 시야 밖 -> 유지
        self.r.update_frames([[]] * 3, source="look")                       # 시야 모름 -> 유지
        self.assertEqual(self.r.get(0)["status"], "out_of_view")

    def test_known_object_counts_with_one_frame(self):
        # 이미 번호가 있는 물체는 이번 관측에서 1프레임만 보여도 '보임' (손에 잠깐 가려진 경우 등)
        self.r.update_frames([[det("ball", 200, 0)]] * 3, in_view=look_view)
        res = self.r.update_frames([[det("ball", 201, 0)], [], []], in_view=look_view)
        self.assertEqual([o["id"] for o in res], [0])
        self.assertEqual(self.r.get(0)["status"], "seen")

    def test_votes_per_frame(self):
        # 프레임마다 1표: 3프레임 중 2번 ball, 1번 defective -> ball
        frames = [[det("ball", 200, 0)], [det("defective", 200, 0, 0.7)], [det("ball", 200, 0)]]
        self.r.update_frames(frames, in_view=look_view)
        o = self.r.get(0)
        self.assertEqual(o["cls"], "ball")
        self.assertEqual(o["sources"]["look"]["n"], 3)

    def test_two_objects_same_frame_not_merged(self):
        # 같은 프레임의 두 물체(20mm 떨어진 공 2개)는 한 묶음이 되지 않는다
        frames = [[det("ball", 200, 0), det("ball", 200, 20)]] * 2
        res = self.r.update_frames(frames, in_view=look_view)
        self.assertEqual(sorted(o["id"] for o in res), [0, 1])

    def test_moved_and_reset(self):
        self.r.update([det("cup", 200, 0), det("AA", 250, 0)], in_view=look_view)
        self.r.mark_moved(0)
        self.assertIsNone(self.r.get(0))
        self.assertEqual([o["id"] for o in self.r.snapshot()], [1])
        # 옮긴 자리에 새 물체가 오면 새 번호 (0 을 다시 쓰지 않음)
        self.assertEqual(self.r.update([det("ball", 200, 0), det("AA", 250, 0)], in_view=look_view), [2, 1])
        self.r.reset()
        self.assertEqual(self.r.snapshot(), [])
        self.assertEqual(self.r.update([det("ball", 200, 0)]), [0])

    def test_detection_without_floor_xy_gets_no_id(self):
        ids = self.r.update([det("cup", None, None, skip="위아래 모두 잘림"), det("AA", 210, 5)])
        self.assertEqual(ids, [None, 0])

    def test_find_near_and_extra_fields(self):
        self.r.update([det("bita500", 240, -30, box=[1, 2, 3, 4], reachable=True)])
        self.assertEqual(self.r.find_near(245, -28), 0)
        self.assertIsNone(self.r.find_near(300, 100))
        o = self.r.get(0)
        self.assertEqual(o["box"], [1, 2, 3, 4])
        self.assertTrue(o["reachable"])

    # ---- 12/5 오판 굳음 수정 ----
    def test_one_bita_flicker_does_not_make_cup_a_bottle(self):
        # 컵이 한 번 bita500 으로 깜빡여도 병 규칙(불량 OR)이 걸리지 않음 -> defective 한 표에 안 뒤집힘
        for _ in range(3):
            self.r.update([det("cup", 230, 40, 0.9)], in_view=look_view)
        self.r.update([det("bita500", 231, 40, 0.6)], in_view=look_view)
        self.r.update([det("defective", 230, 41, 0.95)], in_view=look_view)
        self.assertEqual(self.r.get(0)["cls"], "cup")

    def test_tie_keeps_previous_class(self):
        # cup 3표 뒤 defective 3표(점수는 더 높음) -> 동수면 지금까지 판정(cup) 유지
        for _ in range(3):
            self.r.update([det("cup", 230, 40, 0.8)], in_view=look_view)
        self.assertEqual(self.r.get(0)["cls"], "cup")
        for _ in range(3):
            self.r.update([det("defective", 230, 40, 0.95)], in_view=look_view)
        self.assertEqual(self.r.get(0)["cls"], "cup")
        self.r.update([det("defective", 230, 40, 0.95)], in_view=look_view)   # 과반이 되면 바뀜
        self.assertEqual(self.r.get(0)["cls"], "defective")


if __name__ == "__main__":
    unittest.main()
