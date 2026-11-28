#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
전체 파이프라인 FPS 측정 (Jetson Nano, Python 3.6)
- 팀원 코드 ~/yolo_cam_web.py 의 TRTDetector / letterbox / MJPEGServer 를 그대로 사용
- 단계별 시간: 카메라 읽기, 전처리, 추론(H2D+실행+D2H), 후처리, 그리기, JPEG 인코딩
- 사용: python3 fps_bench.py --seconds 60 [--stream] [--port 5001]
  --stream 을 켜면 MJPEG 서버를 띄우고 JPEG 인코딩까지 포함 (노트북에서 접속해 실제 전송도 걸어야 함)
- 모터는 사용하지 않음
"""
import argparse
import json
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.expanduser("~"))
import pycuda.driver as cuda  # noqa: E402
from yolo_cam_web import TRTDetector, MJPEGServer, letterbox, nms_numpy  # noqa: E402


def read_temps():
    out = {}
    base = "/sys/devices/virtual/thermal"
    for z in sorted(os.listdir(base)):
        if not z.startswith("thermal_zone"):
            continue
        try:
            t = open(os.path.join(base, z, "type")).read().strip()
            v = int(open(os.path.join(base, z, "temp")).read().strip()) / 1000.0
            out[t] = v
        except Exception:
            pass
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--engine", default=os.path.expanduser("~/work/vla/v3/v3.engine"))
    p.add_argument("--seconds", type=float, default=60)
    p.add_argument("--warmup", type=float, default=5)
    p.add_argument("--stream", action="store_true")
    p.add_argument("--port", type=int, default=5001)
    p.add_argument("--conf", type=float, default=0.45)
    p.add_argument("--iou", type=float, default=0.45)
    p.add_argument("--out", default=os.path.expanduser("~/work/vla/fps"))
    a = p.parse_args()

    det = TRTDetector(a.engine, imgsz=640)
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not cap.isOpened():
        print("카메라 열기 실패")
        sys.exit(1)
    cam_fps = cap.get(cv2.CAP_PROP_FPS)
    server = MJPEGServer(port=a.port) if a.stream else None

    stages = ["cap", "pre", "infer", "post", "draw", "encode", "total"]
    rec = {s: [] for s in stages}
    ndet = []
    t_start = time.time()
    t_meas = t_start + a.warmup
    t_end = t_meas + a.seconds
    frames = 0
    temp0 = read_temps()

    while True:
        t0 = time.time()
        if t0 >= t_end:
            break
        ok, frame = cap.read()
        t1 = time.time()
        if not ok:
            continue

        # 전처리 (팀원 infer() 와 동일)
        orig_h, orig_w = frame.shape[:2]
        img, ratio, (dw, dh) = letterbox(frame, (640, 640))
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        img = img.transpose((2, 0, 1)).astype(np.float32) / 255.0
        img = np.ascontiguousarray(img)
        np.copyto(det.inputs[0]["host"], img.astype(det.inputs[0]["dtype"]).ravel())
        t2 = time.time()

        # 추론
        cuda.memcpy_htod_async(det.inputs[0]["device"], det.inputs[0]["host"], det.stream)
        det.context.execute_async_v2(bindings=det.bindings, stream_handle=det.stream.handle)
        for o in det.outputs:
            cuda.memcpy_dtoh_async(o["host"], o["device"], det.stream)
        det.stream.synchronize()
        t3 = time.time()

        # 후처리
        pred = det.outputs[0]["host"].reshape(det.outputs[0]["shape"])
        pred = np.squeeze(pred, axis=0).T
        cs = pred[:, 4:]
        cid = np.argmax(cs, axis=1)
        sc = cs[np.arange(len(pred)), cid]
        m = sc >= a.conf
        dets = []
        if np.any(m):
            pr, sc, cid = pred[m], sc[m], cid[m]
            cx, cy, w, h = pr[:, 0], pr[:, 1], pr[:, 2], pr[:, 3]
            x1 = np.clip((cx - w / 2 - dw) / ratio, 0, orig_w)
            y1 = np.clip((cy - h / 2 - dh) / ratio, 0, orig_h)
            x2 = np.clip((cx + w / 2 - dw) / ratio, 0, orig_w)
            y2 = np.clip((cy + h / 2 - dh) / ratio, 0, orig_h)
            boxes = np.stack([x1, y1, x2, y2], axis=1)
            keep = nms_numpy(boxes + cid[:, None] * 4096.0, sc, a.iou)
            dets = [(boxes[i].astype(int), float(sc[i]), int(cid[i])) for i in keep]
        t4 = time.time()

        # 그리기
        for (bx1, by1, bx2, by2), s, c in dets:
            cv2.rectangle(frame, (bx1, by1), (bx2, by2), (0, 255, 0), 2)
            cv2.putText(frame, "%d %.2f" % (c, s), (bx1, max(15, by1 - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 0), 2)
        t5 = time.time()

        # 스트리밍용 JPEG 인코딩
        if server is not None:
            server.update(frame)
        t6 = time.time()

        if t0 >= t_meas:
            frames += 1
            for k, v in zip(stages, [t1 - t0, t2 - t1, t3 - t2, t4 - t3, t5 - t4, t6 - t5, t6 - t0]):
                rec[k].append(v * 1000.0)
            ndet.append(len(dets))

    cap.release()
    elapsed = time.time() - t_meas
    temp1 = read_temps()

    res = {
        "mode": "stream_on" if a.stream else "stream_off",
        "seconds": round(elapsed, 2),
        "frames": frames,
        "fps": round(frames / elapsed, 2),
        "camera_reported_fps": cam_fps,
        "ms_mean": {k: round(float(np.mean(v)), 2) for k, v in rec.items()},
        "ms_p95": {k: round(float(np.percentile(v, 95)), 2) for k, v in rec.items()},
        "detections_mean": round(float(np.mean(ndet)), 2),
        "temp_start": temp0,
        "temp_end": temp1,
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    os.makedirs(a.out, exist_ok=True)
    fn = os.path.join(a.out, "bench_%s_%s.json" % (res["mode"], time.strftime("%m%d_%H%M%S")))
    with open(fn, "w") as f:
        json.dump(res, f, indent=2, ensure_ascii=False)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    print("저장:", fn)


if __name__ == "__main__":
    main()
