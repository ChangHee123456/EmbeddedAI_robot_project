# -*- coding: utf-8 -*-
"""[제어 v3] 스트리밍 서버의 v3 검출 결과 -> 로봇 기준 mm (2026-12-01 보정 반영)

- 비타500(정상/불량 모두) 및 상단 잘린 물체는 바닥 접점 (u, y2) + 반지름 21mm 단일 공식으로 통일
- defective 클래스 내부 4종(불량 비타500 / 찌그러진 컵 / 찌그러진 탁구공 / 빨강 큐브) 형상 자동 추정
"""
import json
import os
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DETS = "/dev/shm/yolo_dets.json"

# 2026-11-28 실측: bita500 높이 138mm, 지름 42mm(반지름 21mm)
HEIGHT = {"AA": 14, "ball": 40, "bita500": 138, "cup": 75, "defective": 40, "eraser": 20, "square": 30}


def _cam_from_look():
    """calib.json 의 관측 자세로 카메라 위치 (mm) 추정: 손목(4번 축) + 그리퍼 방향 50 mm."""
    import math
    import dofbot_kin as K
    try:
        with open(os.path.join(HERE, "calib", "calib.json")) as f:
            s = json.load(f)["look_pose"][:5]
    except Exception:
        s = [86, 126, 0, 1, 90]
    q = K.servo_to_q(s)
    a2, a3, a4 = [math.radians(v) for v in (q[1], q[1] + q[2], q[1] + q[2] + q[3])]
    r = K.L2 * math.sin(a2) + K.L3 * math.sin(a3) + 50 * math.sin(a4)
    z = K.H + K.L2 * math.cos(a2) + K.L3 * math.cos(a3) + 50 * math.cos(a4)
    yaw = math.radians(q[0])
    return (r * math.cos(yaw), r * math.sin(yaw), z)


CAM = _cam_from_look()

# 2026-12-04: 세운 병 위치를 원기둥 모양 투영으로 맞춘다 (기본 꺼짐 — 실물 정답 위치로 확인한 뒤 켤 것).
# 키 큰 병은 원근으로 위쪽이 바깥으로 기울어 보여 상자 좌우 가운데 != 바닥 가운데 (sim: y=±30 에서 13~23 mm 차이).
BOTTLE_FIT = os.environ.get("BOTTLE_FIT", "0") == "1"
BOTTLE_R, BOTTLE_H = 21.0, 140.0
BOTTLE_FIT_MAX_MM = 40.0     # 처음 추정에서 이보다 멀리 가면 맞춤 실패로 보고 버림


def _bottle_box(Hi, X, Y, img_w=640, img_h=480):
    """바닥 가운데 (X, Y) 의 세운 병이 사진에 보이는 상자 (화면 밖 부분은 잘림, YOLO 처럼). 없으면 None"""
    Zc = CAM[2]
    hs = np.linspace(0.0, BOTTLE_H, 15)
    th = np.linspace(0.0, 2 * np.pi, 24, endpoint=False)
    px = X + BOTTLE_R * np.cos(th)[None, :] + 0 * hs[:, None]
    py = Y + BOTTLE_R * np.sin(th)[None, :] + 0 * hs[:, None]
    k = Zc / (Zc - np.minimum(hs, Zc - 5.0))[:, None]
    fx = CAM[0] + (px - CAM[0]) * k
    fy = CAM[1] + (py - CAM[1]) * k
    q = np.tensordot(Hi, np.stack([fx, fy, np.ones_like(fx)]), axes=1)
    u, v = (q[0] / q[2]).ravel(), (q[1] / q[2]).ravel()
    m = (u >= 0) & (u <= img_w - 1) & (v >= 0) & (v <= img_h - 1) & (q[2].ravel() > 0)
    if m.sum() < 4:
        return None
    return u[m].min(), v[m].min(), u[m].max(), v[m].max()


