# -*- coding: utf-8 -*-
"""진단: 물체 하나를 놓고 dofbot_arm.pick 을 직접 불러, 명령마다 '목표 그리퍼 끝(FK)' vs 'sim 실제 그리퍼 끝'을 출력.

    python sim/debug_pick.py square 262 63
    python sim/debug_pick.py eraser 260 -30 --yaw 30 --roll -37   # 물체 회전, 손목 회전
    python sim/debug_pick.py cup 261 18 25 --obj-x 285 --obj-y 20 --roll -90 --grip 120   # 컵 벽 잡기
"""
import json
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
CTRL = os.path.join(os.path.dirname(HERE), "vlm_control_v3")
sys.path.insert(0, HERE)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import scenes
import sim_core

cls, x, y = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
def _opt(k, default):
    return float(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else default


z = float(sys.argv[4]) if len(sys.argv) > 4 and not sys.argv[4].startswith("--") else None
yaw, roll = _opt("--yaw", 0.0), _opt("--roll", 0.0)
grip = _opt("--grip", 170.0)
ox, oy = _opt("--obj-x", x), _opt("--obj-y", y)      # 물체 위치 (기본 = 잡는 위치). 컵 벽 잡기 등
corr = "--corr-real" not in sys.argv
scenes.SCENES["dbg"] = [(cls, ox, oy, yaw)]
with open(os.path.join(CTRL, "calib", "calib.json")) as f:
    look = json.load(f)["look_pose"][:5]
sim = sim_core.Sim("dbg", look=look)
fake = types.ModuleType("Arm_Lib")
fake.Arm_Device = lambda: sim_core.SimArm(sim)
sys.modules["Arm_Lib"] = fake
sys.path.insert(0, CTRL)
import dofbot_arm as arm
import dofbot_kin as K
import sort_l2

arm.time = sim_core.SimTime(sim)
if corr:
    arm.CORR = (0.0, 0.0, 0.0)
_orig = arm._send


def _send(s6, t_ms=None):
    _orig(s6, t_ms)
    tx, ty, tz, p = K.fk(K.servo_to_q(s6[:5]))
    a = sim.tcp()
    fl, fr = sim.d.geom("pad_l").xpos * 1000, sim.d.geom("pad_r").xpos * 1000
    print("  명령 끝 (%4.0f,%4.0f,%4.0f) pitch %3.0f | sim 실제 (%4.0f,%4.0f,%4.0f) | 차이 z %+5.1f  그리퍼 %3d->읽기 %3d"
          % (tx, ty, tz, p, a[0], a[1], a[2], a[2] - tz, s6[5], sim.read_servo(6)))
    print("      패드 L (%4.0f,%4.0f,%4.0f) R (%4.0f,%4.0f,%4.0f) | 물체 (%4.0f,%4.0f,%4.0f)"
          % (tuple(fl) + tuple(fr) + tuple(sim.body_pos(sim.items[0][0]))))
    ob = sim.d.body(sim.items[0][0]).id
    for c in sim.d.contact[:sim.d.ncon]:
        b1, b2 = sim.m.geom_bodyid[c.geom1], sim.m.geom_bodyid[c.geom2]
        n1, n2 = sim.m.geom(c.geom1).name, sim.m.geom(c.geom2).name
        if "table" in (n1, n2) and ob not in (b1, b2):
            g = c.geom2 if n1 == "table" else c.geom1
            print("      접촉: 바닥 <-> %s geom%d at (%4.0f,%4.0f,%4.0f)"
                  % ((sim.m.body(sim.m.geom_bodyid[g]).name, g) + tuple(c.pos * 1000)))
        if ob in (b1, b2):
            other = c.geom2 if b1 == ob else c.geom1
            nm = sim.m.geom(other).name or "%s 의 geom%d" % (sim.m.body(sim.m.geom_bodyid[other]).name, other)
            print("      접촉: 물체 <-> %s  at (%4.0f,%4.0f,%4.0f)" % ((nm,) + tuple(c.pos * 1000)))


arm._send = _send
if "--open" in sys.argv:                                # 미리 벌림 폭 (mm). 기본은 GRIP_OPEN(30) = 최대
    arm.GRIP_OPEN = int(round(sim_core.grip_width_to_servo(_opt("--open", 2 * sim_core.FINGER_OPEN))))
zg = z if z is not None else sort_l2.GRASP.get(cls, (15, 170))[0]
print("물체 %s (%.0f, %.0f), 잡는 높이 %.0f, CORR %s" % (cls, x, y, zg, arm.CORR))
ok = arm.pick(x, y, z_grasp=zg, grip=grip, lift=65, roll=roll)
p = sim.body_pos(sim.items[0][0])
print("pick 결과 %s, 물체 위치 (%.0f, %.0f, %.0f), 그리퍼 읽기 %d" % (ok, p[0], p[1], p[2], sim.read_servo(6)))
