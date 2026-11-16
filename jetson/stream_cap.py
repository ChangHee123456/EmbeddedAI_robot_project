#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
시험지 촬영용 스트리밍 + 캡처 서버 (Jetson Nano, Python 3.6, 모터 사용 안 함)
- 브라우저: http://<젯슨IP>:5000/        카메라 원본 + 안내선(3x3, 기준점) + 안내 문구
- 캡처:     /snap?set=white&kind=obj&items=eraser@C&note=   -> 최신 원본 프레임 저장(안내선 없음)
            kind: bg(배경) | obj(물체) | empty(빈 화면)
            items: "cls@pos;cls@pos"  pos 예: C, L-N, R-F (좌우 L/C/R, 앞뒤 N=로봇쪽/M/F=먼쪽)
- 불량 표시: /drop?set=white&idx=12
- 안내 문구: /say?text=...
- 저장: ~/work/vla/testset/{set}/images/NNN.jpg, 기록 ~/work/vla/testset/{set}/meta.jsonl
- 모델 추론은 하지 않음 (수집 중 모델 결과를 보지 않기 위해)
[2차 학습 수집용 추가]
- 연속 저장: /rec?on=1&set=train2&tag=s01&items=pingpong&bg=mat&light=room  -> /rec?on=0 (저장 장수 반환)
  INTERVAL초마다 저장, 직전 저장 사진과 거의 같으면(DIFF 미만) 건너뜀
  저장: ~/work/vla/collect/{set}/images/{tag}_NNN.jpg, 기록 ~/work/vla/collect/{set}/meta.jsonl