def bottle_fit(H, box, x0, y0, img_w=640, img_h=480):
    """상자 (x1, y1, x2, y2) 에 맞는 병 바닥 가운데를 (x0, y0) 에서 시작해 찾는다. 실패하면 None.
    위가 잘린 상자(y1 <= 8)는 y1 을 쓰지 않는다."""
    Hi = np.linalg.inv(H)
    x1, y1, x2, y2 = [float(v) for v in box]
    use_top = y1 > 8

    def res(p):
        b = _bottle_box(Hi, p[0], p[1], img_w, img_h)
        if b is None:
            return None
        r = [b[0] - x1, b[2] - x2, b[3] - y2]
        if use_top:
            r.append(b[1] - y1)
        return np.array(r)
    p = np.array([x0, y0], float)
    for _ in range(12):
        f = res(p)
        if f is None:
            return None
        J = np.zeros((len(f), 2))
        for j in range(2):
            d = np.zeros(2)
            d[j] = 0.5
            fj = res(p + d)
            if fj is None:
                return None
            J[:, j] = (fj - f) / 0.5
        step = np.linalg.lstsq(J, -f, rcond=None)[0]
        step = np.clip(step, -15, 15)
        p = p + step
        if np.abs(step).max() < 0.1:
            break
    if np.hypot(p[0] - x0, p[1] - y0) > BOTTLE_FIT_MAX_MM:
        return None
    f = res(p)
    if f is None or np.abs(f).max() > 25.0:     # 상자와 25px 넘게 안 맞으면 버림
        return None
    return float(p[0]), float(p[1])


RADIUS = {"AA": 7, "ball": 20, "bita500": 21, "cup": 25, "defective": 20, "eraser": 10, "square": 15}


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
    raise RuntimeError("검출 결과가 갱신되지 않음: 스트리밍 서버(v3, 검출 내보내기 버전)가 켜져 있는지 확인")


def detect(H=None, settle=0.5, frames=3):
    """[{cls, score, box, x, y}] 를 신뢰도 순으로. 최근 몇 프레임 중 물체가 가장 많이 잡힌 프레임을 쓴다."""
    H = load_H() if H is None else H
    t = time.time() + settle
    time.sleep(settle)
    best = None
    for _ in range(frames):
        d = read_dets(after=t)
        t = d["t"]
        if best is None or len(d["dets"]) > len(best["dets"]):
            best = d
    return _to_floor(H, best)


def detect_frames(H=None, settle=0.5, frames=3):
    """(2026-12-05, 비전 ID) detect() 와 같이 프레임을 읽되, 프레임별 결과도 돌려준다.
    반환: (detect() 와 같은 결과, [프레임별 _to_floor 결과, ...]). 물체 번호 출석부(object_registry)의
    '2프레임 이상 보여야 새 번호' 거르기에 쓴다. 기존 detect() 동작은 바꾸지 않는다."""
    H = load_H() if H is None else H
    t = time.time() + settle
    time.sleep(settle)
    best, got = None, []
    for _ in range(frames):
        d = read_dets(after=t)
        t = d["t"]
        got.append(d)
        if best is None or len(d["dets"]) > len(best["dets"]):
            best = d
    return _to_floor(H, best), [_to_floor(H, d) for d in got]


