# -*- coding: utf-8 -*-
"""관측 자세에서 찍은 원본 사진으로 H (픽셀 -> 베이스 mm) 를 구해 저장한다.

모터를 움직이지 않는다. 서보 각도는 '읽기'만 한다.
Jetson OpenCV 4.1.1 에는 cv2.aruco 가 없어서, 마커 인식은 팀원 스크립트
(~/hyeseong_collection/inspect_printed_markers.py) 를 그대로 불러 쓴다.

사용법 (Jetson):
    python3 calib_from_markers.py                 # 스트리밍 서버에서 원본 한 장 저장 -> 계산
    python3 calib_from_markers.py photo.jpg       # 저장된 원본 사진으로 계산
    python3 calib_from_markers.py --pose 85 130 0 1 90 30   # 서보를 읽지 않고 자세를 직접 기록
결과: calib/H.npy, calib/calib.json (자세, 기준점, 검증값), calib/calib_annot.jpg
"""
import argparse
import datetime
import glob
import json
import os
import sys
import time
import urllib.request

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MARKER_LIB = os.path.expanduser("~/hyeseong_collection")
OUT_DIR = os.path.join(HERE, "calib")
STREAM = "http://127.0.0.1:5000"
RAW_ROOT = os.path.expanduser("~/datasets/raw")

# 마커 중심의 베이스 좌표 (mm). 시트를 수업 안내대로 놓았을 때 값.
# (로봇 쪽 긴 변이 베이스 회전축에서 정면 100 mm, 좌우 중앙) 다르게 놓았다면 실측해서 고친다.
WORLD = {0: (127.0, 86.5), 1: (283.0, 86.5), 2: (283.0, -86.5), 3: (127.0, -86.5)}
MARKER_MM = 30.0  # 인쇄된 마커 한 변 (검은 부분)


def grab_raw():
    """스트리밍 서버의 사진 수집 기능으로 '오버레이 없는' 원본 한 장을 저장하고 경로를 돌려준다."""
    before = set(glob.glob(os.path.join(RAW_ROOT, "*")))
    req = urllib.request.Request(STREAM + "/api/collection/start",
                                 data=json.dumps({"interval": 1, "limit": 1}).encode(),
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=5).read()
    for _ in range(50):
        time.sleep(0.2)
        new = sorted(set(glob.glob(os.path.join(RAW_ROOT, "*"))) - before)
        if new:
            path = os.path.join(new[-1], "000001.jpg")
            if os.path.exists(path):
                time.sleep(0.2)
                return path
    raise RuntimeError("원본 사진 저장 실패 (스트리밍 서버가 켜져 있는지 확인)")


def read_pose():
    """서보 6개 각도를 읽기만 한다 (None 이면 몇 번 다시 읽음)."""
    from Arm_Lib import Arm_Device
    arm = Arm_Device()
    time.sleep(0.1)
    pose = []
    for i in range(1, 7):
        v = None
        for _ in range(5):
            v = arm.Arm_serial_servo_read(i)
            time.sleep(0.03)
            if v is not None:
                break
        pose.append(v)
    return pose


