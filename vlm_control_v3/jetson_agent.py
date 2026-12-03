#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Jetson Nano 로봇 제어 에이전트 HTTP 서버 (Python 3.6 호환).

역할:
- Jetson은 '눈(검출 + 중복박스 병합 + Crop 추출 + 좌표 변환)'과 '팔(IK + 서보 제어 + 안전 계층)'만 담당한다.
- 노트북(두뇌)이 HTTP로 현재 장면을 조회(/observe)하고, 검증된 단일 스텝 실행(/execute_step)을 요청한다.

실행 방법 (Jetson SSH 터미널):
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

# 경진대회 규정: 좌·우 2개 박스만 사용 (로봇 뒤에서 볼 때 기준)
DROP_ZONES = {
    "left": list(sort_l2.DROP["left"]),
    "right": list(sort_l2.DROP["right"]),
}

SLOT_COUNTS = {"left": 0, "right": 0}
MAX_MATCH_DIST_MM = 260.0   # R6-1 복구 시험 대응: 심판이 다른 칸(P1~P6)으로 물체를 옮겨도 매트 전체에서 다시 찾음
MIN_OBS_SCORE = 0.40
TOP_CHECK = True            # 2026-12-03: 위가 잘린 병은 손목을 올려 뚜껑을 보고 판정 (끄려면 False, 또는 /observe?topcheck=0)
TOP_BOTTLE_ASPECT = 1.3     # 손목 올림 화면 박스가 높이 >= 폭 x 이 값이면 병 (12/3 실측: 병 480x173, 480x226)
TOP_MATCH_PX = 140.0       # 두 화면에서 같은 병으로 보는 박스 좌우 중심 차이 (sort_l2.verify_clipped_class 와 같은 값)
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


def _box_iou(a, b):
    if not a or not b or len(a) != 4 or len(b) != 4:
        return 0.0
    ix = max(0.0, min(float(a[2]), float(b[2])) - max(float(a[0]), float(b[0])))
    iy = max(0.0, min(float(a[3]), float(b[3])) - max(float(a[1]), float(b[1])))
    inter = ix * iy
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, float(a[2]) - float(a[0])) * max(0.0, float(a[3]) - float(a[1]))
    area_b = max(0.0, float(b[2]) - float(b[0])) * max(0.0, float(b[3]) - float(b[1]))
    denom = area_a + area_b - inter
    return inter / denom if denom > 0.0 else 0.0


def _dedupe_overlapping_objects(raw_objs, iou_thres=0.45):
    """같은 물체 1개 위에 서로 다른 클래스(예: bita500 + defective) 박스가 겹쳐 잡힌 경우 1개로 합친다."""
    ordered = sorted(raw_objs, key=lambda o: -o.get("score", 0.0))
    kept = []
    for cand in ordered:
        cbox = cand.get("box")
        merged = False
        for prev in kept:
            if _box_iou(cbox, prev.get("box")) >= iou_thres:
                if prev["cls"] == "defective" and cand["cls"] != "defective":
                    prev["real_cls"] = cand["cls"]
                    if cand.get("x") is not None and cand.get("y") is not None:
                        prev["x"], prev["y"] = cand["x"], cand["y"]
                        prev["skip"] = cand.get("skip")
                elif cand["cls"] == "defective" and prev["cls"] != "defective":
                    prev["real_cls"] = prev["cls"]
                    prev["also_defective_score"] = cand.get("score")
                merged = True
                break
        if not merged:
            kept.append(cand)
    return kept


