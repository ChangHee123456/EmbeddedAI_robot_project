# -*- coding: utf-8 -*-
"""[제어 쪽] 스트리밍 서버의 v2c 검출 결과 -> 로봇 기준 mm (비전 모델 파일 아님, 모델은 서버가 돌림).

스트리밍 서버(~/yolo_cam_web.py, v2c)가 매 프레임 검출 결과를 /dev/shm/yolo_dets.json 에 쓴다.
(같은 엔진을 이 프로세스에서 한 번 더 올리면 GPU/메모리 부족으로 추론이 멈춤 -> 이 방식으로 바꿈)

물체 위치: 카메라가 비스듬히 앞을 보기 때문에 상자 '아래쪽 가운데' (물체가 바닥에 닿는 앞쪽 끝)를
H 로 바닥 좌표로 바꾸고, 물체 반지름만큼 카메라 반대쪽(앞)으로 밀어 중심을 추정한다.
키 큰 물체도 바닥 접점을 쓰므로 높이 보정 식(카메라 위치 필요)이 없어도 된다.

    python3 detect_bridge.py       # 검출 결과 출력 (모터 안 움직임)
"""
import json
import os
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DETS = "/dev/shm/yolo_dets.json"

# 물체별 위에서 본 반지름 (mm, 대략). 상자 아래끝(앞쪽 접점) -> 중심까지 거리로 쓴다. 실측으로 고칠 것
# 물체 높이 (mm, 대략. 놓인 그대로). 아래쪽이 잘린 물체는 윗면 끝으로 위치를 구할 때 쓴다
HEIGHT = {"AA": 14, "ball": 40, "bita500": 128, "cup": 75, "defective": 40, "eraser": 20, "square": 30}


def _cam_from_look():
    """calib.json 의 관측 자세로 카메라 위치 (mm) 추정: 손목(4번 축) + 그리퍼 방향 50 mm.
    [86,140,0,1] 에서 (30, -2, 190) 정도."""
    import math
    import dofbot_kin as K
    try:
        with open(os.path.join(HERE, "calib", "calib.json")) as f:
            s = json.load(f)["look_pose"][:5]
    except Exception:
        s = [86, 140, 0, 1, 90]
    q = K.servo_to_q(s)
    a2, a3, a4 = [math.radians(v) for v in (q[1], q[1] + q[2], q[1] + q[2] + q[3])]
    r = K.L2 * math.sin(a2) + K.L3 * math.sin(a3) + 50 * math.sin(a4)
    z = K.H + K.L2 * math.cos(a2) + K.L3 * math.cos(a3) + 50 * math.cos(a4)
    yaw = math.radians(q[0])
    return (r * math.cos(yaw), r * math.sin(yaw), z)


CAM = _cam_from_look()

RADIUS = {"AA": 7, "ball": 20, "bita500": 22, "cup": 25, "defective": 20, "eraser": 10, "square": 15}


def load_H():
    return np.load(os.path.join(HERE, "calib", "H.npy"))


def pix2floor(H, u, v):
    p = H.dot([u, v, 1.0])
    return p[0] / p[2], p[1] / p[2]


