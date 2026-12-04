# -*- coding: utf-8 -*-
"""시트 위치 확인 (2026-12-04, PC 에서 실행 — Jetson OpenCV 4.1.1 에는 aruco 가 없음).

팔이 관측 자세(LOOK)에 있을 때 Jetson /observe 사진(팔은 움직이지 않음)에서 시트 마커를 찾아
- 시트가 기준 위치(sheet_ref.json, 12/4 P1~P6 을 정할 때 위치)에서 얼마나 밀렸는지
- 지금 P1~P6 이 로봇 좌표로 어디인지
를 알려준다. 잡기는 P 좌표를 쓰지 않지만, 시트가 많이 밀리면 옆 시선에서 물체가 화면 끝에 걸릴 수 있다.

사용:  python sheet/sheet_check.py --jetson http://192.168.0.27:5001
       python sheet/sheet_check.py --bottles      (병 위치 정답 비교: 병을 십자 C1~C3 나 마커 가운데에 세우고 실행)
       python sheet/sheet_check.py --image 사진.jpg          (사진 파일로)
       python sheet/sheet_check.py --make-ref 사진1.jpg ...   (기준 위치 새로 저장)
마커가 물체에 가려도 1개만 보이면 잴 수 있다 (많을수록 정확).
"""
import argparse
import base64
import json
import math
import os
import sys
import urllib.request

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LAYOUT = json.load(open(os.path.join(HERE, "layout.json"), encoding="utf-8"))
REF_PATH = os.path.join(HERE, "sheet_ref.json")
WARN_MM = 15.0
# P1~P6 (시트 위 좌표, layout 틀): 대회 안내서 6쪽 비율 — 앞줄 = 시트 로봇쪽 변 + 61, 뒷줄 + 118, 좌우 ±70
EDGE = float(LAYOUT.get("robot_edge_x_mm", 110))
P_SHEET = {"P1": (EDGE + 61, 70), "P2": (EDGE + 61, 0), "P3": (EDGE + 61, -70),
           "P4": (EDGE + 118, 70), "P5": (EDGE + 118, 0), "P6": (EDGE + 118, -70)}


def _detector():
    return cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50),
                                   cv2.aruco.DetectorParameters())


def marker_pairs(img, H):
    """사진의 마커 모서리 -> (시트 좌표, 로봇 좌표) 쌍"""
    corners, ids, _ = _detector().detectMarkers(img)
    sheet, robot, seen = [], [], []
    if ids is None:
        return np.zeros((0, 2)), np.zeros((0, 2)), seen
    for cc, i in zip(corners, ids.ravel()):
        m = LAYOUT["markers"].get(str(int(i)))
        if m is None:
            continue
        seen.append(int(i))
        for k in range(4):
            q = H.dot([cc[0][k][0], cc[0][k][1], 1.0])
            sheet.append(m["corners"][k])
            robot.append(q[:2] / q[2])
    return np.array(sheet, float), np.array(robot, float), seen


def fit_pose(sheet, robot):
    """시트 좌표 -> 로봇 좌표 강체 변환 (회전 각도 deg, 이동 t)"""
    ca, cb = sheet.mean(0), robot.mean(0)
    U, _, Vt = np.linalg.svd((sheet - ca).T @ (robot - cb))
    R = (U @ Vt).T
    if np.linalg.det(R) < 0:
        Vt[-1] *= -1
        R = (U @ Vt).T
    t = cb - R @ ca
    res = np.linalg.norm(sheet @ R.T + t - robot, axis=1)
    return math.degrees(math.atan2(R[1, 0], R[0, 0])), t, float(res.mean())


def apply(ang, t, p):
    a = math.radians(ang)
    return np.array([p[0] * math.cos(a) - p[1] * math.sin(a), p[0] * math.sin(a) + p[1] * math.cos(a)]) + t


def get_image(jetson):
    url = jetson.rstrip("/") + "/observe?topcheck=0&side=0&crops=0"
    with urllib.request.urlopen(url, timeout=60) as r:
        d = json.loads(r.read().decode("utf-8"))
    buf = np.frombuffer(base64.b64decode(d["image_b64"]), np.uint8)
    return cv2.imdecode(buf, cv2.IMREAD_COLOR), d.get("objects", [])


