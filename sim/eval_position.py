# -*- coding: utf-8 -*-
"""위치 추정 오차 표: 물체 하나를 격자 위치에 놓고 detect_bridge.detect() 결과(x,y)와 foot_xy(바닥 접점+반지름)를 실제 위치와 비교.
팔은 관측 자세에 그대로 두고 비전만 본다 (vlm_control_v3 코드는 고치지 않음).

    python sim/eval_position.py bita500 cup square
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CTRL = os.path.join(os.path.dirname(HERE), "vlm_control_v3")
sys.path.insert(0, HERE)
sys.path.insert(0, CTRL)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np

import scenes
import sim_core
import detect_bridge

with open(os.path.join(CTRL, "calib", "calib.json")) as f:
    LOOK = json.load(f)["look_pose"][:5]
XS = [190, 220, 250, 280, 310]
YS = [-60, 0, 60]


def one(cls, x, y):
    scenes.SCENES["ev"] = [(cls, x, y, 0)]
    sim = sim_core.Sim("ev", look=LOOK)
    vis = sim_core.SimVision(sim, detect_bridge.load_H(), detect_bridge.CAM)
    st = sim_core.SimTime(sim)
    detect_bridge.time = st
    detect_bridge.read_dets = lambda after=0.0, timeout=3.0: vis.dets()
    objs = detect_bridge.detect(settle=0.05, frames=1)
    if not objs:
        return None
    o = objs[0]
    p = sim.body_pos(sim.items[0][0])
    top_cut = o["box"][1] <= 2
    e_c = math.hypot(o["x"] - p[0], o["y"] - p[1]) if o.get("x") is not None else float("nan")
    e_f = math.hypot(o["foot_xy"][0] - p[0], o["foot_xy"][1] - p[1]) if o.get("foot_xy") else float("nan")
    return top_cut, e_c, e_f, o.get("note", "")


def main():
    for cls in sys.argv[1:] or ["bita500", "cup"]:
        print("\n%s  (오차 mm: 현재 방식 / 바닥접점 방식, *=위끝 잘림)" % cls)
        print("   y/x " + "".join("%14d" % x for x in XS))
        for y in YS:
            cells = []
            for x in XS:
                r = one(cls, x, y)
                cells.append("%14s" % ("안보임" if r is None else "%s%5.1f /%5.1f" % ("*" if r[0] else " ", r[1], r[2])))
            print("  %4d " % y + "".join(cells))


if __name__ == "__main__":
    main()