def _to_floor(H, best):
    """검출 결과 1프레임({t, h, dets}) -> [{cls, score, box, x, y, ...}] (신뢰도 순). detect() 에서 떼어 냄 (12/5, 내용 그대로)."""
    out = []
    h = best.get("h", 480)
    for x1, y1, x2, y2, score, name in best["dets"]:
        u = (x1 + x2) / 2.0
        if y2 >= h - 1:
            if y1 <= 2:
                out.append(dict(cls=name, score=score, box=[x1, y1, x2, y2], x=None, y=None, skip="위아래 모두 잘림"))
                continue
            px, py = pix2floor(H, u, float(y1))
            hh = HEIGHT.get(name, 40)
            if name == "defective" and (y2 - y1) > 250:
                hh = 75
            k = (CAM[2] - hh) / CAM[2]
            tx, ty = CAM[0] + (px - CAM[0]) * k, CAM[1] + (py - CAM[1]) * k
            dx, dy = tx - CAM[0], ty - CAM[1]
            dlen = np.hypot(dx, dy) or 1.0
            r = RADIUS.get(name, 15)
            cx, cy = tx - dx / dlen * r, ty - dy / dlen * r
            out.append(dict(cls=name, score=score, box=[x1, y1, x2, y2], x=round(float(cx), 1),
                            y=round(float(cy), 1), note="윗면으로 추정"))
            continue
        bw_px, bh_px = float(x2 - x1), float(y2 - y1)
        is_bottle_like = (name == "bita500" or (name == "defective" and bh_px >= 180.0 and bh_px >= bw_px * 1.15))
        if y1 <= 8 or is_bottle_like:
            # 세운 비타500(정상·불량 모두) 및 상단 잘린 물체는 y1/클래스에 따른 높이 보정 점프를 막기 위해
            # 항상 바닥 접점 (u, y2) + 반지름 단일 공식을 사용한다
            fx, fy = pix2floor(H, u, float(y2))
            dx, dy = fx - CAM[0], fy - CAM[1]
            dlen = np.hypot(dx, dy) or 1.0
            r = 21.0 if is_bottle_like else RADIUS.get(name, 15)
            cx, cy = fx + dx / dlen * r, fy + dy / dlen * r
            note = "바닥접점 추정"
            if BOTTLE_FIT and is_bottle_like:
                fit = bottle_fit(H, [x1, y1, x2, y2], cx, cy, img_h=h)
                if fit is not None:
                    cx, cy = fit
                    note = "병 모양 맞춤"
            lx, ly = pix2floor(H, float(x1), float(y2))
            rx, ry = pix2floor(H, float(x2), float(y2))
            width_mm = float(np.hypot(rx - lx, ry - ly))
            out.append(dict(cls=name, score=score, box=[x1, y1, x2, y2], x=round(float(cx), 1),
                            y=round(float(cy), 1), width_mm=round(width_mm, 1), depth_mm=None,
                            foot_xy=[round(float(cx), 1), round(float(cy), 1)],
                            note=note))
            continue
        hh = HEIGHT.get(name, 40)
        if name == "defective" and (y2 - y1) > 250:
            hh = 75
        px, py = pix2floor(H, u, (y1 + y2) / 2.0)
        k = (CAM[2] - hh / 2.0) / CAM[2]
        cx, cy = CAM[0] + (px - CAM[0]) * k, CAM[1] + (py - CAM[1]) * k
        fx, fy = pix2floor(H, u, float(y2))
        gx, gy = pix2floor(H, u, float(y2) - 10.0)
        dlen = np.hypot(gx - fx, gy - fy) or 1.0
        r = RADIUS.get(name, 15)
        lx, ly = pix2floor(H, float(x1), (y1 + y2) / 2.0)
        rx, ry = pix2floor(H, float(x2), (y1 + y2) / 2.0)
        width_mm = float(np.hypot(rx - lx, ry - ly) * k)
        tx_, ty_ = pix2floor(H, u, float(y1))
        bx_, by_ = pix2floor(H, u, float(y2))
        depth_mm = float(np.hypot(tx_ - bx_, ty_ - by_) * k)
        out.append(dict(cls=name, score=score, box=[x1, y1, x2, y2], x=round(float(cx), 1), y=round(float(cy), 1),
                        width_mm=round(width_mm, 1), depth_mm=round(depth_mm, 1),
                        foot_xy=[round(float(fx + (gx - fx) / dlen * r), 1), round(float(fy + (gy - fy) / dlen * r), 1)]))
    out.sort(key=lambda o: -o["score"])
    return out


# ------------------------------------------------------------------ 원본 사진 기반 (방향, 컵, 불량 형상)
FRAME = "/dev/shm/yolo_frame.jpg"
FRAME_DETS = "/dev/shm/yolo_frame_dets.json"
WANT = "/dev/shm/yolo_want_frame"


def request_frame(timeout=3.0):
    """스트리밍 서버에 원본 한 장을 요청해 (BGR 사진, 그 프레임의 검출 결과) 를 받는다."""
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
    """원본 사진에서 물체 모양을 잘라 긴 방향을 구한다."""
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
    mask = (d8 > max(thr, 60)).astype(np.uint8) * 255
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
    phi = math.degrees(math.atan2(p1[1] - p2[1], p1[0] - p2[0]))
    psi = math.degrees(math.atan2(obj_xy[1], obj_xy[0]))
    th = (phi - psi) % 180.0
    if th > 90.0:
        th -= 180.0
    elong = float(long_px / max(short_px, 1.0))
    return round(float(th), 1), round(elong, 2)


def cup_geometry(H, box, h0=75.0):
    """컵(위가 넓고 열린 원통) 높이와 테두리 위치를 사진의 상자에서 추정한다."""
    x1, y1, x2, y2 = [float(v) for v in box]
    u = (x1 + x2) / 2.0
    C = np.array(CAM[:2])
    F = np.array(pix2floor(H, u, y2))
    P = np.array(pix2floor(H, u, y1))
    dF, dP = np.linalg.norm(F - C), np.linalg.norm(P - C)
    if dP <= dF:
        return None
    h = h0
    vrim = y1 + 0.08 * (y2 - y1)
    for _ in range(6):
        k = (CAM[2] - h) / CAM[2]
        L, R = np.array(pix2floor(H, x1, vrim)), np.array(pix2floor(H, x2, vrim))
        top_w = np.linalg.norm(R - L) * k
        kk = (dF + 0.85 * top_w) / dP
        h = float(np.clip(CAM[2] * (1.0 - kk), 30.0, 140.0))
    k = (CAM[2] - h) / CAM[2]
    T = C + (P - C) * k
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


