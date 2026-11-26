#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""팔 노드: 계획 노드가 고른 물체 하나를 집어 놓는다 (sort_l2.pick_and_place, 기존 코드 그대로).

  구독  /vla/step    {"id", "obj": {...}, "slot": n}
  발행  /arm/result  {"id", "ok", "note", "t_start", "t_end", "dry"}
        /arm/state   "idle" | "busy"
backend:=real execute:=false (기본)  Arm_Lib 를 안 불러 모터를 쓰지 않음 (서보 명령만 출력)
backend:=real execute:=true          실제 모터 동작 - 반드시 사람 확인 후
backend:=sim                         /sim/servo_* 로 sim_world 의 가상 팔을 움직임
"""
import threading

import rospy

import _common as C


def main():
    rospy.init_node("arm_node")
    C.use_ctrl()
    backend = rospy.get_param("~backend", "real")
    execute = bool(rospy.get_param("~execute", False))

    if backend == "sim":
        state = {"s": None}
        got = threading.Event()

        def on_state(msg):
            state["s"] = C.parse(msg)
            got.set()
        rospy.Subscriber("/sim/servo_state", C.String, on_state, queue_size=1)
        C.fake_arm_lib(lambda: state["s"], C.pub("/sim/servo_cmd"))
        rospy.loginfo("[arm_node] sim_world 서보 상태 기다리는 중")
        while not got.wait(0.5):
            if rospy.is_shutdown():
                return
        execute = True                  # sim 은 실물 모터가 없다
    elif not execute:
        C.no_hardware()

    import dofbot_arm as arm            # 여기서 Arm_Lib 가 결정된다 (위에서 고른 것)
    import sort_l2
    if backend == "sim":
        C.sim_tweaks(arm, sort_l2)

    p_res = C.pub("/arm/result")
    p_state = C.pub("/arm/state", latch=True)
    C.send(p_state, "idle")
    if execute:
        arm.move_pose(arm.LOOK)

    def on_step(msg):
        s = C.parse(msg)
        o, slot = s["obj"], int(s.get("slot", 0))
        C.send(p_state, "busy")
        t0 = C.now()
        try:
            ok, note = sort_l2.pick_and_place(o, slot)
            arm.move_pose(arm.LOOK)
        except Exception as e:
            ok, note = False, "예외: %s" % e
        C.send(p_res, {"id": s.get("id"), "ok": ok, "note": note, "t_start": t0, "t_end": C.now(),
                       "dry": not execute})
        C.send(p_state, "idle")
        rospy.loginfo("[arm] id=%s %s %s (%.1fs)", s.get("id"), "완료" if ok else "실패", note, C.now() - t0)

    rospy.Subscriber("/vla/step", C.String, on_step, queue_size=1)
    rospy.loginfo("[arm_node] backend=%s execute=%s 준비", backend, execute)
    rospy.spin()


if __name__ == "__main__":
    main()