def map_pts(H, pts):
    p = np.hstack([np.asarray(pts, np.float64), np.ones((len(pts), 1))]).dot(H.T)
    return p[:, :2] / p[:, 2:3]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", nargs="?", help="원본 사진 (없으면 스트리밍 서버에서 한 장 저장)")
    ap.add_argument("--pose", nargs=6, type=float, help="관측 자세 서보 6개 (없으면 서보를 읽음)")
    ap.add_argument("--marker-lib", default=MARKER_LIB, help="inspect_printed_markers.py 위치")
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--margin", type=int, default=5,
                    help="마커가 화면 끝에서 떨어져야 하는 최소 픽셀 (팀원 스크립트 기본 12)")
    ap.add_argument("--world", nargs=8, type=float, metavar="MM",
                    help="마커를 오려 따로 붙였을 때 실측한 중심 좌표: x0 y0 x1 y1 x2 y2 x3 y3 (id 0~3 순서)")
    args = ap.parse_args()
    if args.world:
        for i in range(4):
            WORLD[i] = (args.world[2 * i], args.world[2 * i + 1])
    print("기준점 (mm):", WORLD)

    sys.path.insert(0, os.path.expanduser(args.marker_lib))
    from inspect_printed_markers import inspect

    image_path = args.image or grab_raw()
    img = cv2.imread(image_path)
    if img is None:
        sys.exit("사진을 읽을 수 없음: " + image_path)
    print("사진:", image_path, img.shape[1], "x", img.shape[0])

    res = inspect(img, args.margin)
    found = {}
    for m in res["markers"]:
        found.setdefault(m["id"], []).append(m)
    for i in sorted(WORLD):
        ms = found.get(i, [])
        state = "없음" if not ms else ("중복 %d개" % len(ms) if len(ms) > 1 else
                                       ("OK" if ms[0]["with_margin"] else "가장자리에 너무 붙음"))
        print("  id %d: %s" % (i, state))
    ok = [i for i in sorted(WORLD) if len(found.get(i, [])) == 1 and found[i][0]["with_margin"]]
    if len(ok) < 4:
        sys.exit("마커 4개가 모두 (화면 끝에서 %d px 이상 떨어져) 보여야 한다. 관측 자세나 시트 위치를 조정할 것." % args.margin)

    px = np.float32([found[i][0]["center_uv"] for i in ok])
    wd = np.float32([WORLD[i] for i in ok])
    H, _ = cv2.findHomography(px, wd)

    # 검증 1: 마커 모서리를 mm 로 옮겼을 때 한 변이 30 mm 로 나오는가 (인쇄 배율 · 평면 가정 확인)
    sides = {}
    for i in ok:
        c = map_pts(H, found[i][0]["corners_uv"])
        sides[i] = [round(float(np.linalg.norm(c[k] - c[(k + 1) % 4])), 1) for k in range(4)]
    # 검증 2: 화면 가운데가 어디를 가리키는가
    h, w = img.shape[:2]
    center_mm = map_pts(H, [[w / 2.0, h / 2.0]])[0]

    pose = list(args.pose) if args.pose else read_pose()
    print("관측 자세 (서보 1~6):", pose)
    if any(v is None for v in pose):
        print("[주의] 읽지 못한 서보가 있음. --pose 로 직접 넣어 다시 저장할 것")
    for i in ok:
        print("  id %d  pixel (%.1f, %.1f) -> (%.1f, %.1f) mm   마커 변 %s mm (정상 %.0f)"
              % (i, px[ok.index(i)][0], px[ok.index(i)][1], wd[ok.index(i)][0], wd[ok.index(i)][1],
                 sides[i], MARKER_MM))
    print("화면 가운데 (%d, %d) -> (%.0f, %.0f) mm" % (w // 2, h // 2, center_mm[0], center_mm[1]))
    all_sides = [s for v in sides.values() for s in v]
    worst = max(abs(s - MARKER_MM) for s in all_sides)
    if worst > 3:
        print("[주의] 마커 변 오차 최대 %.1f mm. 인쇄 배율, 시트 위치(WORLD), 시트가 평평한지 확인" % worst)

    if not os.path.isdir(args.out):
        os.makedirs(args.out)
    np.save(os.path.join(args.out, "H.npy"), H)
    info = dict(time=datetime.datetime.now().isoformat(timespec="seconds"), image=image_path,
                image_size=[w, h], look_pose=pose, world_mm={str(i): WORLD[i] for i in ok},
                pixel={str(i): [float(v) for v in found[i][0]["center_uv"]] for i in ok},
                marker_side_mm={str(i): sides[i] for i in ok}, center_mm=[float(v) for v in center_mm],
                H=H.tolist())
    with open(os.path.join(args.out, "calib.json"), "w") as f:
        json.dump(info, f, indent=2, ensure_ascii=False)
    for i in ok:
        cv2.polylines(img, [np.int32(found[i][0]["corners_uv"])], True, (0, 200, 0), 2)
        u, v = [int(round(t)) for t in found[i][0]["center_uv"]]
        cv2.putText(img, "id%d (%.0f,%.0f)" % ((i,) + WORLD[i]), (u + 6, v), cv2.FONT_HERSHEY_SIMPLEX,
                    0.5, (0, 0, 255), 1)
    cv2.imwrite(os.path.join(args.out, "calib_annot.jpg"), img)
    print("저장:", os.path.join(args.out, "H.npy"), "+ calib.json + calib_annot.jpg")


if __name__ == "__main__":
    main()