- 현재 자세 기록: /pose?p=P1
- 폰 버튼: 화면의 [촬영 시작]/[건너뛰기]/[끝내기] -> /btn?b=go|skip|stop, collect.py 가 /btn_poll 로 받아감
"""
import json
import os
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np

ROOT = os.path.expanduser("~/work/vla/testset")
PORT = int(os.environ.get("PORT", "5000"))
COLLECT = os.path.expanduser("~/work/vla/collect")
INTERVAL = float(os.environ.get("INTERVAL", "1.2"))  # 순회(약 35초)당 약 15~20장
DIFF = float(os.environ.get("DIFF", "2.0"))
CENTER = (int(os.environ.get("CX", "310")), int(os.environ.get("CY", "255")))  # 연필 점 위치(픽셀)

state = {"frame": None, "say": "준비 중", "last": "", "lock": threading.Lock(),
         "rec": None, "pose": "", "btn": ""}


def rec_save(f):
    r = state["rec"]
    now = time.time()
    if now - r["t"] < INTERVAL:
        return
    r["t"] = now
    small = cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (64, 48)).astype(np.float32)
    if r["prev"] is not None and float(np.mean(np.abs(small - r["prev"]))) < DIFF:
        return
    r["prev"] = small
    d = os.path.join(COLLECT, r["set"])
    name = "%s_%03d.jpg" % (r["tag"], r["n"])
    cv2.imwrite(os.path.join(d, "images", name), f, [cv2.IMWRITE_JPEG_QUALITY, 92])
    r["n"] += 1
    row = {"file": name, "tag": r["tag"], "items": r["items"], "bg": r["bg"], "light": r["light"],
           "note": r["note"], "pose": state["pose"],
           "brightness": round(float(np.mean(small)), 1), "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    with open(os.path.join(d, "meta.jsonl"), "a") as fo:
        fo.write(json.dumps(row, ensure_ascii=False) + "\n")
    state["last"] = "연속 저장 %s: %d장" % (r["tag"], r["n"])


def rec_ctl(q):
    g = lambda k, dv="": q.get(k, [dv])[0]
    if g("on") == "1":
        d = os.path.join(COLLECT, g("set", "train2"))
        os.makedirs(os.path.join(d, "images"), exist_ok=True)
        state["rec"] = {"set": g("set", "train2"), "tag": g("tag", "x"), "items": g("items"), "bg": g("bg"),
                        "light": g("light"), "note": g("note"), "n": 0, "t": 0.0, "prev": None}
        return {"ok": True}
    r, state["rec"] = state["rec"], None
    return {"ok": True, "saved": r["n"] if r else 0}


def cam_loop():
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    while True:
        ok, f = cap.read()
        if ok:
            with state["lock"]:
                state["frame"] = f
            if state["rec"] is not None:
                try:
                    rec_save(f)
                except Exception as e:
                    state["last"] = "저장 오류: %s" % e
        else:
            time.sleep(0.05)


def overlay(f):
    g = f.copy()
    h, w = g.shape[:2]
    for x in (w // 3, 2 * w // 3):
        cv2.line(g, (x, 0), (x, h), (0, 200, 255), 1)
    for y in (h // 3, 2 * h // 3):
        cv2.line(g, (0, y), (w, y), (0, 200, 255), 1)
    cx, cy = CENTER
    cv2.drawMarker(g, (cx, cy), (0, 0, 255), cv2.MARKER_CROSS, 24, 2)
    return g


def arm_angles():
    try:
        from Arm_Lib import Arm_Device
        arm = Arm_Device()
        time.sleep(0.05)
        return [arm.Arm_serial_servo_read(i) for i in range(1, 7)]
    except Exception:
        return None


def snap(q):
    st = q.get("set", ["white"])[0]
    kind = q.get("kind", ["obj"])[0]
    d = os.path.join(ROOT, st)
    os.makedirs(os.path.join(d, "images"), exist_ok=True)
    meta = os.path.join(d, "meta.jsonl")
    rows = [json.loads(l) for l in open(meta) if l.strip()] if os.path.exists(meta) else []
    idx = max([r.get("idx", -1) for r in rows] + [-1]) + 1
    time.sleep(0.4)  # 손 뺀 직후 프레임 피하기
    with state["lock"]:
        f = None if state["frame"] is None else state["frame"].copy()
    if f is None:
        return {"error": "프레임 없음"}
    name = "%03d.jpg" % idx
    cv2.imwrite(os.path.join(d, "images", name), f, [cv2.IMWRITE_JPEG_QUALITY, 95])
    items = []
    for it in [s for s in q.get("items", [""])[0].split(";") if s.strip()]:
        c, _, pos = it.partition("@")
        items.append({"cls": c.strip(), "pos": pos.strip()})
    row = {
        "idx": idx, "file": name, "kind": kind, "items": items, "note": q.get("note", [""])[0],
        "brightness": round(float(np.mean(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY))), 1),
        "arm": arm_angles(), "time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(meta, "a") as fo:
        fo.write(json.dumps(row, ensure_ascii=False) + "\n")
    state["last"] = "저장됨: %s (%s)" % (name, ", ".join(i["cls"] for i in items) or kind)
    return row


PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>시험지 촬영</title>
<style>body{background:#111;color:#eee;font-family:sans-serif;text-align:center;margin:0;padding:12px}
#say{font-size:28px;font-weight:bold;color:#ffd84d;margin:8px}#last{color:#8fd;margin:4px}
img{max-width:100%%;border:2px solid #444}</style></head><body>
<div id="say"></div><div id="last"></div>
<div style="margin:8px"><button onclick="b('go')" style="font-size:24px;padding:10px 22px;background:#2a7;color:#fff;border:0;border-radius:8px">촬영 시작</button>
<button onclick="b('skip')" style="font-size:18px;padding:10px 14px">건너뛰기</button>
<button onclick="b('stop')" style="font-size:18px;padding:10px 14px">끝내기</button></div>
<img src="/stream">
<p style="color:#999">빨간 십자 = 연필 점(기준점), 주황 선 = 3x3 안내선 (저장 사진에는 안 들어감)</p>
<script>
function b(x){fetch('/btn?b='+x)}
async function poll(){try{const r=await fetch('/state');const j=await r.json();
document.getElementById('say').textContent=j.say;document.getElementById('last').textContent=j.last;}catch(e){}
setTimeout(poll,700)}poll();
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/":
            b = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif u.path == "/raw":  # 안내선 없는 최신 원본 프레임 (자유 이동 판단용, 저장 안 함)
            with state["lock"]:
                f = None if state["frame"] is None else state["frame"].copy()
            if f is None:
                self.send_response(503)
                self.end_headers()
                return
            ok, buf = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 90])
            b = buf.tobytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif u.path == "/state":
            self._json({"say": state["say"], "last": state["last"]})
        elif u.path == "/say":
            state["say"] = q.get("text", [""])[0]
            self._json({"ok": True})
        elif u.path == "/rec":
            self._json(rec_ctl(q))
        elif u.path == "/pose":
            state["pose"] = q.get("p", [""])[0]
            self._json({"ok": True})
        elif u.path == "/btn":
            state["btn"] = q.get("b", [""])[0]
            self._json({"ok": True})
        elif u.path == "/btn_poll":
            v, state["btn"] = state["btn"], ""
            self._json({"b": v})
        elif u.path == "/snap":
            self._json(snap(q))
        elif u.path == "/drop":
            st = q.get("set", ["white"])[0]
            meta = os.path.join(ROOT, st, "meta.jsonl")
            with open(meta, "a") as fo:
                fo.write(json.dumps({"drop": int(q["idx"][0]), "time": time.strftime("%H:%M:%S")}) + "\n")
            self._json({"ok": True})
        elif u.path == "/stream":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            try:
                while True:
                    with state["lock"]:
                        f = None if state["frame"] is None else state["frame"]
                    if f is not None:
                        ok, buf = cv2.imencode(".jpg", overlay(f), [cv2.IMWRITE_JPEG_QUALITY, 75])
                        if ok:
                            self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n")
                    time.sleep(0.08)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
        else:
            self.send_response(404)
            self.end_headers()


class TS(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    t = threading.Thread(target=cam_loop)
    t.daemon = True
    t.start()
    print("http://0.0.0.0:%d/" % PORT)
    TS(("0.0.0.0", PORT), H).serve_forever()
