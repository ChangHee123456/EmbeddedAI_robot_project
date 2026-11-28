# -*- coding: utf-8 -*-
"""Python 3.6 compatible camera page and raw-image collection."""
import json
import math
import os
import shutil
import threading
import time
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

import cv2

PAGE = r"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>카메라 사진 수집</title>
<style>body{font:17px sans-serif;max-width:900px;margin:24px auto;padding:0 16px;background:#14202c;color:#eef5ff}img{width:100%;background:#000}label{display:inline-block;margin:12px}input{width:90px;padding:8px}button{padding:12px 22px;margin:8px;cursor:pointer}pre{white-space:pre-wrap}small{display:block}</style>
<h1>카메라 사진 수집</h1><img src="/video_feed" alt="실시간 카메라">
<p>검출 박스와 글자가 없는 원본 사진을 Jetson에 저장합니다.</p>
<label>촬영 간격(초) <input id="interval" type="number" min="0.5" max="3600" value="2" step="0.5"></label>
<label>최대 장수 <input id="limit" type="number" min="1" max="10000" value="100"></label>
<div><button id="start" onclick="control('start')">수집 시작</button>
<button id="stop" onclick="control('stop')">수집 중지</button></div>
<pre id="status">상태 확인 중…</pre><p id="error" role="alert"></p>
<small>장수 제한에 도달하면 자동 중지됩니다. 사진에는 별도 물체 라벨이 포함되지 않습니다.</small>
<script>
async function refresh(){
 try{const r=await fetch('/api/collection',{cache:'no-store'});if(!r.ok)throw Error('상태 조회 실패');
 const s=await r.json();document.getElementById('status').textContent=
 '상태: '+(s.active?'수집 중':'중지')+'\n이번 수집: '+s.count+' / '+s.limit+'장\n저장 폴더: '+(s.folder||'시작 전')+
 '\n카메라: '+(s.camera_ready?'프레임 수신 중':'프레임 대기 중')+(s.error?'\n저장 오류: '+s.error:'');
 document.getElementById('start').disabled=s.active;document.getElementById('stop').disabled=!s.active;
 }catch(e){document.getElementById('error').textContent=e.message;}
}
async function control(action){
 document.getElementById('error').textContent='';
 try{const r=await fetch('/api/collection/'+action,{method:'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({interval:Number(document.getElementById('interval').value),limit:Number(document.getElementById('limit').value)})});
 const s=await r.json();if(!r.ok)throw Error(s.error);await refresh();
 }catch(e){document.getElementById('error').textContent=e.message;}
}
refresh();setInterval(refresh,1000);
</script></html>"""


class PhotoCollector(object):
    def __init__(self, root):
        self.root = os.path.abspath(os.path.expanduser(root))
        self.lock = threading.Lock()
        self.active = False
        self.count = 0
        self.limit = 100
        self.interval = 2.0
        self.folder = None
        self.error = None
        self.next_save = 0.0
        self.last_frame = None

    def status(self):
        with self.lock:
            return dict(active=self.active, count=self.count, limit=self.limit,
                        interval=self.interval, folder=self.folder, error=self.error,
                        camera_ready=self.last_frame is not None and
                        time.monotonic() - self.last_frame < 5)

    def start(self, interval, limit):
        if isinstance(interval, bool) or not isinstance(interval, (int, float)):
            raise ValueError("촬영 간격은 숫자로 입력하세요.")
        if not math.isfinite(interval) or not 0.5 <= interval <= 3600:
            raise ValueError("촬영 간격은 0.5~3600초입니다.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10000:
            raise ValueError("최대 장수는 1~10000 사이 정수입니다.")
        with self.lock:
            if self.active:
                raise ValueError("이미 수집 중입니다. 먼저 중지하세요.")
            if self.last_frame is None or time.monotonic() - self.last_frame >= 5:
                raise ValueError("카메라 프레임이 없습니다. 영상을 먼저 확인하세요.")
            os.makedirs(self.root, exist_ok=True)
            if shutil.disk_usage(self.root).free < 200 * 1024 * 1024:
                raise ValueError("저장 공간이 부족합니다. 200MB 이상 필요합니다.")
            name = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
            folder = os.path.join(self.root, name)
            os.makedirs(folder)
            self.folder = folder
            self.interval, self.limit = float(interval), limit
            self.count, self.error, self.next_save = 0, None, 0.0
            self.active = True

    def stop(self):
        # Wait for an in-flight write before acknowledging stop.
        with self.lock:
            self.active = False

    def update(self, frame):
        with self.lock:
            now = time.monotonic()
            self.last_frame = now
            if not self.active or now < self.next_save:
                return
            path = os.path.join(self.folder, "%06d.jpg" % (self.count + 1))
            try:
                if shutil.disk_usage(self.root).free < 200 * 1024 * 1024:
                    raise OSError("저장 공간이 부족합니다.")
                ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
                if not ok:
                    raise OSError("JPEG 인코딩 실패")
                # Exclusive creation prevents overwriting an existing photograph.
                with open(path, "xb") as f:
                    f.write(encoded.tobytes())
                self.count += 1
                self.next_save = time.monotonic() + self.interval
                if self.count >= self.limit:
                    self.active = False
            except Exception as exc:
                self.error = str(exc)
                self.active = False


class _HTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class CollectionServer(object):
    def __init__(self, port=5000, collector=None):
        self.collector = collector
        self.jpg = None
        self.condition = threading.Condition()
        self.sequence = 0
        self.closed = False
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, code, content, content_type):
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(content)

            def json_reply(self, code, value):
                self.reply(code, json.dumps(value, ensure_ascii=False).encode("utf-8"),
                           "application/json; charset=utf-8")

            def do_GET(self):
                if self.path == "/":
                    return self.reply(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
                if self.path == "/api/collection":
                    return self.json_reply(200, owner.collector.status())
                if self.path == "/snap.jpg":
                    with owner.condition:
                        jpg = owner.jpg
                    if jpg is None:
                        return self.json_reply(503, {"error": "프레임 대기 중"})
                    return self.reply(200, jpg, "image/jpeg")
                if self.path != "/video_feed":
                    return self.json_reply(404, {"error": "Not found"})
                self.connection.settimeout(10)
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                sequence = -1
                try:
                    while not owner.closed:
                        with owner.condition:
                            owner.condition.wait_for(
                                lambda: owner.closed or owner.sequence != sequence, timeout=2)
                            if owner.closed:
                                break
                            if owner.jpg is None or owner.sequence == sequence:
                                continue
                            jpg, sequence = owner.jpg, owner.sequence
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " +
                                         str(len(jpg)).encode("ascii") + b"\r\n\r\n" + jpg + b"\r\n")
                        self.wfile.flush()
                except (OSError, ConnectionError):
                    pass

            def do_POST(self):
                # Prevent another website from starting a collection via a browser.
                origin = self.headers.get("Origin")
                if origin and origin != "http://" + self.headers.get("Host", ""):
                    return self.json_reply(403, {"error": "Origin rejected"})
                if self.path not in ("/api/collection/start", "/api/collection/stop"):
                    return self.json_reply(404, {"error": "Not found"})
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 <= length <= 1024:
                        raise ValueError("요청 크기 오류")
                    if self.path.endswith("/stop"):
                        owner.collector.stop()
                    else:
                        data = json.loads(self.rfile.read(length).decode("utf-8"))
                        if not isinstance(data, dict):
                            raise ValueError("요청 형식 오류")
                        owner.collector.start(data.get("interval", 2), data.get("limit", 100))
                    self.json_reply(200, owner.collector.status())
                except (ValueError, TypeError) as exc:
                    self.json_reply(400, {"error": str(exc)})
                except OSError as exc:
                    self.json_reply(500, {"error": str(exc)})

        self.http = _HTTPServer(("0.0.0.0", port), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever)
        self.thread.daemon = True
        self.thread.start()

    def update(self, frame):
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            with self.condition:
                self.jpg = buf.tobytes()
                self.sequence += 1
                self.condition.notify_all()

    def close(self):
        self.collector.stop()
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        self.http.shutdown()
        self.http.server_close()