def infer_defective_shape(img, box, o):
    """defective 클래스 내부 4종(불량 비타500 / 찌그러진 컵 / 찌그러진 탁구공 / 빨강 큐브)의 실제 형상을 추정한다.
    파지법(높이·그리퍼·접근방식)만 형상에 맞게 바꾸기 위한 용도이며, 불량 판정(cls='defective')은 바꾸지 않는다."""
    import cv2
    x1, y1, x2, y2 = [int(v) for v in box]
    bw, bh = max(1, x2 - x1), max(1, y2 - y1)
    wmm = float(o.get("width_mm") or 0.0)
    red_r, orange_r, white_r = 0.0, 0.0, 0.0
    if img is not None:
        h_img, w_img = img.shape[:2]
        mx, my = int(bw * 0.2), int(bh * 0.2)
        rx1, ry1 = max(0, x1 + mx), max(0, y1 + my)
        rx2, ry2 = min(w_img, x2 - mx), min(h_img, y2 - my)
        roi = img[ry1:ry2, rx1:rx2]
        if roi.size > 0:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            H_ch, S_ch, V_ch = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
            n = float(H_ch.size)
            red_r = float(np.sum(((H_ch <= 10) | (H_ch >= 170)) & (S_ch >= 80) & (V_ch >= 50))) / n
            orange_r = float(np.sum((H_ch > 10) & (H_ch <= 28) & (S_ch >= 90) & (V_ch >= 70))) / n
            white_r = float(np.sum((S_ch <= 55) & (V_ch >= 150))) / n
    # 1) 빨강 큐브 (비타500보다 먼저 검사: 앞줄 x~165mm에서 bh가 180~230px로 커져도 병으로 오분류 방지)
    if red_r >= 0.20 and y1 > 15 and bh <= 250 and bh < bw * 1.45 and (wmm == 0.0 or 15.0 <= wmm <= 55.0):
        return "square"
    # 2) 키 큰 세로형 -> 불량 비타500 (갈색 병이므로 흰색 비율 낮음: white_r < 0.25 필수!)
    if white_r < 0.25 and red_r < 0.20 and (bh > 250 or (y1 <= 15 and bh > 180) or (bh >= 180 and bh >= bw * 1.25)):
        return "bita500"
    # 3) 찌그러진 탁구공 (흰색 공: 정사각형 비율 + 공 크기 wmm <= 50mm)
    if bh <= 220 and 0.72 <= float(bw) / bh <= 1.38 and 20.0 <= wmm <= 50.0 and red_r < 0.15:
        return "ball"
    # 4) 찌그러진 종이컵 (흰색 비율 높음 또는 폭이 넓음 — 앞줄 컵 bh > 260도 허용)
    if (150 <= bh <= 340 and white_r >= 0.25) or (wmm >= 50.0 and bh <= 340):
        return "cup"
    return None


def enrich(objs, H=None):
    """detect() 결과에 원본 사진으로 구한 방향(axis_deg, elong), 컵 정보(cup), defective 형상(shape)을 붙인다."""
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
        if o["cls"] == "defective":
            sh = infer_defective_shape(img, box, o)
            if sh:
                o["shape"] = sh
        if o["cls"] == "cup" or (o["cls"] == "defective" and (o.get("shape") == "cup" or o.get("real_cls") == "cup")):
            g = cup_geometry(H, box, HEIGHT["cup"])
            if g:
                o["cup"] = g
        else:
            eff_cls = o.get("shape") or o["cls"]
            th, el = object_axis(img, box, H, HEIGHT.get(eff_cls, 40), (o["x"], o["y"]))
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
            sh = (" 형상=%s" % o["shape"]) if o.get("shape") else ""
            print("  %-9s %.2f  box %s  -> 로봇 기준 (%.0f, %.0f) mm%s  방향 %s 길쭉함 %s  컵 %s"
                  % (o["cls"], o["score"], o["box"], o["x"], o["y"], sh, o.get("axis_deg"), o.get("elong"), o.get("cup")))


if __name__ == "__main__":
    main()
