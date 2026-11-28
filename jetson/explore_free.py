#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
자유 이동 촬영 (Jetson Nano + DOFBOT, stream_cap.py 서버 필요)
- 안전 범위 안에서 무작위 자세 -> 화면에서 '흰 종이와 다른 덩어리'(물체 후보)를 찾음 (1차 모델 사용 안 함)
- 화면 안에 통째로 들어온 덩어리가 1개 이상이면 저장, 이어서 덩어리 중심이 화면 가운데로 오게 보정 후 한 장 더
- 이미 저장한 자세와 모든 관절이 4도 이내로 같으면 건너뜀
사용: python3 explore_free.py --set white --arr A --target 30 --max-moves 70 --seed 1
"""
import argparse
import json
import os
import random
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen

import cv2
import numpy as np

os.environ.setdefault("MAX_S2", "140")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pose_explore as pe  # noqa: E402

# 안전 범위 (이전 탐색에서 걸림 없이 움직인 범위)
ENV = {1: (60, 118), 2: (115, 135), 3: (0, 25), 4: (0, 15)}
W, H = 640, 480


def http_json(path, **q):
    with urlopen("http://localhost:5000%s?%s" % (path, urlencode(q)), timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def raw_frame():
    with urlopen("http://localhost:5000/raw", timeout=10) as r:
        b = r.read()
    return cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR)


def blobs(f):
    """흰 종이 위 물체 후보 덩어리 bbox 목록 (x1,y1,x2,y2). 조향용 대략값."""
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
    gray = cv2.GaussianBlur(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    m1 = ((hsv[:, :, 1] > 45) | (hsv[:, :, 2] < 110)).astype(np.uint8) * 255
    edges = cv2.Canny(gray, 60, 150)
    m2 = cv2.dilate(edges, np.ones((3, 3), np.uint8))
    m = cv2.morphologyEx(m1 | m2, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    # 내부 채우기(테두리만 잡힌 흰 물체용)
    cnts = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]
    m = np.zeros_like(m)
    cv2.drawContours(m, cnts, -1, 255, -1)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < 1500 or min(w, h) < 25:
            continue
        if a / float(w * h) < 0.25:  # 종이 이음선 같은 가는 선 제거
            continue
        if w > 0.8 * W:  # 화면 가로를 거의 다 덮는 띠 = 종이 밖 책상
            continue
        out.append((x, y, x + w, y + h))
    return out


def inside(b, mg=8):
    return b[0] > mg and b[1] > mg and b[2] < W - mg and b[3] < H - mg


def move_to(target, cur):
    """2~4번 먼저, 1번(회전) 단독. 걸림 시 False."""
    step1 = {1: cur[1], 2: target[2], 3: target[3], 4: target[4]}
    got, bad = pe.go(step1, cur)
    if bad:
        return False, bad
    if target[1] != cur[1]:
        got, bad = pe.go(dict(target), cur)
        if bad:
            return False, bad
    return True, None


def clamp(p):
    return {j: int(min(max(p[j], ENV[j][0]), ENV[j][1])) for j in (1, 2, 3, 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="white")
    ap.add_argument("--arr", required=True)
    ap.add_argument("--target", type=int, default=30)
    ap.add_argument("--max-moves", type=int, default=70)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    random.seed(a.seed)

    start = [pe.read(i) for i in range(1, 5)]
    if None in start:
        print("각도 읽기 실패", start)
        sys.exit(1)
    cur = {j: start[j - 1] for j in (1, 2, 3, 4)}
    saved_poses, saved, moves = [], 0, 0
    http_json("/say", text="배치%s 자유 촬영 중 - 손 넣지 마세요" % a.arr)

    def dup(p):
        return any(all(abs(p[j] - q[j]) <= 4 for j in (1, 2, 3, 4)) for q in saved_poses)

    def try_save(tag):
        nonlocal saved
        time.sleep(0.6)
        f = raw_frame()
        bs = blobs(f)
        full = [b for b in bs if inside(b)]
        p = {j: cur[j] for j in (1, 2, 3, 4)}
        if not full or dup(p):
            return bs, False
        note = "arr=%s;pose=%d,%d,%d,%d;%s;blobs=%d" % (a.arr, p[1], p[2], p[3], p[4], tag, len(bs))
        r = http_json("/snap", set=a.set, kind="obj", note=note)
        saved_poses.append(p)
        saved += 1
        print("저장 %s %s 덩어리 %d(통째 %d)" % (r.get("file"), tag, len(bs), len(full)))
        sys.stdout.flush()
        return bs, True

    while saved < a.target and moves < a.max_moves:
        tgt = clamp({j: random.randint(*ENV[j]) for j in (1, 2, 3, 4)})
        ok, bad = move_to(tgt, cur)
        moves += 1
        if not ok:
            print("걸림 감지 %s -> 중단" % (bad,))
            break
        bs, _ = try_save("rand")
        if bs:
            # 덩어리 전체의 중심을 화면 가운데로 보정 (s1: 좌우, s2: 앞뒤)
            cx = np.mean([(b[0] + b[2]) / 2.0 for b in bs])
            cy = np.mean([(b[1] + b[3]) / 2.0 for b in bs])
            dx, dy = (cx - W / 2) / (W / 2), (cy - H / 2) / (H / 2)
            if abs(dx) > 0.2 or abs(dy) > 0.2:
                ref = clamp({1: cur[1] - dx * 12, 2: cur[2] - dy * 10, 3: cur[3], 4: cur[4]})
                ok, bad = move_to(ref, cur)
                moves += 1
                if not ok:
                    print("걸림 감지 %s -> 중단" % (bad,))
                    break
                try_save("center")
    # 끝나면 기준 자세로
    move_to({1: 89, 2: 135, 3: 0, 4: 0}, cur)
    http_json("/say", text="배치%s 촬영 끝: %d장 (이동 %d회)" % (a.arr, saved, moves))
    print("완료: 저장 %d장, 이동 %d회" % (saved, moves))


if __name__ == "__main__":
    main()
