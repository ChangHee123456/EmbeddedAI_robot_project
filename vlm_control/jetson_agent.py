#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Jetson Nano 로봇 제어 에이전트 HTTP 서버 (Python 3.6 호환).

역할:
- Jetson은 '눈(검출 + 좌표 변환)'과 '팔(IK + 서보 제어 + 안전 계층)'만 담당한다.
- 노트북(두뇌)이 HTTP로 현재 장면을 조회(/observe)하고, 검증된 단일 스텝 실행(/execute_step)을 요청한다.

실행 방법 (Jetson SSH 터미널):
    # 1. 카메라 스트리밍 서버(yolo_cam_web.py)가 켜져 있어야 함 (:5000)
    # 2. 제어 에이전트 실행 (:5001)
    cd ~/work/vla/ctrl
    python3 jetson_agent.py --port 5001
"""
import argparse
import base64
import csv
import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import os
from socketserver import ThreadingMixIn
import threading
import time
from urllib.parse import parse_qs, urlparse

import dofbot_arm as arm
import detect_bridge
from domain_config import LABEL_KO
import sort_l2

HERE = os.path.dirname(os.path.abspath(__file__))

# 내려놓는 구역 3곳 (단위 mm, 로봇 베이스 기준: x=앞, y>0 왼쪽, y<0 오른쪽)
# - left / right: sort_l2.py 에서 검증된 8개 슬롯 그대로 사용
# - center: 로봇 앞쪽 중앙 띠 (x=125~155mm, y=-45~+45mm).
#           베이스 판(x<100mm) 밖이면서 카메라 주 관측 영역(x>=170mm) 앞쪽이라 시야를 가리지 않고 IK 해(z=15~95mm) 모두 검증됨.
DROP_ZONES = {
    "left": list(sort_l2.DROP["left"]),
    "center": [
        (135, 0), (135, -45), (135, 45),
        (155, -25), (155, 25),
        (125, -30), (125, 30), (150, 0),
    ],
    "right": list(sort_l2.DROP["right"]),
}

SLOT_COUNTS = {"left": 0, "center": 0, "right": 0}
MAX_MATCH_DIST_MM = 95.0    # 다단계 실행 중 재관측 시 같은 물체로 인정할 최대 이동 거리 (mm)
MIN_OBS_SCORE = 0.40        # 장면 목록에 포함할 최소 검출 신뢰도
_ARM_LOCK = threading.Lock()


def _pos_hint(y):
    if y is None:
        return "미상"
    if y > 25.0:
        return "왼쪽"
    if y < -25.0:
        return "오른쪽"
    return "가운데"


def _check_reachability(o):
    """sort_l2.plan() 과 동일한 기준으로 파지 가능 여부를 판정한다."""
    if o.get("skip") or o.get("x") is None or o.get("y") is None:
        return False, o.get("skip") or "좌표 계산 불가(화면 잘림)"
    if o["score"] < sort_l2.MIN_SCORE:
        return False, "신뢰도 낮음(%.2f < %.2f)" % (o["score"], sort_l2.MIN_SCORE)
    if o["x"] > sort_l2.MAX_X:
        return False, "너무 멂(x=%.0fmm > %.0fmm)" % (o["x"], sort_l2.MAX_X)
    z, _, _ = sort_l2.grasp_of(o)
    for zz in (z, z + sort_l2.LIFT):
        p, err = arm.plan_xyz(o["x"], o["y"], zz)
        if p is None:
            return False, "팔이 닿지 않음(%s)" % err
    return True, None


def observe_scene(move_to_look=False, include_image=True):
    """현재 카메라 장면을 관측하여 (objects, image_b64) 를 반환한다."""
    if move_to_look:
        arm.move_pose(arm.LOOK)

    raw = detect_bridge.enrich(detect_bridge.detect())
    raw = [o for o in raw if o.get("score", 0.0) >= MIN_OBS_SCORE]
    raw.sort(key=lambda o: o["x"] if o.get("x") is not None else 1e9)

    objects = []
    for idx, o in enumerate(raw):
        ok_reach, reason = _check_reachability(o)
        item = dict(o)
        item["id"] = idx
        item["label_ko"] = LABEL_KO.get(o["cls"], o["cls"])
        item["pos_hint"] = _pos_hint(o.get("y"))
        item["reachable"] = ok_reach
        item["unreachable_reason"] = reason
        objects.append(item)

    image_b64 = None
    if include_image:
        frame_path = detect_bridge.FRAME
        if not os.path.exists(frame_path):
            detect_bridge.request_frame(timeout=1.5)
        if os.path.exists(frame_path):
            try:
                with open(frame_path, "rb") as f:
                    image_b64 = base64.b64encode(f.read()).decode("ascii")
            except Exception:
                image_b64 = None

    return objects, image_b64


def _find_nearest_reachable(fresh_objs, target_cls, exp_x, exp_y):
    """재관측 목록에서 target_cls 와 같고 (exp_x, exp_y) 에 가장 가까운 도달 가능 물체를 찾는다."""
    cands = [o for o in fresh_objs if o["cls"] == target_cls and o.get("reachable")]
    if not cands:
        return None
    if exp_x is None or exp_y is None:
        return cands[0]
    best = min(cands, key=lambda o: math.hypot(o["x"] - exp_x, o["y"] - exp_y))
    dist = math.hypot(best["x"] - exp_x, best["y"] - exp_y)
    if dist <= MAX_MATCH_DIST_MM:
        return best
    if len(cands) == 1 and dist <= 140.0:
        return best
    return None


def _log_execution(cls_name, score, x, y, box, ok, note):
    d = os.path.join(HERE, "logs")
    if not os.path.isdir(d):
        os.makedirs(d)
    path = os.path.join(d, "l3_%s.csv" % datetime.date.today().strftime("%Y%m%d"))
    is_new = not os.path.exists(path)
    with open(path, "a") as f:
        w = csv.writer(f)
        if is_new:
            w.writerow(["time", "cls", "score", "x", "y", "box", "result", "note"])
        w.writerow([time.strftime("%H:%M:%S"), cls_name, score, x, y, box, "ok" if ok else "fail", note])


def pick_and_place_to_box(o, box):
    """sort_l2.pick_and_place 로직을 left/center/right 3개 구역으로 확장 실행."""
    if box not in DROP_ZONES:
        return False, "알 수 없는 목표 구역: %s" % box, None

    z, grip, rnd = sort_l2.grasp_of(o)
    roll = sort_l2.roll_of(o)
    gx, gy = o["x"], o["y"]
    cg = sort_l2.cup_grasp(o) if o["cls"] == "cup" else None
    if cg:
        gx, gy, z, grip, roll = cg
    if rnd:
        r = math.hypot(gx, gy) or 1.0
        gx = gx + gx / r * sort_l2.ROUND_FWD
        gy = gy + gy / r * sort_l2.ROUND_FWD

    if not arm.pick(gx, gy, z_grasp=z, grip=grip, lift=sort_l2.LIFT, round_obj=rnd, roll=roll):
        return False, "집기 이동 실패", None

    time.sleep(0.3)
    g = arm.read_servos()[5]
    margin = sort_l2.EMPTY_MARGIN_CLS.get(o["cls"], sort_l2.EMPTY_MARGIN)
    if g is not None and g >= grip - margin:
        arm.gripper(arm.GRIP_OPEN)
        return False, "빈손 감지 (그리퍼 %d / 닫는 값 %d)" % (g, grip), None

    slots = DROP_ZONES[box]
    slot_idx = SLOT_COUNTS[box] % len(slots)
    dx, dy = slots[slot_idx]
    drop_z = z + sort_l2.DROP_ABOVE
    carry_z = max(sort_l2.CARRY_Z, z + 45.0)

    for zz in (carry_z, drop_z):
        if not arm.move_xyz(dx, dy, zz, roll):
            return False, "놓을 자리(%s: %d,%d) 이동 실패" % (box, dx, dy), [dx, dy]

    arm.gripper(arm.GRIP_OPEN)
    arm.move_xyz(dx, dy, sort_l2.CARRY_Z)
    return True, "%s 슬롯#%d (%d, %d) 완료 (그리퍼 %s)" % (box, slot_idx, dx, dy, g), [dx, dy]


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


class AgentHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("[jetson_agent] " + (fmt % args), flush=True)

    def _send_json(self, status_code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path in ("/", "/health"):
            self._send_json(200, {
                "ok": True,
                "service": "DOFBOT L3 Jetson Control Agent",
                "camera_stream": "http://192.168.0.20:5000",
                "hardware_available": arm._arm is not None,
                "look_pose": arm.LOOK,
                "slot_counts": dict(SLOT_COUNTS),
                "boxes": list(DROP_ZONES.keys()),
            })
            return

        if parsed.path == "/observe":
            move_look = qs.get("look", ["0"])[0] == "1"
            want_img = qs.get("image", ["1"])[0] != "0"
            try:
                with _ARM_LOCK:
                    objs, img_b64 = observe_scene(move_to_look=move_look, include_image=want_img)
                self._send_json(200, {
                    "ok": True,
                    "objects": objs,
                    "image_b64": img_b64,
                    "slot_counts": dict(SLOT_COUNTS),
                })
            except Exception as e:
                self._send_json(500, {"ok": False, "error": str(e)})
            return

        self._send_json(404, {"ok": False, "error": "Not found: %s" % parsed.path})

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            req = self._read_json()
        except Exception as e:
            self._send_json(400, {"ok": False, "error": "잘못된 JSON 요청: %s" % e})
            return

        if parsed.path == "/reset_slots":
            with _ARM_LOCK:
                for k in SLOT_COUNTS:
                    SLOT_COUNTS[k] = 0
            self._send_json(200, {"ok": True, "slot_counts": dict(SLOT_COUNTS)})
            return

        if parsed.path == "/execute_step":
            target_cls = req.get("cls")
            box = req.get("box")
            exp_x = req.get("x")
            exp_y = req.get("y")
            reobserve = bool(req.get("reobserve", True))

            if not target_cls or box not in DROP_ZONES:
                self._send_json(400, {"ok": False, "error": "cls 또는 box 파라미터 오류"})
                return

            try:
                with _ARM_LOCK:
                    arm.move_pose(arm.LOOK)
                    if reobserve:
                        fresh_objs, _ = observe_scene(move_to_look=False, include_image=False)
                        target = _find_nearest_reachable(fresh_objs, target_cls, exp_x, exp_y)
                        if target is None:
                            self._send_json(200, {
                                "ok": False,
                                "note": "재관측 시 %s(예상 %.0f, %.0f) 물체를 찾지 못했거나 닿지 않음"
                                        % (target_cls, exp_x or 0, exp_y or 0),
                            })
                            return
                    else:
                        target = req.get("object")
                        if not target:
                            self._send_json(400, {"ok": False, "error": "reobserve=false 일 때 object 필요"})
                            return

                    ok, note, drop_xy = pick_and_place_to_box(target, box)
                    arm.move_pose(arm.LOOK)
                    _log_execution(target["cls"], target.get("score", 0.0), target["x"], target["y"], box, ok, note)
                    if ok:
                        SLOT_COUNTS[box] += 1

                    self._send_json(200, {
                        "ok": ok,
                        "note": note,
                        "matched_cls": target["cls"],
                        "matched_xy": [target["x"], target["y"]],
                        "drop_xy": drop_xy,
                        "slot_counts": dict(SLOT_COUNTS),
                    })
            except Exception as e:
                try:
                    arm.move_pose(arm.LOOK)
                except Exception:
                    pass
                self._send_json(500, {"ok": False, "error": str(e)})
            return

        self._send_json(404, {"ok": False, "error": "Not found: %s" % parsed.path})


def main():
    ap = argparse.ArgumentParser(description="Jetson DOFBOT L3 HTTP Control Agent")
    ap.add_argument("--host", default="0.0.0.0", help="바인딩 주소 (기본: 0.0.0.0)")
    ap.add_argument("--port", type=int, default=5001, help="포트 번호 (기본: 5001)")
    args = ap.parse_args()

    srv = ThreadingHTTPServer((args.host, args.port), AgentHandler)
    print("=" * 60)
    print("[Jetson Agent] DOFBOT L3 제어 서버 시작: http://%s:%d" % (args.host, args.port))
    print("  - 하드웨어 연결 여부 : %s" % ("연결됨 (실제 구동 가능)" if arm._arm is not None else "DRY-RUN (Arm_Lib 없음)"))
    print("  - 관측 자세 (LOOK)   : %s" % (arm.LOOK,))
    print("  - 지원 구역 (BOXES)  : %s" % (list(DROP_ZONES.keys()),))
    print("  - 종료하려면 Ctrl+C")
    print("=" * 60, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[Jetson Agent] 종료합니다.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
