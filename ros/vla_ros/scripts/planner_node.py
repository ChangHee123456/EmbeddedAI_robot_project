#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""계획 노드: 명령을 받아 '관측 -> 고르기 -> 팔에 지시 -> 결과' 를 반복 (sort_l2 의 main 루프를 노드로 나눈 것).

  구독  /vla/command   "sort" (지금은 L2 분류만. VLM 계획은 나중에 여기서 HTTP 로 받아 붙인다)
        /vision/scene, /arm/result
  발행  /vision/request, /vla/step
        /vla/metrics   {"step", "cls", "detect_s", "plan_s", "act_s", "total_s", "ok"}   <- 지연 측정 ('최적화' 자료)
        /vla/done      끝 (요약)
고르는 규칙은 sort_l2.plan / side_of / FAILED 그대로 쓴다. 이 노드는 모터를 쓰지 않는다.
"""
import threading

import rospy

import _common as C


class Waiter(object):
    """id 가 맞는 답이 올 때까지 기다리는 우편함."""

    def __init__(self, topic):
        self.cv, self.box = threading.Condition(), {}
        rospy.Subscriber(topic, C.String, self._on, queue_size=10)

    def _on(self, msg):
        d = C.parse(msg)
        with self.cv:
            self.box[d.get("id")] = d
            self.cv.notify_all()

    def wait(self, i, timeout):
        end = C.now() + timeout
        with self.cv:
            while i not in self.box:
                left = end - C.now()
                if left <= 0 or rospy.is_shutdown():
                    return None
                self.cv.wait(min(left, 0.2))
            return self.box.pop(i)


def main():
    rospy.init_node("planner_node")
    C.use_ctrl()
    C.no_hardware()                     # 계획은 IK 계산만 쓴다 -> 이 프로세스는 I2C 를 열지 않음
    import dofbot_arm as arm
    import sort_l2
    if rospy.get_param("~backend", "real") == "sim":
        C.sim_tweaks(arm, sort_l2)
    max_n = int(rospy.get_param("~max", 12))

    p_req, p_step = C.pub("/vision/request"), C.pub("/vla/step")
    p_met, p_done = C.pub("/vla/metrics"), C.pub("/vla/done")
    scenes, results = Waiter("/vision/scene"), Waiter("/arm/result")
    busy = threading.Lock()
    seq = [0]

    def run(cmd):
        if not busy.acquire(False):
            rospy.logwarn("[planner] 이미 실행 중 -> 무시: %s", cmd)
            return
        try:
            count = {"right": 0, "left": 0}
            done, okn, t_all = 0, 0, C.now()
            while done < max_n and not rospy.is_shutdown():
                seq[0] += 1
                i = seq[0]
                t0 = C.now()
                C.send(p_req, {"id": i})
                sc = scenes.wait(i, 10.0)
                if sc is None or sc.get("error"):
                    rospy.logerr("[planner] 관측 실패: %s", None if sc is None else sc["error"])
                    break
                t1 = C.now()
                rows, o = sort_l2.plan(sc["objs"])
                t2 = C.now()
                for r, why in rows:
                    rospy.loginfo("  %-9s %.2f (%s, %s) %s", r["cls"], r["score"], r.get("x"), r.get("y"),
                                  ("-> " + sort_l2.side_of(r["cls"])) if why is None else ("제외: " + why))
                if o is None:
                    rospy.loginfo("[planner] 집을 물체 없음 -> 끝")
                    break
                side = sort_l2.side_of(o["cls"])
                C.send(p_step, {"id": i, "obj": o, "slot": count[side]})
                res = results.wait(i, 120.0)
                t3 = C.now()
                if res is None:
                    rospy.logerr("[planner] 팔 응답 없음 (120s)")
                    break
                C.send(p_met, {"step": i, "cls": o["cls"], "detect_s": round(t1 - t0, 3), "plan_s": round(t2 - t1, 4),
                               "act_s": round(t3 - t2, 2), "total_s": round(t3 - t0, 2), "ok": res["ok"]})
                rospy.loginfo("[planner] %s -> %s : %s", o["cls"], side, res["note"])
                done += 1
                if res.get("dry"):
                    rospy.loginfo("[planner] 계산만 모드 -> 한 번만 하고 끝")
                    break
                if res["ok"]:
                    count[side] += 1
                    okn += 1
                else:
                    sort_l2.FAILED.append((o["cls"], o["x"], o["y"]))
            C.send(p_done, {"cmd": cmd, "moved": okn, "tried": done, "total_s": round(C.now() - t_all, 1)})
            rospy.loginfo("[planner] 끝: %d개 시도, %d개 성공, %.0fs", done, okn, C.now() - t_all)
        finally:
            busy.release()

    def on_cmd(msg):
        cmd = msg.data.strip()
        rospy.loginfo("[planner] 명령: %s", cmd)
        threading.Thread(target=run, args=(cmd,)).start()

    rospy.Subscriber("/vla/command", C.String, on_cmd, queue_size=1)
    rospy.loginfo("[planner_node] 준비. 예: rostopic pub -1 /vla/command std_msgs/String \"data: sort\"")
    auto = rospy.get_param("~autostart", "")
    if auto:
        rospy.sleep(float(rospy.get_param("~autostart_delay", 3.0)))
        on_cmd(C.String(data=auto))
    rospy.spin()


if __name__ == "__main__":
    main()
