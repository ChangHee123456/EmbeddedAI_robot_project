#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""비전 노드: detect_bridge(기존 코드)로 검출 결과를 로봇 기준 mm 로 바꿔 발행.

  구독  /vision/request  {"id": n}
  발행  /vision/scene    {"id", "t_req", "t_done", "objs": [...]}  (objs = detect_bridge.enrich(detect()) 그대로)
backend:=real  스트리밍 서버(yolo_cam_web.py)가 쓰는 /dev/shm/yolo_dets.json 을 읽음 (지금 방식 그대로)
backend:=sim   /sim/dets 토픽을 읽음 (sim_world)
"""
import threading
import time

import rospy

import _common as C


def main():
    rospy.init_node("vision_node")
    C.use_ctrl()
    import detect_bridge
    backend = rospy.get_param("~backend", "real")

    if backend == "sim":
        last = {"d": None}
        cv = threading.Condition()

        def on_dets(msg):
            with cv:
                last["d"] = C.parse(msg)
                cv.notify_all()
        rospy.Subscriber("/sim/dets", C.String, on_dets, queue_size=1)

        def read_dets(after=0.0, timeout=3.0):
            end = time.time() + timeout
            with cv:
                while last["d"] is None or last["d"]["t"] <= after:
                    if time.time() > end:
                        raise RuntimeError("/sim/dets 가 오지 않음 (sim_world 켜져 있는지)")
                    cv.wait(0.1)
                return last["d"]

        def enrich(objs, H=None):
            ex = (last["d"] or {}).get("extra", {})
            for o in objs:
                o.update(ex.get(",".join(str(v) for v in o["box"]), {}))
            return objs
        detect_bridge.read_dets = read_dets
        detect_bridge.enrich = enrich

    p_scene = C.pub("/vision/scene")

    def on_req(msg):
        r = C.parse(msg)
        t_req = C.now()
        try:
            objs = detect_bridge.enrich(detect_bridge.detect())
            err = None
        except Exception as e:
            objs, err = [], str(e)
        C.send(p_scene, {"id": r.get("id"), "t_req": t_req, "t_done": C.now(), "objs": objs, "error": err})
        rospy.loginfo("[vision] id=%s 검출 %d개 (%.2fs)%s", r.get("id"), len(objs), C.now() - t_req,
                      "" if err is None else " 오류: " + err)

    rospy.Subscriber("/vision/request", C.String, on_req, queue_size=1)
    rospy.loginfo("[vision_node] backend=%s 준비", backend)
    rospy.spin()


if __name__ == "__main__":
    main()