def _top_check(raw):
    """(2026-12-03) 관측 자세에서 위가 잘린 병은 뚜껑이 안 보여 판정을 믿을 수 없다.
    손목(4번 서보)만 한 번 올려 모든 대상 병을 다시 검출하고, 그 화면의 판정으로 cls/score 를 바꾼다.
    바닥 좌표 x, y 는 관측 자세(H 가 맞는 자세) 값을 그대로 둔다. 끝나면 관측 자세로 돌아온다.
    반환: 손목 올린 화면의 원본 사진 (crop 용, 실패 시 None)"""
    targets = [o for o in raw if o.get("x") is not None and sort_l2.needs_top_check(o)]
    if not targets:
        return None
    look_high = [arm.LOOK[0], arm.LOOK[1], arm.LOOK[2],
                 min(175, arm.LOOK[3] + sort_l2.LOOK_HIGH_DS4), arm.LOOK[4]]
    print("[뚜껑확인] 위가 잘린 병 %d개 -> 손목 +%d도 올려 재관측" % (len(targets), sort_l2.LOOK_HIGH_DS4))
    high_img = None
    try:
        arm.move_pose(look_high)
        high = detect_bridge.detect(settle=0.6, frames=4)
        high_img, _ = detect_bridge.request_frame(timeout=1.5)
    finally:
        arm.move_pose(arm.LOOK)
    cands = [h for h in high if h["cls"] in ("bita500", "defective") and h["score"] >= sort_l2.MIN_SCORE]
    used = set()
    for o in targets:
        u0 = (o["box"][0] + o["box"][2]) / 2.0
        near = [(abs((h["box"][0] + h["box"][2]) / 2.0 - u0), i) for i, h in enumerate(cands) if i not in used]
        near = [d for d in near if d[0] <= TOP_MATCH_PX]
        if not near:
            print("[뚜껑확인] %s (%.0f, %.0f) 재검출 실패 -> 관측 자세 판정 유지" % (o["cls"], o["x"], o["y"]))
            continue
        i = min(near)[1]
        used.add(i)
        best = cands[i]
        old = o["cls"]
        hb = best["box"]
        tall_high = (hb[3] - hb[1]) >= TOP_BOTTLE_ASPECT * max(1.0, hb[2] - hb[0])
        # 손목 올림 화면에선 병 전체가 세로로 길게 보인다 -> 관측 자세 색 규칙이 공(주황 라벨)으로 잘못 본 뒷줄 병도 바로잡는다
        was_bottle = old == "bita500" or o.get("shape") == "bita500" or tall_high
        o["cls"], o["score"] = best["cls"], best["score"]
        if best["cls"] == "bita500" or was_bottle:   # 위가 잘린 찌그러진 컵 등을 병으로 바꾸지 않도록
            o["real_cls"] = "bita500"
            o["shape"] = "bita500"
        o.pop("also_defective_score", None)
        o["top_checked"] = True
        o["high_box"] = best["box"]
        print("[뚜껑확인] %s -> %s (%.2f), 좌표 (%.0f, %.0f) 유지" % (old, o["cls"], o["score"], o["x"], o["y"]))
    return high_img


