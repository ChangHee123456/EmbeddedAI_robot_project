#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
여러 자세 순회 촬영 (stream_cap.py 서버가 떠 있어야 함)
사용: python3 sweep.py --set white --kind bg
      python3 sweep.py --set white --kind obj --scene 3
- 자세 이동은 pose_explore.go() 사용 (10도씩, 걸림 감지, 회전은 단독)
- 각 자세 도착 후 http://localhost:5000/snap 호출, note 에 pose/scene 기록
- 끝나면 P0(기준 자세)로 복귀
"""
import argparse
import json
import os
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen

os.environ.setdefault("MAX_S2", "140")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pose_explore as pe  # noqa: E402

POSES = {
    "P0": (89, 135, 0, 0),
    "P1": (77, 135, 0, 0),
    "P2": (101, 135, 0, 0),
    "P3": (89, 125, 10, 0),
    "P4": (89, 130, 15, 0),
    "PL": (63, 135, 0, 0),
    "PR": (115, 135, 0, 0),
    "PF": (89, 130, 25, 0),
    "PN": (89, 115, 0, 0),
}
# (자세이름, 촬영여부) - 회전은 단독으로만 가능하므로 같은 높이에서 경유
ROUTE = [("P0", 1), ("P1", 1), ("PL", 1), ("P0", 0), ("P2", 1), ("PR", 1), ("P0", 0),
         ("P3", 1), ("P4", 1), ("PF", 1), ("PN", 1), ("P0", 0)]


def http(path, **q):
    with urlopen("http://localhost:5000%s?%s" % (path, urlencode(q)), timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--set", default="white")
    p.add_argument("--kind", default="obj")
    p.add_argument("--scene", default="")
    a = p.parse_args()

    start = [pe.read(i) for i in range(1, 5)]
    if None in start:
        print("각도 읽기 실패", start)
        sys.exit(1)
    cur = {j: start[j - 1] for j in (1, 2, 3, 4)}
    http("/say", text="로봇 촬영 중 - 손 넣지 마세요")
    prev = dict(cur)
    for name, shoot in ROUTE:
        wp = POSES[name]
        pose = {1: wp[0], 2: wp[1], 3: wp[2], 4: wp[3]}
        got, bad = pe.go(pose, cur)
        if bad:
            print("%s 이상 %s -> 이전 자세 복귀 후 중단" % (name, bad))
            if got is not None:
                pe.go(dict(prev), cur)
            http("/say", text="중단됨: 로봇 걸림 감지")
            sys.exit(2)
        prev = dict(pose)
        if shoot:
            time.sleep(0.6)
            note = "pose=%s" % name + (";scene=%s" % a.scene if a.scene else "")
            r = http("/snap", set=a.set, kind=a.kind, note=note)
            print(name, r.get("file"), "밝기", r.get("brightness"), "각도", r.get("arm"))
            sys.stdout.flush()
    http("/say", text="촬영 끝 - 다음 안내를 기다리세요")


if __name__ == "__main__":
    main()
