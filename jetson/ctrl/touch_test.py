# -*- coding: utf-8 -*-
"""터치 테스트 (실습 C) - 지정한 점 위로 그리퍼 끝을 내려서, 실제로 닿은 곳과 비교한다.

화면 창 없이 SSH 터미널에서 쓰는 버전 (click_move.py 대신).
기본은 계산만 한다 (모터 안 움직임). --execute 를 붙여야 움직인다.

    python3 touch_test.py --world 283 86.5            # 작업대 좌표 (mm) 로 지정
    python3 touch_test.py --pixel 320 400              # 관측 사진의 픽셀로 지정 (H 로 mm 변환)
    python3 touch_test.py --world 283 86.5 --execute   # 실제 이동: LOOK -> 점 위 HOVER -> 점 위 TOUCH 높이에서 정지
    python3 touch_test.py --look --execute             # 관측 자세로 복귀

순서: 관측 자세 -> 목표 위 hover(기본 60 mm) -> 천천히 touch 높이(기본 10 mm)로 내려가 멈춤.
멈춘 상태에서 그리퍼 끝 바로 아래 점을 표시하고 목표점과의 거리를 자로 잰다 (x: 앞뒤, y: 좌우).
재고 나면 --look 으로 복귀한다.
"""
import argparse
import os

import numpy as np

import dofbot_arm as arm
from calib_homography import pix2base

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--world", nargs=2, type=float, metavar=("X", "Y"), help="작업대 좌표 mm")
    g.add_argument("--pixel", nargs=2, type=float, metavar=("U", "V"), help="관측 사진 픽셀")
    g.add_argument("--look", action="store_true", help="관측 자세로 복귀")
    ap.add_argument("--hover", type=float, default=60.0, help="접근 높이 mm")
    ap.add_argument("--touch", type=float, default=10.0, help="멈출 높이 mm (종이에서 그리퍼 끝까지)")
    ap.add_argument("--execute", action="store_true", help="실제로 움직인다 (없으면 계산만)")
    args = ap.parse_args()

    print("관측 자세 LOOK:", arm.LOOK, "  현재 서보:", arm._last)
    if args.look:
        if args.execute:
            arm.move_pose(arm.LOOK)
            print("관측 자세 복귀 완료")
        else:
            print("[계산만] 관측 자세로 이동 예정:", arm.LOOK)
        return

    if args.pixel:
        H = np.load(os.path.join(arm.CALIB_DIR, "H.npy"))
        x, y = pix2base(H, args.pixel[0], args.pixel[1])
        print("pixel (%.0f, %.0f) -> 작업대 (%.1f, %.1f) mm" % (args.pixel[0], args.pixel[1], x, y))
    else:
        x, y = args.world

    plans = []
    for name, z in (("hover", args.hover), ("touch", args.touch)):
        plan, why = arm.plan_xyz(x, y, z)
        if plan is None:
            print("[거부] %s: %s" % (name, why))
            return
        s, pitch = plan
        plans.append((name, z))
        print("  %-5s (%.0f, %.0f, %.0f) mm  pitch %d  -> 서보 %s"
              % (name, x, y, z, pitch, [int(round(v)) for v in s]))

    if not args.execute:
        print("[계산만] 실제로 움직이려면 --execute")
        return
    for name, z in plans:
        print("이동:", name)
        if not arm.move_xyz(x, y, z):
            print("[중단] 이동 실패")
            return
    print("정지: 목표 (%.1f, %.1f) mm, 그리퍼 끝 높이 %.0f mm. 끝 바로 아래 점과 목표의 차이를 재세요."
          % (x, y, args.touch))
    print("다 쟀으면: python3 touch_test.py --look --execute")


if __name__ == "__main__":
    main()
