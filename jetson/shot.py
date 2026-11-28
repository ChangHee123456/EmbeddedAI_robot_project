#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
시험지 1장 촬영 (Jetson Nano, 모터 사용 안 함)
사용:
  python3 shot.py --set white --kind bg                      # 배경(빈 A4)
  python3 shot.py --set white --kind obj --items "eraser@C"  # 물체 1개
  python3 shot.py --set white --kind obj --items "cup@L-N;AA@R-F"  # 여러 개(놓인 전체 목록)
  python3 shot.py --set white --kind empty                   # 오탐 확인용 빈 화면
  python3 shot.py --set white --drop 12                      # 12번 사진을 불량으로 표시(파일은 남김)
위치 표기: 좌우 L/C/R(기준점에서 왼쪽 5cm/가운데/오른쪽 5cm) - 앞뒤 N/M/F(로봇 쪽 4cm/가운데/먼 쪽 4cm), C=C-M
저장: ~/work/vla/testset/{set}/images/{번호}.jpg, 기록은 ~/work/vla/testset/{set}/meta.jsonl
"""
import argparse
import json
import os
import time

import cv2
import numpy as np

ROOT = os.path.expanduser("~/work/vla/testset")
ARM_POSE = None


def arm_angles():
    try:
        from Arm_Lib import Arm_Device
        arm = Arm_Device()
        time.sleep(0.05)
        return [arm.Arm_serial_servo_read(i) for i in range(1, 7)]
    except Exception:
        return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--set", required=True)
    p.add_argument("--kind", choices=["bg", "obj", "empty"])
    p.add_argument("--items", default="")
    p.add_argument("--note", default="")
    p.add_argument("--drop", type=int)
    a = p.parse_args()

    d = os.path.join(ROOT, a.set)
    os.makedirs(os.path.join(d, "images"), exist_ok=True)
    meta = os.path.join(d, "meta.jsonl")
    rows = []
    if os.path.exists(meta):
        rows = [json.loads(l) for l in open(meta) if l.strip()]

    if a.drop is not None:
        with open(meta, "a") as f:
            f.write(json.dumps({"drop": a.drop, "time": time.strftime("%H:%M:%S")}, ensure_ascii=False) + "\n")
        print("drop", a.drop)
        return

    idx = max([r.get("idx", -1) for r in rows] + [-1]) + 1
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    for _ in range(15):  # 버퍼 비우기 + 자동 노출 안정
        cap.read()
    ok, f = cap.read()
    cap.release()
    if not ok:
        print("캡처 실패")
        return
    name = "%03d.jpg" % idx
    cv2.imwrite(os.path.join(d, "images", name), f, [cv2.IMWRITE_JPEG_QUALITY, 95])
    items = []
    for it in [s for s in a.items.split(";") if s.strip()]:
        c, _, pos = it.partition("@")
        items.append({"cls": c.strip(), "pos": pos.strip()})
    row = {
        "idx": idx, "file": name, "kind": a.kind, "items": items, "note": a.note,
        "brightness": round(float(np.mean(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY))), 1),
        "arm": arm_angles(), "time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(meta, "a") as fo:
        fo.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
