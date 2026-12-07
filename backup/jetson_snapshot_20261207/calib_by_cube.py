# -*- coding: utf-8 -*-
"""새 관측 자세의 H 를 '팔이 놓은 큐브'로 만든다 (시트 마커가 화면에 다 안 들어올 때).

1) 지금 H(calib/)의 관측 자세에서 노랑 큐브(square)를 찾아 집는다.
2) 정해 둔 목표 위치들에 차례로 큐브를 내려놓고, 새 관측 자세에서 큐브의 바닥 접점 픽셀을 찾는다.
3) (픽셀 <-> 팔이 놓은 위치) 짝으로 H 를 계산해 calib/ 에 저장한다 (기존 calib/ 는 calib_prev_시각/ 로 백업).
팔이 실제로 가는 곳과 화면을 직접 짝짓기 때문에 팔의 남은 오차도 H 에 같이 들어간다.

    python3 calib_by_cube.py --new 86 126 0 1 --execute
"""
import argparse
import datetime
import json
import os
import shutil
import time

import cv2
import numpy as np

import dofbot_arm as arm
import detect_bridge

HERE = os.path.dirname(os.path.abspath(__file__))
TARGETS = [(200, -50), (200, 50), (235, -60), (235, 60), (270, -40), (270, 40), (230, 0)]
CUBE_Z = 15.0                # 큐브(30 mm) 잡는 높이
CUBE_R = 15.0
GRIP = 170


def find_cube(after):
    for _ in range(10):
        d = detect_bridge.read_dets(after=after)
        after = d["t"]
        sq = [b for b in d["dets"] if b[5] == "square" and b[4] >= 0.5]
        if len(sq) == 1:
            return sq[0], d
    return None, d


def pick_at(x, y):
    arm.pick(x, y, z_grasp=CUBE_Z, grip=GRIP, lift=60)
    time.sleep(0.3)
    g = arm.read_servos()[5]
    if g is None or g >= GRIP - 4:
        raise RuntimeError("큐브를 못 잡음 (그리퍼 %s) at (%.0f, %.0f)" % (g, x, y))


def place_at(x, y):
    arm.move_xyz(x, y, CUBE_Z + 60)
    arm.move_xyz(x, y, CUBE_Z + 2)
    arm.gripper(arm.GRIP_OPEN)
    arm.move_xyz(x, y, CUBE_Z + 60)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--new", nargs=4, type=int, required=True, help="새 관측 자세 서보 1~4")
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()
    new_pose = list(args.new) + [90]
    old_pose = list(arm.LOOK)
    print("기존 관측 자세", old_pose, " 새 관측 자세", new_pose, " 목표", TARGETS)
    if not args.execute:
        for x, y in TARGETS:
            p, err = arm.plan_xyz(x, y, CUBE_Z)
            print("  (%d, %d)" % (x, y), "OK" if p else err)
        return

    # 1) 기존 자세에서 큐브 찾기
    arm.move_pose(old_pose)
    objs = [o for o in detect_bridge.detect() if o["cls"] == "square" and o.get("x") is not None]
    if len(objs) != 1:
        raise SystemExit("기존 관측 자세에서 노랑 큐브가 1개만 보여야 함 (지금 %d개)" % len(objs))
    cx, cy = objs[0]["x"], objs[0]["y"]
    print("시작 큐브 위치", cx, cy)
    pick_at(cx, cy)

    pairs = []
    for i, (x, y) in enumerate(TARGETS):
        place_at(x, y)
        arm.move_pose(new_pose)
        time.sleep(0.8)
        b, d = find_cube(time.time())
        if b is None:
            print("  [%d] (%d,%d) 큐브 못 찾음 -> 건너뜀" % (i, x, y))
        else:
            x1, y1, x2, y2 = b[:4]
            pairs.append(dict(target=[x, y], box=[x1, y1, x2, y2], foot=[(x1 + x2) / 2.0, float(y2)]))
            print("  [%d] (%d,%d) box %s" % (i, x, y, b[:4]))
        pick_at(x, y)
    # 마지막 큐브는 가운데 근처에 놓고 끝
    place_at(240, 0)
    arm.move_pose(new_pose)

    if len(pairs) < 5:
        raise SystemExit("짝이 %d개뿐이라 H 계산 불가" % len(pairs))
    # 바닥 접점 = 큐브 중심에서 카메라 쪽으로 반지름만큼
    cam = np.array(detect_bridge.CAM[:2])
    px, wd = [], []
    for p in pairs:
        t = np.array(p["target"], float)
        v = t - cam
        wd.append(t - v / np.linalg.norm(v) * CUBE_R)
        px.append(p["foot"])
    px, wd = np.float32(px), np.float32(wd)
    H, _ = cv2.findHomography(px, wd)
    res = np.linalg.norm(cv2.perspectiveTransform(px[None], H)[0] - wd, axis=1)
    print("H 맞춤 오차 mm: 평균 %.1f, 최대 %.1f" % (res.mean(), res.max()))

    cdir = os.path.join(HERE, "calib")
    bak = os.path.join(HERE, "calib_prev_" + datetime.datetime.now().strftime("%H%M%S"))
    shutil.copytree(cdir, bak)
    np.save(os.path.join(cdir, "H.npy"), H)
    info = dict(time=datetime.datetime.now().isoformat(timespec="seconds"),
                method="calib_by_cube: arm placed yellow cube at targets, foot pixel <-> target - r toward camera",
                look_pose=new_pose + [arm.GRIP_OPEN], pairs=pairs, residual_mm=res.round(1).tolist(), H=H.tolist(),
                prev_backup=bak)
    with open(os.path.join(cdir, "calib.json"), "w") as f:
        json.dump(info, f, indent=1, ensure_ascii=False)
    print("저장: calib/H.npy, calib/calib.json (백업 %s)" % bak)
    m = lambda u, v: cv2.perspectiveTransform(np.float32([[[u, v]]]), H)[0, 0].round(0)
    print("화면 아래 가운데 ->", m(320, 479), " 가운데 ->", m(320, 240))


if __name__ == "__main__":
    main()