def observe_scene(move_to_look=False, include_image=True, include_crops=True, top_check=False):
    """현재 카메라 장면을 관측하여 (objects, image_b64) 를 반환한다.
    top_check=True 면 위가 잘린 병을 손목 올림 화면으로 다시 판정한다 (_top_check)."""
    if move_to_look:
        arm.move_pose(arm.LOOK)

    raw = detect_bridge.enrich(detect_bridge.detect())
    raw = [o for o in raw if o.get("score", 0.0) >= MIN_OBS_SCORE]
    raw = _dedupe_overlapping_objects(raw, iou_thres=0.45)
    raw.sort(key=lambda o: o["x"] if o.get("x") is not None else 1e9)

    look_img, high_img = None, None
    if top_check:
        try:
            import cv2
            look_img = cv2.imread(detect_bridge.FRAME)   # 손목 올린 사진이 덮어쓰기 전에 관측 자세 사진 보관
        except Exception:
            look_img = None
        high_img = _top_check(raw)

    objects = []
    for idx, o in enumerate(raw):
        ok_reach, reason = _check_reachability(o)
        item = dict(o)
        item["id"] = idx
        eff_cls = item.get("real_cls") or item.get("shape") or o["cls"]
        item["label_ko"] = LABEL_KO.get(eff_cls, eff_cls)
        item["pos_hint"] = _pos_hint(o.get("y"))
        item["reachable"] = ok_reach
        item["unreachable_reason"] = reason
        objects.append(item)

    image_b64 = None
    if include_image or include_crops:
        frame_path = detect_bridge.FRAME
        if not os.path.exists(frame_path):
            detect_bridge.request_frame(timeout=1.5)
        if os.path.exists(frame_path):
            try:
                import cv2
                raw_img = look_img if look_img is not None else cv2.imread(frame_path)
                if raw_img is not None:
                    h, w = raw_img.shape[:2]
                    annot = raw_img.copy() if include_image else None
                    for item in objects:
                        box = item.get("box")
                        if not box or len(box) != 4:
                            continue
                        x1, y1, x2, y2 = [int(v) for v in box]
                        if include_crops:
                            # 뚜껑 재확인한 병은 뚜껑이 보이는 손목 올림 사진에서 잘라 검사기(VLM)에 보낸다
                            src, sb = raw_img, (x1, y1, x2, y2)
                            if item.get("high_box") and high_img is not None:
                                src, sb = high_img, tuple(int(v) for v in item["high_box"])
                            sh_, sw_ = src.shape[:2]
                            bw = max(1, sb[2] - sb[0])
                            bh = max(1, sb[3] - sb[1])
                            pad_x = max(14, int(bw * 0.22))
                            pad_top = max(24, int(bh * 0.35))
                            pad_bot = max(12, int(bh * 0.15))
                            cx1 = max(0, sb[0] - pad_x)
                            cy1 = max(0, sb[1] - pad_top)
                            cx2 = min(sw_, sb[2] + pad_x)
                            cy2 = min(sh_, sb[3] + pad_bot)
                            crop = src[cy1:cy2, cx1:cx2]
                            if crop.size > 0:
                                ok_c, cbuf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
                                if ok_c:
                                    item["crop_b64"] = base64.b64encode(cbuf.tobytes()).decode("ascii")
                        if annot is not None:
                            cv2.rectangle(annot, (x1, y1), (x2, y2), (0, 255, 255), 1)
                            tag = "id=%d" % item["id"]
                            (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
                            ty = y2 + th + 6 if (y2 + th + 8 < h) else max(th + 4, y2 - 4)
                            tx = max(0, min(w - tw - 6, x1))
                            cv2.rectangle(annot, (tx, ty - th - 4), (tx + tw + 6, ty + 3), (0, 0, 0), -1)
                            cv2.putText(annot, tag, (tx + 3, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
                    if annot is not None:
                        ok_a, abuf = cv2.imencode(".jpg", annot, [cv2.IMWRITE_JPEG_QUALITY, 90])
                        if ok_a:
                            image_b64 = base64.b64encode(abuf.tobytes()).decode("ascii")
            except Exception:
                try:
                    with open(frame_path, "rb") as f:
                        image_b64 = base64.b64encode(f.read()).decode("ascii")
                except Exception:
                    image_b64 = None

    return objects, image_b64


# ---------------------------------------------------------------- /fast_state (Jetson 현장 버전에서 병합, 2026-12-01)
_FAST_H = [None]
_LAST_SERVOS = {"v": [90.0, 120.0, 0.0, 0.0, 90.0, 30.0], "t": 0.0}


def fast_state():
    """ROS 노드용 고속 상태: 최신 검출 1프레임 + 서보 각도 (settle 대기, 원본 프레임 요청, crop 생성 없음).
    팔이 움직이는 중(_ARM_LOCK 점유)에는 I2C 충돌을 피하려고 서보를 읽지 않고 마지막 값을 돌려준다(busy=True)."""
    t0 = time.time()
    if _FAST_H[0] is None:
        _FAST_H[0] = detect_bridge.load_H()
    raw = detect_bridge.detect(H=_FAST_H[0], settle=0.0, frames=1)
    raw = [o for o in raw if o.get("score", 0.0) >= MIN_OBS_SCORE]
    raw = _dedupe_overlapping_objects(raw, iou_thres=0.45)
    raw.sort(key=lambda o: o["x"] if o.get("x") is not None else 1e9)
    objects = []
    for idx, o in enumerate(raw):
        ok_reach, reason = _check_reachability(o)
        item = dict(o)
        item["id"] = idx
        eff_cls = item.get("real_cls") or item.get("shape") or o["cls"]
        item["label_ko"] = LABEL_KO.get(eff_cls, eff_cls)
        item["pos_hint"] = _pos_hint(o.get("y"))
        item["reachable"] = ok_reach
        item["unreachable_reason"] = reason
        objects.append(item)
    busy = True
    if _ARM_LOCK.acquire(False):
        busy = False
        try:
            sv = arm.read_servos()
            if all(v is not None for v in sv):
                _LAST_SERVOS["v"] = [float(v) for v in sv]
                _LAST_SERVOS["t"] = time.time()
        finally:
            _ARM_LOCK.release()
    return {
        "ok": True, "objects": objects, "servos": list(_LAST_SERVOS["v"]),
        "servo_age_s": round(time.time() - _LAST_SERVOS["t"], 3), "busy": busy,
        "server_ms": round((time.time() - t0) * 1000.0, 1), "t": time.time(),
    }


def _find_nearest_reachable(fresh_objs, target_cls, exp_x, exp_y, max_dist=MAX_MATCH_DIST_MM, alt_cls=None):
    """재관측 목록에서 목표 물체를 찾는다.
    R6-1 복구 시험에서 심판이 물체를 다른 칸(P1~P6)으로 옮겨도 매트 전체에서 다시 찾도록
    단일 후보는 거리 제한 없이, 다수 후보는 max_dist(260mm) 내에서 가장 가까운 물체를 매칭한다.
    """
    allowed = {target_cls}
    if alt_cls:
        allowed.add(alt_cls)
    cands = [o for o in fresh_objs if (o["cls"] in allowed or o.get("real_cls") in allowed) and o.get("reachable")]
    if not cands and target_cls != "defective":
        cands = [o for o in fresh_objs if o["cls"] == "defective" and o.get("reachable")]
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    if exp_x is None or exp_y is None:
        return cands[0]
    best = min(cands, key=lambda o: math.hypot(o["x"] - exp_x, o["y"] - exp_y))
    dist = math.hypot(best["x"] - exp_x, best["y"] - exp_y)
    if dist <= max(float(max_dist), MAX_MATCH_DIST_MM):
        return best
    return cands[0]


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


def pick_and_place_to_box(o, box, z_offset=0.0, real_cls=None):
    """sort_l2.pick_and_place 로직을 left/center/right 3개 구역으로 확장 실행."""
    if box not in DROP_ZONES:
        return False, "알 수 없는 목표 구역: %s" % box, None

    o_eff = dict(o)
    eff_real = real_cls or o.get("real_cls") or o.get("shape")
    if o_eff["cls"] == "defective" and eff_real in sort_l2.GRASP:
        o_eff["cls"] = eff_real

    z, grip, rnd = sort_l2.grasp_of(o_eff)
    roll = sort_l2.roll_of(o_eff)
    gx, gy = o["x"], o["y"]
    cg = sort_l2.cup_grasp(o_eff) if o_eff["cls"] == "cup" else None
    if cg:
        gx, gy, z, grip, roll = cg
    if z_offset:
        z = max(6.0, z + float(z_offset))
    if rnd:
        r = math.hypot(gx, gy) or 1.0
        gx = gx + gx / r * sort_l2.ROUND_FWD
        gy = gy + gy / r * sort_l2.ROUND_FWD
    elif sort_l2.effective_cls(o_eff) == "bita500" and sort_l2.BITA_FWD != 0.0:
        r = math.hypot(gx, gy) or 1.0
        gx = gx + gx / r * sort_l2.BITA_FWD
        gy = gy + gy / r * sort_l2.BITA_FWD

    if not arm.pick(gx, gy, z_grasp=z, grip=grip, lift=sort_l2.LIFT, round_obj=rnd, roll=roll,
                    on_grasp=sort_l2.diag_grasp_photo(o_eff["cls"])):
        sort_l2.diag_log(o_eff, box, z, grip, roll, rnd, False, "집기 이동 실패", src="agent")
        return False, "집기 이동 실패", None

    time.sleep(0.3)
    g = arm.read_servos()[5]
    margin = sort_l2.EMPTY_MARGIN_CLS.get(o_eff["cls"], sort_l2.EMPTY_MARGIN)
    if g is not None and g >= grip - margin:
        arm.gripper(arm.GRIP_OPEN)
        sort_l2.diag_log(o_eff, box, z, grip, roll, rnd, False, "빈손", g, src="agent")
        return False, "빈손 감지 (그리퍼 %d / 닫는 값 %d)" % (g, grip), None
    sort_l2.diag_log(o_eff, box, z, grip, roll, rnd, True, "들어 올림", g, src="agent")

    slots = DROP_ZONES[box]
    slot_idx = SLOT_COUNTS[box] % len(slots)
    dx, dy = slots[slot_idx]
    drop_z = z + sort_l2.DROP_ABOVE
    drop_plan, _ = arm.plan_xyz(dx, dy, drop_z, roll)
    if drop_plan is None:
        return False, "놓을 자리(%s: %d,%d) IK 실패" % (box, dx, dy), [dx, dy]
    drop_s1 = drop_plan[0][0]
    cur_s1 = arm._last[0]
    arm.move_pose([cur_s1, 135, 0, 55, 90])
    arm.move_pose([drop_s1, 135, 0, 55, 90])
    if not arm.move_xyz(dx, dy, drop_z, roll):
        return False, "놓을 자리(%s: %d,%d) 이동 실패" % (box, dx, dy), [dx, dy]

    arm.gripper(arm.GRIP_OPEN)
    arm.move_pose([drop_s1, 135, 0, 55, 90])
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
            host_only = (self.headers.get("Host") or "127.0.0.1:5001").split(":")[0]
            self._send_json(200, {
                "ok": True,
                "service": "DOFBOT L3~L5 Jetson Control Agent",
                "camera_stream": "http://%s:5000" % host_only,
                "hardware_available": arm._arm is not None,
                "look_pose": arm.LOOK,
                "slot_counts": dict(SLOT_COUNTS),
                "boxes": list(DROP_ZONES.keys()),
            })
            return

        if parsed.path == "/fast_state":
            try:
                self._send_json(200, fast_state())
            except Exception as e:
                self._send_json(500, {"ok": False, "error": str(e)})
            return

        if parsed.path == "/observe":
            move_look = qs.get("look", ["0"])[0] == "1"
            want_img = qs.get("image", ["1"])[0] != "0"
            want_crops = qs.get("crops", ["1"])[0] != "0"
            want_top = TOP_CHECK and qs.get("topcheck", ["1"])[0] != "0"
            try:
                with _ARM_LOCK:
                    objs, img_b64 = observe_scene(
                        move_to_look=move_look, include_image=want_img, include_crops=want_crops,
                        top_check=want_top
                    )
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
            real_cls = req.get("real_cls")
            box = req.get("box")
            exp_x = req.get("x")
            exp_y = req.get("y")
            reobserve = bool(req.get("reobserve", True))
            z_offset = float(req.get("z_offset", 0.0) or 0.0)
            match_radius = float(req.get("match_radius", MAX_MATCH_DIST_MM) or MAX_MATCH_DIST_MM)

            if not target_cls or box not in DROP_ZONES:
                self._send_json(400, {"ok": False, "error": "cls 또는 box 파라미터 오류"})
                return

            try:
                with _ARM_LOCK:
                    arm.move_pose(arm.LOOK)
                    if reobserve:
                        fresh_objs, _ = observe_scene(move_to_look=False, include_image=False, include_crops=False)
                        target = _find_nearest_reachable(
                            fresh_objs, target_cls, exp_x, exp_y, max_dist=match_radius, alt_cls=real_cls
                        )
                        if target is None:
                            time.sleep(0.4)
                            fresh_objs, _ = observe_scene(move_to_look=False, include_image=False, include_crops=False)
                            target = _find_nearest_reachable(
                                fresh_objs, target_cls, exp_x, exp_y, max_dist=match_radius, alt_cls=real_cls
                            )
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

                    ok, note, drop_xy = pick_and_place_to_box(target, box, z_offset=z_offset, real_cls=real_cls)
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
    ap = argparse.ArgumentParser(description="Jetson DOFBOT L3~L5 HTTP Control Agent")
    ap.add_argument("--host", default="0.0.0.0", help="바인딩 주소 (기본: 0.0.0.0)")
    ap.add_argument("--port", type=int, default=5001, help="포트 번호 (기본: 5001)")
    args = ap.parse_args()

    srv = ThreadingHTTPServer((args.host, args.port), AgentHandler)
    print("=" * 60)
    print("[Jetson Agent] DOFBOT L3~L5 제어 서버 시작: http://%s:%d" % (args.host, args.port))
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
