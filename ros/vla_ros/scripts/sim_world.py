#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""[PC 전용] MuJoCo 세계 노드: 실물의 '팔 장치 + YOLO 서버' 자리를 대신한다.

  구독  /sim/servo_cmd   {"s6": [...], "t_ms": n}      (arm_node 의 가짜 Arm_Lib 가 보냄)
        /vla/done        계획이 끝나면 결과 판정 출력
  발행  /sim/servo_state [s1..s6]                       50 Hz
        /sim/dets        yolo_dets.json 과 같은 형식 + extra(방향·컵 실제값)   10 Hz
        /sim/judge       물체별 성공/실패 (끝날 때)
물리는 실제 시간에 맞춰 진행한다 (팔 노드의 time.sleep 이 실제 시간이므로).
"""
import os
import sys
import threading
import time

import rospy

import _common as C

sys.path.insert(0, C.SIM_DIR)
import sim_core  # noqa: E402


def main():
    rospy.init_node("sim_world")
    C.use_ctrl()
    import json
    import detect_bridge
    import dofbot_kin
    sim_core.S1_ZERO = float(getattr(dofbot_kin, "S1_ZERO", 90.0))   # sim 팔의 정면 각도 = 그 코드가 믿는 실물 정면 각도
    rospy.loginfo("[sim] 제어 코드 %s, S1_ZERO %.1f", os.path.dirname(dofbot_kin.__file__), sim_core.S1_ZERO)

    with open(os.path.join(rospy.get_param("~ctrl_dir", C.DEFAULT_CTRL), "calib", "calib.json")) as f:
        look = json.load(f)["look_pose"][:5]
    scene = rospy.get_param("~scene", "l2_basic")
    sim = sim_core.Sim(scene, rospy.get_param("~jitter", 0.0), rospy.get_param("~seed", 0),
                       look=look, view=rospy.get_param("~view", False), speed=1.0)
    vis = sim_core.SimVision(sim, detect_bridge.load_H(), detect_bridge.CAM)
    lock = threading.Lock()

    p_state = C.pub("/sim/servo_state")
    p_dets = C.pub("/sim/dets")
    p_judge = C.pub("/sim/judge", latch=True)

    def on_cmd(msg):
        d = C.parse(msg)
        with lock:
            sim.command(d["s6"], d["t_ms"])

    def judge():
        with lock:
            rows = sim_core.judge(sim)
        ok = sum(r["result"] == "성공" for r in rows)
        rospy.loginfo("[sim 판정] %d / %d 성공 (scene=%s)", ok, len(rows), scene)
        for r in rows:
            rospy.loginfo("  %-10s 시작 %-11s -> 끝 %-16s %s", r["cls"], r["start"], r["end"], r["result"])
        C.send(p_judge, {"ok": ok, "n": len(rows), "rows": rows})

    rospy.Subscriber("/sim/servo_cmd", C.String, on_cmd, queue_size=50)
    rospy.Subscriber("/vla/done", C.String, lambda m: judge(), queue_size=1)
    rospy.on_shutdown(judge)

    dt = 0.01
    t0 = time.time()
    k = 0
    rospy.loginfo("[sim_world] scene=%s 시작 (실시간)", scene)
    while not rospy.is_shutdown():
        with lock:
            sim.step(dt)
            k += 1
            if k % 2 == 0:
                C.send(p_state, [sim.read_servo(i) for i in range(1, 7)])
            if k % 10 == 0:
                d = vis.dets()
                extra = {}
                for b in d["dets"]:
                    name = vis.last.get(tuple(b[:4]))
                    if name is None:
                        continue
                    pos = sim.body_pos(name)
                    o = vis.enrich([{"cls": b[5], "box": b[:4], "x": pos[0], "y": pos[1]}])[0]
                    extra[",".join(str(v) for v in b[:4])] = {kk: o[kk] for kk in ("axis_deg", "elong", "cup") if kk in o}
                d["t"] = time.time()             # 다른 노드의 time.time() 과 같은 시계
                d["extra"] = extra
                C.send(p_dets, d)
        ahead = t0 + k * dt - time.time()
        if ahead > 0:
            time.sleep(ahead)


if __name__ == "__main__":
    main()
