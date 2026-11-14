#!/usr/bin/env python3
"""DOFBOT 카메라 데이터셋 촬영 스크립트 (Jetson Nano, Python 3.6).

일정 간격으로 프레임을 저장한다. 흐린 프레임과 직전 저장 프레임과 거의 같은 프레임은 건너뛴다.
모터는 움직이지 않는다. 작업 자세는 미리 잡아 두고 실행할 것.

예)
  python3 capture.py --session s01_desk_bright --interval 1.5
  python3 capture.py --session s02_cloth_dim --count 80 --preview      # http://<nano>:5001 미리보기
  python3 capture.py --session s03_desk_side --log-pose                 # 관절 각도 읽기만 해서 기록

주의: ~/cam_web.py 가 실행 중이면 카메라를 점유하므로 먼저 종료할 것.
"""
import argparse
import json
import os
import signal
import socket
import sys
import threading
import time

import cv2
import numpy as np


def parse_args():
    p = argparse.ArgumentParser(description="DOFBOT camera dataset capture")
    p.add_argument("--session", required=True,
                   help="촬영 회차 ID (예: s01_desk_bright). train/val/test 분할 단위가 됨")
    p.add_argument("--out", default=os.path.expanduser("~/dataset/raw"))
    p.add_argument("--device", type=int, default=0)
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=480)
    p.add_argument("--interval", type=float, default=1.0, help="저장 간격(초)")
    p.add_argument("--count", type=int, default=0, help="저장할 장수 (0=Ctrl+C까지)")
    p.add_argument("--blur-thresh", type=float, default=60.0,
                   help="Laplacian 분산이 이 값보다 작으면 흐린 프레임으로 보고 건너뜀 (0=끔)")
    p.add_argument("--diff-thresh", type=float, default=4.0,
                   help="직전 저장 프레임과의 평균 픽셀 차이가 이보다 작으면 건너뜀 (0=끔)")
    p.add_argument("--note", default="", help="배경/조명/배치 메모")
    p.add_argument("--preview", action="store_true", help="MJPEG 미리보기 서버 실행")
    p.add_argument("--port", type=int, default=5001)
    p.add_argument("--log-pose", action="store_true",
                   help="Arm_Lib로 관절 각도를 읽어 기록 (읽기 전용, 모터 구동 없음)")
    return p.parse_args()


def read_pose():
    """관절 각도 읽기 전용. 4번 서보는 가끔 None이 나오므로 재시도."""
    try:
        from Arm_Lib import Arm_Device
    except ImportError:
        print("[warn] Arm_Lib 없음, 자세 기록 생략")
        return None
    arm = Arm_Device()
    pose = []
    for sid in range(1, 7):
        val = None
        for _ in range(3):
            val = arm.Arm_serial_servo_read(sid)
            if val is not None:
                break
            time.sleep(0.05)
        pose.append(val)
    return pose


class Preview(object):
    """마지막 프레임을 MJPEG로 내보내는 최소 HTTP 서버 (Flask 의존성 없음)."""

    def __init__(self, port):
        self.jpg = None
        self.lock = threading.Lock()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", port))
        self.sock.listen(2)
        t = threading.Thread(target=self._accept)
        t.daemon = True
        t.start()

    def update(self, frame):
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            with self.lock:
                self.jpg = buf.tobytes()

    def _accept(self):
        while True:
            conn, _ = self.sock.accept()
            t = threading.Thread(target=self._serve, args=(conn,))
            t.daemon = True
            t.start()

    def _serve(self, conn):
        try:
            conn.recv(1024)
            conn.sendall(b"HTTP/1.0 200 OK\r\n"
                         b"Content-Type: multipart/x-mixed-replace; boundary=frame\r\n\r\n")
            while True:
                with self.lock:
                    jpg = self.jpg
                if jpg is not None:
                    conn.sendall(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
                time.sleep(0.1)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            conn.close()


def main():
    args = parse_args()
    sys.stdout = os.fdopen(sys.stdout.fileno(), "w", 1)  # SSH/nohup에서도 줄 단위 출력
    sess_dir = os.path.join(args.out, args.session)
    os.makedirs(sess_dir, exist_ok=True)

    # 같은 세션으로 다시 실행하면 이어서 번호를 매김
    existing = [f for f in os.listdir(sess_dir) if f.endswith(".jpg")]
    idx = len(existing)

    cap = cv2.VideoCapture(args.device)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    if not cap.isOpened():
        print("[error] 카메라를 열 수 없음 (cam_web.py 실행 중인지 확인)")
        sys.exit(1)
    for _ in range(10):  # 자동 노출 안정화
        cap.read()

    preview = Preview(args.port) if args.preview else None
    if preview:
        print("[info] 미리보기: http://<nano-ip>:%d" % args.port)

    meta_path = os.path.join(sess_dir, "session.json")
    meta = {}
    if os.path.exists(meta_path):
        with open(meta_path) as f:
            meta = json.load(f)
    meta.setdefault("session", args.session)
    meta.setdefault("runs", []).append({
        "start": time.strftime("%Y-%m-%d %H:%M:%S"),
        "note": args.note,
        "resolution": [args.width, args.height],
        "pose": read_pose() if args.log_pose else None,
    })

    stop = {"flag": False}
    signal.signal(signal.SIGINT, lambda *_: stop.update(flag=True))

    prev_gray = None
    saved = skipped_blur = skipped_dup = 0
    next_t = time.time()
    print("[info] 저장 위치: %s (Ctrl+C로 종료)" % sess_dir)

    fails = 0
    while not stop["flag"]:
        ok, frame = cap.read()
        if not ok:
            fails += 1
            if fails >= 30:
                print("[error] 프레임을 계속 읽지 못함 (cam_web.py 등이 카메라를 점유 중인지 확인)")
                break
            time.sleep(0.1)
            continue
        fails = 0
        if preview:
            preview.update(frame)
        if time.time() < next_t:
            continue

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if args.blur_thresh > 0 and cv2.Laplacian(gray, cv2.CV_64F).var() < args.blur_thresh:
            skipped_blur += 1
            continue
        small = cv2.resize(gray, (160, 120))
        if args.diff_thresh > 0 and prev_gray is not None:
            if np.mean(cv2.absdiff(small, prev_gray)) < args.diff_thresh:
                skipped_dup += 1
                next_t = time.time() + args.interval
                continue

        name = "%s_%05d.jpg" % (args.session, idx)
        cv2.imwrite(os.path.join(sess_dir, name), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        idx += 1
        saved += 1
        prev_gray = small
        next_t = time.time() + args.interval
        print("[save] %s  (저장 %d, 흐림 %d, 중복 %d)" % (name, saved, skipped_blur, skipped_dup))
        if args.count and saved >= args.count:
            break

    cap.release()
    meta["runs"][-1].update(end=time.strftime("%Y-%m-%d %H:%M:%S"), saved=saved,
                            skipped_blur=skipped_blur, skipped_dup=skipped_dup)
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    print("[done] %d장 저장 → %s" % (saved, sess_dir))


if __name__ == "__main__":
    main()
