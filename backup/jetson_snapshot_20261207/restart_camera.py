#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Jetson USB 카메라 + YOLO11 TensorRT 스트리밍 서버(:5000) 안전 재시작 유틸리티 (Python 3.6 호환)."""
import glob
import json
import os
import subprocess
import sys
import time
import urllib.request

ENGINE = "/home/nano/work/vla/v3/v3.engine"
FALLBACK_ENGINE = "/home/nano/best.engine"
SERVER_SCRIPT = "/home/nano/yolo_cam_web.py"
LOG_PATH = "/tmp/yolo_cam_web.log"
PORT = 5000


def main():
    for pat in ("yolo_cam_web.py", "cam_web2.py", "cam_web.py"):
        subprocess.call(["pkill", "-f", pat])
    time.sleep(1.2)

    videos = sorted(glob.glob("/dev/video*"))
    if not videos:
        print("[오류] 연결된 USB 카메라(/dev/video*)가 감지되지 않습니다! USB 케이블 연결을 확인하세요.")
        sys.exit(1)
    dev_idx = 0
    for v in videos:
        tail = v.replace("/dev/video", "")
        if tail.isdigit():
            dev_idx = int(tail)
            break

    engine = ENGINE if os.path.exists(ENGINE) else FALLBACK_ENGINE
    if not os.path.exists(engine):
        print("[오류] TensorRT 엔진 파일을 찾을 수 없습니다:", engine)
        sys.exit(1)

    log_f = open(LOG_PATH, "wb")
    proc = subprocess.Popen(
        [
            "python3", "-u", SERVER_SCRIPT,
            "--engine", engine,
            "--device", str(dev_idx),
            "--port", str(PORT),
        ],
        cwd="/home/nano",
        stdin=subprocess.DEVNULL,
        stdout=log_f,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    print("[1/2] yolo_cam_web.py 시작됨 (PID=%d, device=/dev/video%d, engine=%s)" % (proc.pid, dev_idx, engine))

    t0 = time.time()
    while time.time() - t0 < 25.0:
        if proc.poll() is not None:
            print("[오류] 카메라 서버가 비정상 종료되었습니다. 로그:")
            try:
                with open(LOG_PATH, "r") as rf:
                    print(rf.read()[-1000:])
            except Exception:
                pass
            sys.exit(1)
        try:
            if os.path.exists("/dev/shm/yolo_dets.json"):
                with open("/dev/shm/yolo_dets.json", "r") as df:
                    d = json.load(df)
                if time.time() - d.get("t", 0) < 2.0:
                    resp = urllib.request.urlopen("http://127.0.0.1:%d/" % PORT, timeout=2)
                    if resp.getcode() == 200:
                        print("[2/2] 카메라 재시작 완료! HTTP 200 OK | 현재 프레임 검출 물체: %d개"
                              % len(d.get("dets", [])))
                        return
        except Exception:
            pass
        time.sleep(0.5)

    print("[안내] 엔진 로드가 진행 중입니다. 몇 초 뒤 브라우저에서 :5000 포트를 새로고침하세요.")


if __name__ == "__main__":
    main()