def targets_sheet():
    """병을 세울 수 있는 정답 자리 (시트 좌표): 십자 C1~C3 + 마커 가운데"""
    t = {k: tuple(v) for k, v in LAYOUT.get("checks", {}).items()}
    for i, m in LAYOUT["markers"].items():
        c = np.mean(np.array(m["corners"], float), axis=0)
        t["M%s" % i] = (float(c[0]), float(c[1]))
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jetson", default=os.environ.get("JETSON_URL", "http://192.168.0.27:5001"))
    ap.add_argument("--image", default=None)
    ap.add_argument("--make-ref", nargs="+", default=None, help="기준 위치로 저장할 관측 자세 사진들")
    ap.add_argument("--bottles", action="store_true", help="검출된 병 위치를 가장 가까운 십자/마커 가운데와 비교")
    args = ap.parse_args()
    H = np.load(os.path.join(ROOT, "calib", "H.npy"))

    if args.make_ref:
        S, Rb = [], []
        for f in args.make_ref:
            s, r, _ = marker_pairs(cv2.imread(f), H)
            S.append(s)
            Rb.append(r)
        ang, t, res = fit_pose(np.concatenate(S), np.concatenate(Rb))
        json.dump(dict(angle_deg=ang, t=t.tolist(), residual_mm=res, note="12/4 P1~P6 정할 때 시트 위치 (관측 H 기준)"),
                  open(REF_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("기준 저장: 회전 %.2f도, 이동 (%.1f, %.1f), 맞춤 오차 %.1f mm -> %s" % (ang, t[0], t[1], res, REF_PATH))
        return

    objs = []
    if args.image:
        img = cv2.imread(args.image)
    else:
        img, objs = get_image(args.jetson)
    if img is None:
        sys.exit("사진을 못 받음")
    s, r, seen = marker_pairs(img, H)
    if len(seen) == 0:
        sys.exit("마커가 하나도 안 보임 -> 팔이 관측 자세인지, 시트가 화면 안에 있는지 확인")
    ang, t, res = fit_pose(s, r)
    print("보인 마커 %s, 맞춤 오차 %.1f mm" % (seen, res))
    ref = json.load(open(REF_PATH, encoding="utf-8")) if os.path.exists(REF_PATH) else None
    if ref:
        c = np.array([EDGE + 90, 0.0])             # 시트 가운데쯤에서 비교
        d = apply(ang, t, c) - apply(ref["angle_deg"], np.array(ref["t"]), c)
        print("기준 대비: 앞뒤 %+.1f mm (+ = 로봇에서 멀어짐), 좌우 %+.1f mm (+ = 로봇 왼쪽), 회전 %+.1f도"
              % (d[0], d[1], ang - ref["angle_deg"]))
        if np.hypot(*d) > WARN_MM or abs(ang - ref["angle_deg"]) > 5:
            print("[경고] 시트가 %.0f mm 밀림 -> 로봇쪽 변이 밑판 축에서 %d mm, 가운데선이 로봇 가운데에 오게 다시 놓으세요"
                  % (np.hypot(*d), EDGE))
        else:
            print("시트 위치 괜찮음 (%.0f mm 이내)" % WARN_MM)
    for k, p in P_SHEET.items():
        q = apply(ang, t, p)
        print("  %s 지금 로봇 좌표 (%.0f, %.0f)" % (k, q[0], q[1]))
    if args.bottles:
        tg = {k: apply(ang, t, p) for k, p in targets_sheet().items()}
        for o in objs:
            if o.get("x") is None or o["cls"] not in ("bita500", "defective"):
                continue
            k = min(tg, key=lambda n: np.hypot(tg[n][0] - o["x"], tg[n][1] - o["y"]))
            dx, dy = o["x"] - tg[k][0], o["y"] - tg[k][1]
            print("  병 %s (%.1f, %.1f) %s / 정답 %s (%.1f, %.1f) -> 앞뒤 %+.1f 좌우 %+.1f (거리 %.1f mm)"
                  % (o["cls"], o["x"], o["y"], o.get("note", ""), k, tg[k][0], tg[k][1], dx, dy, np.hypot(dx, dy)))


if __name__ == "__main__":
    main()
