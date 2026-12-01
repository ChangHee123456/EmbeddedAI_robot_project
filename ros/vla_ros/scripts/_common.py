# -*- coding: utf-8 -*-
"""노드 공통: 기존 제어 코드(vlm_control_v3) 경로, JSON 메시지, sim 보정값.

기존 코드는 한 글자도 고치지 않는다. 노드가 import 해서 쓰고, sim 일 때만 메모리에서 부품을 바꿔 끼운다.
Python 3.6 (Jetson) ~ 3.12 (PC) 모두에서 돌게 쓴다.
"""
import json
import os
import sys
import time
import types

import rospy
from std_msgs.msg import String

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
DEFAULT_CTRL = os.path.join(REPO, "vlm_control_v3")
SIM_DIR = os.path.join(REPO, "sim")

try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:
    pass


def use_ctrl():
    """~ctrl_dir 파라미터(기본: 저장소 vlm_control_v3) 를 import 경로에 넣는다."""
    d = rospy.get_param("~ctrl_dir", DEFAULT_CTRL)
    d = os.path.expanduser(d)
    if d not in sys.path:
        sys.path.insert(0, d)
    return d


def no_hardware():
    """Arm_Lib 를 못 찾게 해서 dofbot_arm 을 DRY-RUN 으로 만든다 (계획 노드, 계산만 모드용)."""
    sys.modules["Arm_Lib"] = None


def pub(topic, latch=False):
    return rospy.Publisher(topic, String, queue_size=10, latch=latch)


def send(p, obj):
    p.publish(String(data=json.dumps(obj, ensure_ascii=False)))


def parse(msg):
    try:
        return json.loads(msg.data)
    except ValueError:
        return {"text": msg.data}


def now():
    return time.time()


# ---------------------------------------------------------------- sim 일 때 맞춰야 하는 값 (run_sim.py 와 같게)
def sim_tweaks(arm, sort_l2):
    """run_sim.py 가 하는 sim 보정을 그대로: 팔 CORR = sim 터치 테스트 값, 닿지 않는 놓는 자리 제외, ROLL_SIGN."""
    if SIM_DIR not in sys.path:
        sys.path.insert(0, SIM_DIR)
    import run_sim
    arm.CORR = run_sim.SIM_CORR
    for side, slots in list(sort_l2.DROP.items()):
        sort_l2.DROP[side] = [s for s in slots if all(arm.plan_xyz(s[0], s[1], z)[0] for z in (15, 60, 110))]
    sort_l2.ROLL_SIGN = float(rospy.get_param("~roll_sign", -1.0))


def fake_arm_lib(state_getter, cmd_pub):
    """Arm_Lib 자리에 끼울 가짜 모듈: 서보 명령은 /sim/servo_cmd 로 보내고, 읽기는 /sim/servo_state 최신값."""
    class Dev(object):
        def Arm_serial_servo_write6(self, s1, s2, s3, s4, s5, s6, t_ms):
            send(cmd_pub, {"s6": [s1, s2, s3, s4, s5, s6], "t_ms": t_ms})

        def Arm_serial_servo_read(self, i):
            s = state_getter()
            return None if s is None else s[i - 1]

    m = types.ModuleType("Arm_Lib")
    m.Arm_Device = Dev
    sys.modules["Arm_Lib"] = m