def read_dets(after=0.0, timeout=3.0):
    """'after' 시각 이후에 쓰인 검출 결과를 기다려 읽는다 (팔이 멈춘 뒤의 프레임만 쓰기 위해)."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            with open(DETS) as f:
                d = json.load(f)
            if d["t"] > after:
                return d
        except (IOError, OSError, ValueError, KeyError):
            pass
        time.sleep(0.05)
    raise RuntimeError("검출 결과가 갱신되지 않음: 스트리밍 서버(v2c, 검출 내보내기 버전)가 켜져 있는지 확인")


def detect(H=None, settle=0.5, frames=3):
    """[{cls, score, box, x, y}] 를 신뢰도 순으로. 최근 몇 프레임 중 물체가 가장 많이 잡힌 프레임을 쓴다."""
    H = load_H() if H is None else H
    t = time.time() + settle                     # 팔 흔들림이 멎은 뒤의 프레임
    time.sleep(settle)
    best = None
    for _ in range(frames):
        d = read_dets(after=t)
        t = d["t"]
        if best is None or len(d["dets"]) > len(best["dets"]):
            best = d
    out = []
    h = best.get("h", 480)
    for x1, y1, x2, y2, score, name in best["dets"]:
        u = (x1 + x2) / 2.0
        if y2 >= h - 1:
            # 아래쪽이 화면 밖에서 잘림 -> 윗면 먼 끝 (u, y1) 을 H 로 바닥에 내린 뒤, 물체 높이만큼 카메라 쪽으로 당긴다
            if y1 <= 2:
                out.append(dict(cls=name, score=score, box=[x1, y1, x2, y2], x=None, y=None, skip="위아래 모두 잘림"))
                continue
            px, py = pix2floor(H, u, float(y1))
            hh = HEIGHT.get(name, 40)
            if name == "defective" and (y2 - y1) > 250:     # 키 큰 결함품 (찌그러진 컵 등), [86,126] 기준
                hh = 75
            k = (CAM[2] - hh) / CAM[2]
            tx, ty = CAM[0] + (px - CAM[0]) * k, CAM[1] + (py - CAM[1]) * k      # 윗면 먼 끝의 실제 위치
            dx, dy = tx - CAM[0], ty - CAM[1]
            dlen = np.hypot(dx, dy) or 1.0
            r = RADIUS.get(name, 15)
            cx, cy = tx - dx / dlen * r, ty - dy / dlen * r                    # 반지름만큼 카메라 쪽 = 중심
            out.append(dict(cls=name, score=score, box=[x1, y1, x2, y2], x=round(float(cx), 1),
                            y=round(float(cy), 1), note="윗면으로 추정"))
            continue
        # 상자 가운데 = 물체의 대략 절반 높이 지점 -> H 로 바닥에 내린 뒤 높이 절반만큼 카메라 쪽으로 (수업 높이 보정 식)
        # (상자 아래 가운데를 쓰면 비스듬히 누운 건전지처럼 길쭉한 물체에서 빈 바닥을 가리켜 빗나감)
        hh = HEIGHT.get(name, 40)
        if name == "defective" and (y2 - y1) > 250:
            hh = 75
        px, py = pix2floor(H, u, (y1 + y2) / 2.0)
        k = (CAM[2] - hh / 2.0) / CAM[2]
        cx, cy = CAM[0] + (px - CAM[0]) * k, CAM[1] + (py - CAM[1]) * k
        # 예전 방식 (바닥 접점 + 반지름) 도 비교용으로 남김
        fx, fy = pix2floor(H, u, float(y2))
        gx, gy = pix2floor(H, u, float(y2) - 10.0)
        dlen = np.hypot(gx - fx, gy - fy) or 1.0
        r = RADIUS.get(name, 15)
        # 실제 폭 (mm): 상자 가운데 줄의 좌우 끝을 바닥에 내린 거리 x 높이 보정 비율
        lx, ly = pix2floor(H, float(x1), (y1 + y2) / 2.0)
        rx, ry = pix2floor(H, float(x2), (y1 + y2) / 2.0)
        width_mm = float(np.hypot(rx - lx, ry - ly) * k)
        # 앞뒤 길이 (mm, 로봇에서 멀어지는 방향): 상자 위끝-아래끝을 바닥에 내린 거리. 낮은 물체에서만 의미 있음
        tx_, ty_ = pix2floor(H, u, float(y1))
        bx_, by_ = pix2floor(H, u, float(y2))
        depth_mm = float(np.hypot(tx_ - bx_, ty_ - by_) * k)
        out.append(dict(cls=name, score=score, box=[x1, y1, x2, y2], x=round(float(cx), 1), y=round(float(cy), 1),
                        width_mm=round(width_mm, 1), depth_mm=round(depth_mm, 1),
                        foot_xy=[round(float(fx + (gx - fx) / dlen * r), 1), round(float(fy + (gy - fy) / dlen * r), 1)]))
    out.sort(key=lambda o: -o["score"])
    return out


# ------------------------------------------------------------------ 원본 사진 기반 (방향, 컵)
FRAME = "/dev/shm/yolo_frame.jpg"
FRAME_DETS = "/dev/shm/yolo_frame_dets.json"
WANT = "/dev/shm/yolo_want_frame"


def request_frame(timeout=3.0):
    """스트리밍 서버에 원본 한 장을 요청해 (BGR 사진, 그 프레임의 검출 결과) 를 받는다. 실패하면 (None, None).
    서버(yolo_cam_web.py)가 요청 파일을 보면 박스 그리기 전 원본과 검출 결과를 /dev/shm 에 짝으로 쓴다."""
    import cv2
    t0 = time.time()
    open(WANT, "w").close()
    while time.time() - t0 < timeout:
        if not os.path.exists(WANT) and os.path.exists(FRAME) and os.path.getmtime(FRAME) >= t0 - 0.05:
            img = cv2.imread(FRAME)
            try:
                with open(FRAME_DETS) as f:
                    d = json.load(f)
            except (IOError, OSError, ValueError):
                d = None
            return img, d
        time.sleep(0.03)
    try:
        os.remove(WANT)
    except OSError:
        pass
    return None, None


def _floor_k(H, u, v, hh):
    """픽셀 (u,v) 가 높이 hh 의 점일 때 실제 바닥 위치 (높이 보정)."""
    px, py = pix2floor(H, u, v)
    k = (CAM[2] - hh) / CAM[2]
    return CAM[0] + (px - CAM[0]) * k, CAM[1] + (py - CAM[1]) * k


def object_axis(img, box, H, hh, obj_xy):
    """원본 사진에서 물체 모양을 잘라 긴 방향을 구한다.
    돌려주는 값: (theta_deg, elong). theta = 물체 긴 방향과 '로봇 -> 물체' 방향 사이 각 (-90, 90],
    elong = 긴 변 / 짧은 변. 구할 수 없으면 (None, None).
    배경(책상) 색은 상자 테두리 띠의 중앙값으로 잡고, 그와 색이 다른 부분 중 가장 큰 덩어리를 물체로 본다."""
    import math
    import cv2
    h, w = img.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in box]
    pad = 8
    X1, Y1, X2, Y2 = max(0, x1 - pad), max(0, y1 - pad), min(w, x2 + pad), min(h, y2 + pad)
    roi = img[Y1:Y2, X1:X2]
    if roi.size == 0 or min(roi.shape[:2]) < 12:
        return None, None
    lab = cv2.cvtColor(roi, cv2.COLOR_BGR2LAB).astype(np.float32)
    ring = np.concatenate([lab[:4].reshape(-1, 3), lab[-4:].reshape(-1, 3),
                           lab[:, :4].reshape(-1, 3), lab[:, -4:].reshape(-1, 3)])
    dist = np.linalg.norm(lab - np.median(ring, axis=0), axis=2)
    d8 = np.clip(dist * 4, 0, 255).astype(np.uint8)
    thr, _ = cv2.threshold(d8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = (d8 > max(thr, 60)).astype(np.uint8) * 255          # 너무 작은 색 차이는 무시 (그림자, 결)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    cs = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]
    if not cs:
        return None, None
    c = max(cs, key=cv2.contourArea)
    if cv2.contourArea(c) < 0.10 * (x2 - x1) * (y2 - y1):
        return None, None
    pts = cv2.boxPoints(cv2.minAreaRect(c))
    edges = [(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    (a, b) = max(edges, key=lambda e: np.hypot(*(e[1] - e[0])))
    long_px = np.hypot(*(b - a))
    short_px = min(np.hypot(*(e[1] - e[0])) for e in edges)
    cx, cy = pts.mean(axis=0) + (X1, Y1)
    v = (b - a) / 2.0
    p1 = _floor_k(H, cx + v[0], cy + v[1], hh / 2.0)
    p2 = _floor_k(H, cx - v[0], cy - v[1], hh / 2.0)
    phi = math.degrees(math.atan2(p1[1] - p2[1], p1[0] - p2[0]))   # 물체 긴 방향 (로봇 기준)
    psi = math.degrees(math.atan2(obj_xy[1], obj_xy[0]))           # 로봇 -> 물체 방향
    th = (phi - psi) % 180.0
    if th > 90.0:
        th -= 180.0
    elong = float(long_px / max(short_px, 1.0))
    return round(float(th), 1), round(elong, 2)


def cup_geometry(H, box, h0=75.0):
    """컵(위가 넓고 열린 원통) 높이와 테두리 위치를 사진의 상자에서 추정한다.
    상자 아래 끝 = 컵 바닥 앞쪽 (바닥 높이), 상자 위 끝 = 테두리 먼 쪽 (높이 h).
    테두리 먼 쪽은 바닥 앞쪽보다 (테두리 반지름 + 바닥 반지름 ~ 테두리 지름 x 0.85) 만큼 멀다는 조건으로 h 를 푼다.
    돌려주는 값: dict(h, r_top, rim_center=(x,y)) 또는 None"""
    x1, y1, x2, y2 = [float(v) for v in box]
    u = (x1 + x2) / 2.0
    C = np.array(CAM[:2])
    F = np.array(pix2floor(H, u, y2))
    P = np.array(pix2floor(H, u, y1))
    dF, dP = np.linalg.norm(F - C), np.linalg.norm(P - C)
    if dP <= dF:
        return None
    h = h0
    vrim = y1 + 0.08 * (y2 - y1)                                    # 테두리 줄 (상자 위쪽 조금 아래)
    for _ in range(6):
        k = (CAM[2] - h) / CAM[2]
        L, R = np.array(pix2floor(H, x1, vrim)), np.array(pix2floor(H, x2, vrim))
        top_w = np.linalg.norm(R - L) * k
        kk = (dF + 0.85 * top_w) / dP
        h = float(np.clip(CAM[2] * (1.0 - kk), 30.0, 140.0))
    k = (CAM[2] - h) / CAM[2]
    T = C + (P - C) * k                                             # 테두리 먼 쪽 (실제 위치)
    dirv = (P - C) / dP
    rc = T - dirv * (top_w / 2.0)
    return dict(h=round(h, 1), r_top=round(float(top_w / 2.0), 1), rim_center=(round(float(rc[0]), 1),
                                                                                round(float(rc[1]), 1)))


def _iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / float(ua) if ua > 0 else 0.0


def enrich(objs, H=None):
    """detect() 결과에 원본 사진으로 구한 방향(axis_deg, elong)과 컵 정보(cup)를 붙인다. 사진을 못 받으면 그대로."""
    H = load_H() if H is None else H
    img, fd = request_frame()
    if img is None:
        return objs
    fboxes = fd["dets"] if fd else []
    for o in objs:
        if o.get("x") is None:
            continue
        box = o["box"]
        m = [b for b in fboxes if b[5] == o["cls"] and _iou(b[:4], box) > 0.5]
        if m:
            box = max(m, key=lambda b: _iou(b[:4], o["box"]))[:4]
        if o["cls"] == "cup":
            g = cup_geometry(H, box, HEIGHT["cup"])
            if g:
                o["cup"] = g
        else:
            th, el = object_axis(img, box, H, HEIGHT.get(o["cls"], 40), (o["x"], o["y"]))
            if th is not None:
                o["axis_deg"], o["elong"] = th, el
    return objs


def main():
    objs = enrich(detect())
    if not objs:
        print("검출 없음")
    for o in objs:
        if o.get("skip"):
            print("  %-9s %.2f  box %s  -> 제외 (%s)" % (o["cls"], o["score"], o["box"], o["skip"]))
        else:
            print("  %-9s %.2f  box %s  -> 로봇 기준 (%.0f, %.0f) mm  방향 %s 길쭉함 %s  컵 %s"
                  % (o["cls"], o["score"], o["box"], o["x"], o["y"], o.get("axis_deg"), o.get("elong"), o.get("cup")))


if __name__ == "__main__":
    main()
