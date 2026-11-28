#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Jetson Nano (Python 3.6) YOLO11 TensorRT USB 카메라 실시간 객체 검출 & 웹 스트리밍
- 모델 입력: images (1, 3, 640, 640)
- 모델 출력: output0 (1, 11, 8400) -> 4 bbox + 7 classes
- 접속 주소: http://<나노_IP>:5000 (예: http://192.168.0.20:5000)
"""
import argparse
import os
import signal
import socket
import sys
import threading
import time

import cv2
import numpy as np
import tensorrt as trt

try:
    import pycuda.driver as cuda
    import pycuda.autoinit  # 메인 스레드에 CUDA 컨텍스트 바인딩
except ImportError:
    print("[오류] pycuda가 설치되어 있지 않습니다. 아래 명령어로 먼저 설치해 주세요:")
    print("  sudo apt-get update && sudo apt-get install -y python3-dev")
    print("  export PATH=/usr/local/cuda/bin:$PATH")
    print("  pip3 install pycuda")
    sys.exit(1)

# 7개 클래스 목록 (1차·2차·3차(v3) 모델 모두 같은 순서)
CLASSES = [
    "AA",         # 0
    "ball",       # 1
    "bita500",    # 2
    "cup",        # 3
    "defective",  # 4
    "eraser",     # 5
    "square",     # 6
]

# 클래스별 고정 색상 (BGR)
COLORS = [
    (0, 255, 0),    # AA - 초록
    (255, 128, 0),  # ball - 파랑/주황
    (0, 165, 255),  # bita500 - 주황
    (255, 0, 255),  # cup - 보라
    (0, 0, 255),    # defective - 빨강
    (255, 255, 0),  # eraser - 청록
    (0, 255, 255),  # square - 노랑
]


class MJPEGServer(object):
    """Flask 없이 동작하는 가벼운 백그라운드 MJPEG 웹 스트리밍 서버 (CUDA 스레드 충돌 방지)."""

    def __init__(self, port=5000):
        self.jpg = None
        self.lock = threading.Lock()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", port))
        self.sock.listen(5)
        t = threading.Thread(target=self._accept)
        t.daemon = True
        t.start()

    def update(self, frame):
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            with self.lock:
                self.jpg = buf.tobytes()

    def _accept(self):
        while True:
            try:
                conn, _ = self.sock.accept()
                t = threading.Thread(target=self._serve, args=(conn,))
                t.daemon = True
                t.start()
            except Exception:
                break

    def _serve(self, conn):
        try:
            conn.recv(1024)
            conn.sendall(
                b"HTTP/1.0 200 OK\r\n"
                b"Cache-Control: no-cache\r\n"
                b"Content-Type: multipart/x-mixed-replace; boundary=frame\r\n\r\n"
            )
            while True:
                with self.lock:
                    jpg = self.jpg
                if jpg is not None:
                    conn.sendall(
                        b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                    )
                time.sleep(0.04)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            conn.close()


def letterbox(im, new_shape=(640, 640), color=(114, 114, 114)):
    """종횡비를 유지하며 640x640으로 리사이즈 및 패딩."""
    shape = im.shape[:2]  # 현재 [height, width]
    r = min(float(new_shape[0]) / shape[0], float(new_shape[1]) / shape[1])
    new_unpad = (int(round(shape[1] * r)), int(round(shape[0] * r)))
    dw = (new_shape[1] - new_unpad[0]) / 2.0
    dh = (new_shape[0] - new_unpad[1]) / 2.0

    if shape[::-1] != new_unpad:
        im = cv2.resize(im, new_unpad, interpolation=cv2.INTER_LINEAR)
    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    im = cv2.copyMakeBorder(im, top, bottom, left, right, cv2.BORDER_CONSTANT, value=color)
    return im, r, (dw, dh)


def nms_numpy(boxes, scores, iou_threshold=0.45):
    """OpenCV 버전 차이에 영향받지 않는 순수 NumPy NMS."""
    if len(boxes) == 0:
        return []
    x1 = boxes[:, 0]
    y1 = boxes[:, 1]
    x2 = boxes[:, 2]
    y2 = boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    order = scores.argsort()[::-1]

    keep = []
    while order.size > 0:
        i = order[0]
        keep.append(i)
        if order.size == 1:
            break
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])

        w = np.maximum(0.0, xx2 - xx1)
        h = np.maximum(0.0, yy2 - yy1)
        inter = w * h
        ovr = inter / (areas[i] + areas[order[1:]] - inter + 1e-6)
        inds = np.where(ovr <= iou_threshold)[0]
        order = order[inds + 1]
    return keep


class TRTDetector(object):
    """TensorRT 엔진 래퍼 (JetPack 4.6 / TensorRT 7~8 호환)."""

    def __init__(self, engine_path, imgsz=640):
        self.imgsz = imgsz
        self.logger = trt.Logger(trt.Logger.WARNING)
        with open(engine_path, "rb") as f, trt.Runtime(self.logger) as runtime:
            self.engine = runtime.deserialize_cuda_engine(f.read())
        if self.engine is None:
            raise RuntimeError("엔진 로드 실패: %s" % engine_path)
        self.context = self.engine.create_execution_context()

        self.inputs = []
        self.outputs = []
        self.bindings = []
        self.stream = cuda.Stream()

        for binding in self.engine:
            shape = self.engine.get_binding_shape(binding)
            size = trt.volume(shape)
            dtype = trt.nptype(self.engine.get_binding_dtype(binding))
            host_mem = cuda.pagelocked_empty(size, dtype)
            device_mem = cuda.mem_alloc(host_mem.nbytes)
            self.bindings.append(int(device_mem))
            if self.engine.binding_is_input(binding):
                self.inputs.append({"host": host_mem, "device": device_mem, "shape": shape, "dtype": dtype})
            else:
                self.outputs.append({"host": host_mem, "device": device_mem, "shape": shape, "dtype": dtype})

    def infer(self, frame, conf_thres=0.45, iou_thres=0.45):
        orig_h, orig_w = frame.shape[:2]
        img, ratio, (dw, dh) = letterbox(frame, (self.imgsz, self.imgsz))
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        img = img.transpose((2, 0, 1)).astype(np.float32) / 255.0
        img = np.ascontiguousarray(img)

        np.copyto(self.inputs[0]["host"], img.astype(self.inputs[0]["dtype"]).ravel())
        cuda.memcpy_htod_async(self.inputs[0]["device"], self.inputs[0]["host"], self.stream)
        self.context.execute_async_v2(bindings=self.bindings, stream_handle=self.stream.handle)
        for out in self.outputs:
            cuda.memcpy_dtoh_async(out["host"], out["device"], self.stream)
        self.stream.synchronize()

        # output0 shape: (1, 11, 8400) -> (8400, 11)
        pred = self.outputs[0]["host"].reshape(self.outputs[0]["shape"])
        pred = np.squeeze(pred, axis=0).T  # (8400, 11)

        class_scores = pred[:, 4:]
        class_ids = np.argmax(class_scores, axis=1)
        scores = class_scores[np.arange(len(pred)), class_ids]

        mask = scores >= conf_thres
        if not np.any(mask):
            return []

        pred = pred[mask]
        scores = scores[mask]
        class_ids = class_ids[mask]

        # cx, cy, w, h -> x1, y1, x2, y2 (원본 프레임 좌표로 복원)
        cx, cy, w, h = pred[:, 0], pred[:, 1], pred[:, 2], pred[:, 3]
        x1 = (cx - w / 2.0 - dw) / ratio
        y1 = (cy - h / 2.0 - dh) / ratio
        x2 = (cx + w / 2.0 - dw) / ratio
        y2 = (cy + h / 2.0 - dh) / ratio

        x1 = np.clip(x1, 0, orig_w)
        y1 = np.clip(y1, 0, orig_h)
        x2 = np.clip(x2, 0, orig_w)
        y2 = np.clip(y2, 0, orig_h)
        boxes = np.stack([x1, y1, x2, y2], axis=1)

        # 클래스별 오프셋을 더해 클래스 간 NMS 간섭 방지
        offset_boxes = boxes + (class_ids[:, None] * 4096.0)
        keep = nms_numpy(offset_boxes, scores, iou_thres)

        results = []
        for idx in keep:
            results.append((
                boxes[idx].astype(int),
                float(scores[idx]),
                int(class_ids[idx]),
            ))
        return results


def main():
    p = argparse.ArgumentParser(description="YOLO11 TensorRT USB Camera Detection")
    p.add_argument("--engine", default=os.path.expanduser("~/work/vla/v3/v3.engine"), help="TensorRT 엔진 파일 경로")
    p.add_argument("--device", type=int, default=0, help="USB 카메라 번호 (/dev/video0 -> 0)")
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=480)
    p.add_argument("--conf", type=float, default=0.45, help="신뢰도(Confidence) 임계값")
    p.add_argument("--iou", type=float, default=0.45, help="NMS IoU 임계값")
    p.add_argument("--port", type=int, default=5000, help="웹 스트리밍 포트")
    p.add_argument("--show", action="store_true", help="모니터 연결 시 OpenCV 창(imshow)도 함께 표시")
    args = p.parse_args()

    if not os.path.exists(args.engine):
        print("[오류] 엔진 파일을 찾을 수 없습니다: %s" % args.engine)
        print("먼저 저장소의 models/vision_v3.onnx를 Jetson으로 복사한 뒤 엔진으로 변환해 주세요 (docs/vision_3rd_model.md):")
        print("  /usr/src/tensorrt/bin/trtexec --onnx=vision_v3.onnx --saveEngine=$HOME/work/vla/v3/v3.engine --fp16")
        sys.exit(1)

    print("[1/3] TensorRT 엔진 로드 중: %s ..." % args.engine)
    detector = TRTDetector(args.engine, imgsz=640)
    print("[2/3] USB 카메라(/dev/video%d) 여는 중..." % args.device)

    cap = cv2.VideoCapture(args.device)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not cap.isOpened():
        print("[오류] 카메라를 열 수 없습니다. cam_web.py나 cam_web2.py가 실행 중이라면 종료해 주세요:")
        print("  sudo fuser -k /dev/video0")
        sys.exit(1)

    server = MJPEGServer(port=args.port)
    print("[3/3] 준비 완료! 웹 브라우저에서 접속하세요: http://192.168.0.20:%d" % args.port)
    print("      종료하려면 Ctrl+C를 누르세요.")

    stop = {"flag": False}
    signal.signal(signal.SIGINT, lambda *_: stop.update(flag=True))

    prev_t = time.time()
    fps = 0.0
    while not stop["flag"]:
        ok, frame = cap.read()
        if not ok:
            time.sleep(0.02)
            continue

        t0 = time.time()
        detections = detector.infer(frame, conf_thres=args.conf, iou_thres=args.iou)
        infer_ms = (time.time() - t0) * 1000.0

        now = time.time()
        fps = 0.9 * fps + 0.1 * (1.0 / max(now - prev_t, 1e-4))
        prev_t = now

        # 검출 박스, 중심 좌표(cx, cy) 및 라벨 그리기
        for (x1, y1, x2, y2), score, cid in detections:
            cx = int((x1 + x2) / 2)
            cy = int((y1 + y2) / 2)
            color = COLORS[cid % len(COLORS)]
            name = CLASSES[cid] if cid < len(CLASSES) else str(cid)
            label = "%s %.2f [%d,%d]" % (name, score, cx, cy)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.circle(frame, (cx, cy), 4, (255, 0, 0), -1)
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
            cv2.rectangle(frame, (x1, max(0, y1 - th - 8)), (x1 + tw + 4, y1), color, -1)
            cv2.putText(frame, label, (x1 + 2, max(th + 2, y1 - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 2)

        status = "FPS: %.1f | TRT: %.1fms | Det: %d" % (fps, infer_ms, len(detections))
        cv2.putText(frame, status, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

        server.update(frame)
        if args.show:
            cv2.imshow("YOLO11 TensorRT", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    cap.release()
    if args.show:
        cv2.destroyAllWindows()
    print("\n[종료] 카메라를 해제했습니다.")


if __name__ == "__main__":
    main()
