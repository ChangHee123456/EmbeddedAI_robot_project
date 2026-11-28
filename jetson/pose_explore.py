#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
촬영 자세 탐색 (Jetson Nano + DOFBOT). 서보 1~4 사용, 5(손목 회전)/6(집게) 고정.
사용: TAG=r python3 pose_explore.py "s1,s2,s3,s4;s1,s2,s3,s4;..."
안전 규칙
- 관절마다 최대 10도씩, 0.4초에 걸쳐 이동
- 끝단을 들어 올리는 동작 먼저(3번 증가, 2번 감소), 내리는 동작 나중(2번 증가, 3번 감소)
- 1번(회전)은 다른 관절이 그대로일 때만 단독으로 돌림 (높은 자세에서만 회전하도록 경유점 구성)
- 2번은 MAX_S2 초과 금지 (앞으로 숙여 물체에 닿는 것 방지)
- 도착 후 읽은 각도와 목표 차이가 6도 초과면 걸림으로 보고 이전 자세로 복귀 후 중단
- 자세마다 사진 저장: ~/work/vla/pose/{TAG}{번호}_{s1}_{s2}_{s3}_{s4}.jpg
"""
import os
import sys
import time

import cv2
from Arm_Lib import Arm_Device

OUT = os.path.expanduser("~/work/vla/pose")
STEP = 10
STEP_MS = 400
TOL = 6
MAX_S2 = int(os.environ.get("MAX_S2", "95"))

arm = Arm_Device()
time.sleep(0.2)


def read(i, tries=5):
    for _ in range(tries):
        a = arm.Arm_serial_servo_read(i)
        if a is not None:
            return a
        time.sleep(0.03)
    return None


def write(i, a, ms):
    for _ in range(3):
        arm.Arm_serial_servo_write(i, int(a), ms)
        time.sleep(0.01)


def move_joint(j, cur, tgt):
    while cur != tgt:
        nxt = cur + max(-STEP, min(STEP, tgt - cur))
        write(j, nxt, STEP_MS)
        time.sleep(STEP_MS / 1000.0 + 0.1)
        cur = nxt
    return cur


def go(pose, cur):
    """pose, cur: dict {1:..,2:..,3:..,4:..}"""
    if pose[2] > MAX_S2:
        return None, [("s2>MAX", pose[2], MAX_S2)]
    others_same = all(pose[j] == cur[j] for j in (2, 3, 4))
    if pose[1] != cur[1] and not others_same:
        return None, [("회전은 단독으로만", pose, cur)]
    order = []
    if pose[3] > cur[3]:
        order.append(3)
    if pose[2] < cur[2]:
        order.append(2)
    order.append(4)
    if pose[2] > cur[2]:
        order.append(2)
    if pose[3] < cur[3]:
        order.append(3)
    order.append(1)
    for j in order:
        cur[j] = move_joint(j, cur[j], pose[j])
    time.sleep(0.5)
    got = {j: read(j) for j in (1, 2, 3, 4)}
    # 목표가 범위 끝(0/180)이면 살짝 넘어가 읽기 None 이 날 수 있음 -> 그 경우만 걸림으로 보지 않음
    bad = [(j, pose[j], got[j]) for j in (1, 2, 3, 4)
           if (got[j] is None and pose[j] not in (0, 180)) or (got[j] is not None and abs(got[j] - pose[j]) > TOL)]
    got = {j: (pose[j] if got[j] is None else got[j]) for j in got}
    return got, bad


def snap(cap, name):
    for _ in range(8):
        cap.read()
    ok, f = cap.read()
    if ok:
        cv2.imwrite(os.path.join(OUT, name), f)
    return ok


def main():
    wps = [tuple(int(v) for v in p.split(",")) for p in sys.argv[1].split(";")]
    tag = os.environ.get("TAG", "p")
    os.makedirs(OUT, exist_ok=True)
    start = [read(i) for i in range(1, 7)]
    print("시작 각도:", start)
    if None in start[0:4]:
        print("1~4번 각도 읽기 실패 -> 중단")
        sys.exit(1)
    cur = {j: start[j - 1] for j in (1, 2, 3, 4)}
    prev = dict(cur)
    cap = cv2.VideoCapture(0)
    for n, wp in enumerate(wps):
        pose = {1: wp[0], 2: wp[1], 3: wp[2], 4: wp[3]}
        got, bad = go(pose, cur)
        if bad:
            print("%s%02d %s 이상 %s -> 이전 자세로 복귀 후 중단" % (tag, n, wp, bad))
            if got is not None:
                go(dict(prev), cur)
            break
        name = "%s%02d_%d_%d_%d_%d.jpg" % (tag, n, wp[0], wp[1], wp[2], wp[3])
        snap(cap, name)
        print("%s%02d 목표 %s 읽음 %s" % (tag, n, wp, [got[j] for j in (1, 2, 3, 4)]))
        sys.stdout.flush()
        prev = dict(pose)
    cap.release()
    print("최종 각도:", [read(i) for i in range(1, 7)])


if __name__ == "__main__":
    main()
