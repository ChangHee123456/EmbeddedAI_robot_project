# -*- coding: utf-8 -*-
"""MuJoCo 쪽 부품: 가상 서보 장치(SimArm), 시뮬레이션 시계(SimTime), 가짜 검출(SimVision).

vlm_control_v3 코드는 고치지 않는다. run_sim.py 가 이 부품들을 바깥에서 끼워 넣는다.
  - SimArm  : Arm_Lib.Arm_Device 와 같은 함수 이름 (Arm_serial_servo_write6 / Arm_serial_servo_read)
  - SimTime : time 모듈 대신. sleep(dt) 동안 물리를 dt 만큼 진행한다 (실물에서 서보가 움직이는 시간)
  - SimVision: YOLO 대신. 물체의 실제 3D 모양을 '실물 보정값(H, CAM)'으로 화면 픽셀 상자로 바꿔
               detect_bridge.read_dets 형식으로 내보낸다 -> detect_bridge.detect() 의 위치 계산 코드가 그대로 돈다
"""
import math
import os
import time as _rt

import mujoco
import numpy as np

import scenes

HERE = os.path.dirname(os.path.abspath(__file__))
IMG_W, IMG_H = 640, 480

# 그리퍼 서보값 <-> 손가락 사이 폭 (mm). 실측 2026-12-01 (docs/20261201_todo.md 정지 각도):
#   비타500(42) 114~116, 큐브(30) 137, 건전지(14) 164~165, 빈손 168~169.
#   (이전 11/21 값: 큐브 131, 건전지 164, 허공 178)
# 30(열림) 에서의 폭 63 mm = 실측 2026-12-04 (코드가 여는 30 부근, 읽기 27). 그 전 가정값 55
GRIP_MAP_OLD = [(30, 55.0), (131, 30.0), (164, 14.0), (178, 0.0)]
GRIP_MAP = [(30, 63.0), (115, 42.0), (137, 30.0), (164.5, 14.0), (168.5, 0.0)]
if os.environ.get("SIM_GRIP_OLD"):
    GRIP_MAP = GRIP_MAP_OLD
FINGER_OPEN = 31.5   # mm, 손가락 한쪽 안쪽 면의 최대 위치 (xml 과 같음, 최대 벌림 63/2)


def grip_servo_to_width(s):
    xs, ws = zip(*GRIP_MAP)
    return float(np.interp(s, xs, ws))


def grip_width_to_servo(w):
    xs, ws = zip(*GRIP_MAP)
    return float(np.interp(w, ws[::-1], xs[::-1]))


# 1번(베이스) 서보의 '정면' 각도. 실물 코드(dofbot_kin.S1_ZERO)에 맞춰 run_sim/sim_world 가 덮어쓴다
# (vlm_control_v3: 실물은 85 가 정면 -> sim 팔도 85 가 정면이 되게 해서 실물 오프셋을 흉내 냄)
S1_ZERO = 90.0


def servo_to_q(s5):
    return [s5[0] - S1_ZERO, 90.0 - s5[1], 90.0 - s5[2], 90.0 - s5[3], s5[4] - 90.0]


def q_to_servo(q5):
    return [q5[0] + S1_ZERO, 90.0 - q5[1], 90.0 - q5[2], 90.0 - q5[3], q5[4] + 90.0]


class Sim:
    def __init__(self, scene="l2_basic", jitter=0.0, seed=None, look=(86, 126, 0, 1, 90), view=False, speed=1.0,
                 servo_err=0.0):
        with open(os.path.join(HERE, "dofbot_sim.xml"), encoding="utf-8") as f:
            xml = f.read()
        obj_xml, self.items = scenes.build(scene, jitter, seed)
        # 서보 오차 (도): 관절 1~5 마다 고정 치우침, 실제 각 = 명령 + 오차, 읽기 = 실제 각.
        # 근거: 실물 관측 자세 명령 [86,126,0,1,90] -> 읽기 [85,127,0,2,89] (calib.json, 관절당 ±1)
        rs = np.random.RandomState(None if seed is None else seed + 7919)
        self.servo_err = [float(v) for v in rs.uniform(-servo_err, servo_err, 5)] if servo_err else [0.0] * 5
        self.m = mujoco.MjModel.from_xml_string(xml.replace("<!--OBJECTS-->", obj_xml))
        self.d = mujoco.MjData(self.m)
        self.dt = self.m.opt.timestep
        self.qadr = [self.m.jnt_qposadr[mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_JOINT, "joint%d" % i)]
                     for i in range(1, 6)]
        self.gadr = self.m.jnt_qposadr[mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_JOINT, "finger_l")]
        # 시작 자세 = 관측 자세, 그리퍼 열림
        s6 = list(look) + [30]
        c = self._servo_to_ctrl(self._apply_err(s6))
        for i in range(5):
            self.d.qpos[self.qadr[i]] = c[i]
        self.d.ctrl[:] = c
        self.seg = (np.array(c), np.array(c), 0.0, 1e-9)    # (시작 ctrl, 목표 ctrl, 시작 시각, 걸리는 시간)
        mujoco.mj_forward(self.m, self.d)
        self.viewer = None
        self.speed = speed
        self._wall0 = None
        if view:
            import importlib
            self.viewer = importlib.import_module("mujoco.viewer").launch_passive(self.m, self.d)
            self.viewer.cam.lookat[:] = [0.15, 0.0, 0.05]
            self.viewer.cam.distance, self.viewer.cam.azimuth, self.viewer.cam.elevation = 0.75, 200, -30
        self.step(0.8)                                       # 물체가 바닥에 내려앉을 때까지
        for name, cls, x0, y0, _ in self.items:
            p = self.body_pos(name)
            if math.hypot(p[0] - x0, p[1] - y0) > 3:
                print("[sim 경고] 시작 배치에서 %s 가 %.0f mm 밀림 (다른 물체와 겹침?)" % (name, math.hypot(p[0] - x0, p[1] - y0)))

    # ---------------------------------------------------------------- 서보 <-> MuJoCo 명령
    def _apply_err(self, s6):
        return [v + e for v, e in zip(s6[:5], self.servo_err)] + list(s6[5:])

    @staticmethod
    def _servo_to_ctrl(s6):
        q = servo_to_q(s6[:5])
        w = grip_servo_to_width(s6[5])
        return [math.radians(v) for v in q] + [(FINGER_OPEN - w / 2.0) / 1000.0]

    def command(self, s6, t_ms):
        cur = self.d.ctrl.copy()
        self.seg = (cur, np.array(self._servo_to_ctrl(self._apply_err(s6))), self.d.time, max(t_ms, 1) / 1000.0)

    def read_servo(self, i):
        if i == 6:
            d_mm = self.d.qpos[self.gadr] * 1000.0
            return int(round(grip_width_to_servo(2.0 * (FINGER_OPEN - d_mm))))
        q = [math.degrees(self.d.qpos[a]) for a in self.qadr]
        return int(round(q_to_servo(q)[i - 1]))

    # ---------------------------------------------------------------- 물리 진행
    def step(self, seconds):
        n = max(1, int(round(seconds / self.dt)))
        c0, c1, t0, dur = self.seg
        for _ in range(n):
            a = min(1.0, max(0.0, (self.d.time - t0) / dur))
            self.d.ctrl[:] = c0 + (c1 - c0) * a
            mujoco.mj_step(self.m, self.d)
            if self.viewer is not None and int(self.d.time / self.dt) % 8 == 0:
                self._sync()

    def _sync(self):
        if not self.viewer.is_running():
            return
        self.viewer.sync()
        if self._wall0 is None:
            self._wall0 = (_rt.time(), self.d.time)
        ahead = (self.d.time - self._wall0[1]) / self.speed - (_rt.time() - self._wall0[0])
        if ahead > 0:
            _rt.sleep(ahead)

    # ---------------------------------------------------------------- 물체 상태
    def body_pos(self, name):
        return self.d.body(name).xpos * 1000.0

    def body_yaw(self, name):
        R = self.d.body(name).xmat.reshape(3, 3)
        return math.degrees(math.atan2(R[1, 0], R[0, 0]))

    def tcp(self):
        return self.d.site("tcp").xpos * 1000.0


class SimArm:
    """Arm_Lib.Arm_Device 흉내. dofbot_arm 은 이 두 함수만 쓴다."""

    def __init__(self, sim):
        self.sim = sim

    def Arm_serial_servo_write6(self, s1, s2, s3, s4, s5, s6, t_ms):
        self.sim.command([s1, s2, s3, s4, s5, s6], t_ms)

    def Arm_serial_servo_read(self, i):
        return self.sim.read_servo(i)


class SimTime:
    """time 모듈 대신 쓰는 시계. sleep 하는 동안 물리가 진행된다. 나머지 함수는 진짜 time 으로 넘긴다."""

    def __init__(self, sim):
        self.sim = sim

    def sleep(self, s):
        if s > 0:
            self.sim.step(s)

    def time(self):
        return self.sim.d.time

    def __getattr__(self, k):
        return getattr(_rt, k)


# -------------------------------------------------------------------- 가짜 검출
def _geom_points(m, d, gid, rings=2):
    """geom 표면의 대표점들 (월드, mm). rings: 원기둥 높이 방향 고리 수 (2 = 위·아래 끝만, 기존)."""
    t = m.geom_type[gid]
    sz = m.geom_size[gid]
    R = d.geom_xmat[gid].reshape(3, 3)
    p = d.geom_xpos[gid]
    if t == mujoco.mjtGeom.mjGEOM_BOX:
        loc = np.array([[sx, sy, sz_] for sx in (-1, 1) for sy in (-1, 1) for sz_ in (-1, 1)]) * sz[:3]
    elif t == mujoco.mjtGeom.mjGEOM_SPHERE:
        k = np.arange(40) + 0.5
        ph = np.arccos(1 - 2 * k / 40.0)
        th = math.pi * (1 + 5 ** 0.5) * k
        loc = sz[0] * np.stack([np.cos(th) * np.sin(ph), np.sin(th) * np.sin(ph), np.cos(ph)], 1)
    elif t == mujoco.mjtGeom.mjGEOM_CYLINDER:
        a = np.linspace(0, 2 * math.pi, 16, endpoint=False)
        ring = np.stack([sz[0] * np.cos(a), sz[0] * np.sin(a)], 1)
        loc = np.concatenate([np.c_[ring, np.full(16, zz)] for zz in np.linspace(-sz[1], sz[1], max(2, rings))])
    else:
        return np.zeros((0, 3))
    return (loc @ R.T + p) * 1000.0


def _inside(poly, x, y):
    n, ok = len(poly), False
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            ok = not ok
    return ok


class SimVision:
    """물체 3D 점 -> (높이 보정의 역) -> 바닥점 -> H 의 역 -> 픽셀. detect_bridge 가 쓰는 보정 모델의 정확한 역이다.
    즉 '완벽한 YOLO 상자'를 만든다. 남는 오차는 detect_bridge 의 위치 추정 방식(상자 가운데 + 높이 절반 보정 등) 자체의 것."""

    def __init__(self, sim, H, cam, score=0.9, px_noise=0.0, seed=None, visible_only=False):
        self.sim, self.H, self.Hi, self.cam = sim, H, np.linalg.inv(H), np.array(cam, float)
        # 2026-12-03: visible_only=True 면 화면 안에 보이는 점만으로 상자를 만든다 (실제 YOLO 처럼).
        # 기존(False)은 화면 위로 잘린 부분까지 상자 폭에 넣어, 세운 병의 상자 가운데 오차를 실제와 다르게 만든다.
        self.visible_only = visible_only
        self.score, self.px_noise = score, px_noise
        self.rng = np.random.default_rng(seed)
        self.view = [self._pix2floor(u, v) for u, v in ((0, 0), (IMG_W, 0), (IMG_W, IMG_H), (0, IMG_H))]
        self.last = {}            # tuple(box) -> body 이름 (enrich 에서 진짜 물체 찾기)
        self.look_s1 = 86.0       # 2026-12-04: H 를 잰 관측 자세의 밑판 각도. 밑판이 돌면 장면을 반대로 돌려 본다 (옆 시선)
        self.delta = 0.0

    def _base_delta(self):
        q = [math.degrees(self.sim.d.qpos[a]) for a in self.sim.qadr]
        return q_to_servo(q)[0] - self.look_s1

    def _local(self, P):
        """로봇 좌표 -> 밑판이 delta 만큼 돈 카메라 기준(관측 자세 틀) 좌표"""
        a = math.radians(-self.delta)
        c, s = math.cos(a), math.sin(a)
        return np.array([P[0] * c - P[1] * s, P[0] * s + P[1] * c] + list(P[2:]))

    def _pix2floor(self, u, v):
        p = self.H.dot([u, v, 1.0])
        return p[0] / p[2], p[1] / p[2]

    def _to_pix(self, P):
        C, Zc = self.cam, self.cam[2]
        h = min(P[2], Zc - 5.0)
        k = Zc / (Zc - h)
        fx, fy = C[0] + (P[0] - C[0]) * k, C[1] + (P[1] - C[1]) * k
        q = self.Hi.dot([fx, fy, 1.0])
        if q[2] <= 0:
            return None
        return q[0] / q[2], q[1] / q[2]

    def dets(self):
        m, d = self.sim.m, self.sim.d
        out, self.last = [], {}
        self.delta = self._base_delta()
        for name, cls, _, _, _ in self.sim.items:
            b = d.body(name)
            cx, cy = self._local([b.xpos[0] * 1000.0, b.xpos[1] * 1000.0])
            if b.xpos[2] * 1000.0 > 150 or not _inside(self.view, cx, cy):
                continue                               # 화면 밖, 또는 그리퍼에 들려 있음
            rings = 24 if self.visible_only else 2
            pts = np.concatenate([_geom_points(m, d, g, rings) for g in range(m.ngeom) if m.geom_bodyid[g] == b.id])
            pix = [self._to_pix(self._local(P)) for P in pts]
            pix = np.array([p for p in pix if p is not None])
            if self.visible_only and len(pix):
                pix = pix[(pix[:, 0] >= 0) & (pix[:, 0] <= IMG_W - 1) & (pix[:, 1] >= 0) & (pix[:, 1] <= IMG_H - 1)]
            if len(pix) == 0:
                continue
            x1, y1 = pix.min(0)
            x2, y2 = pix.max(0)
            if self.px_noise:
                x1, y1, x2, y2 = np.array([x1, y1, x2, y2]) + self.rng.normal(0, self.px_noise, 4)
            x1, x2 = max(0.0, x1), min(IMG_W - 1.0, x2)
            y1, y2 = max(0.0, y1), min(IMG_H - 1.0, y2)
            if x2 - x1 < 4 or y2 - y1 < 4:
                continue
            box = [int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2))]
            out.append(box + [self.score, cls])
            self.last[tuple(box)] = name
        return {"t": d.time, "h": IMG_H, "dets": out}

    def enrich(self, objs):
        """detect_bridge.enrich 대신: 사진 분석(방향, 컵 모양) 결과를 실제 값으로 채운다."""
        for o in objs:
            if o.get("x") is None:
                continue
            name = self.last.get(tuple(o["box"]))
            if name is None:
                continue
            cls = o["cls"]
            sh = scenes.SHAPES[cls]
            p = self.sim.body_pos(name)
            if sh["kind"] == "cup":
                pl = self._local(p)
                o["cup"] = dict(h=float(sh["h"]), r_top=float(sh["r"]), rim_center=(round(pl[0], 1), round(pl[1], 1)))
                continue
            if sh["kind"] == "box":
                a, bb, _ = sh["size"]
                long_local, elong = (0.0, a / bb) if a >= bb else (90.0, bb / a)
            elif sh["kind"] == "cyl_lying":
                long_local, elong = 0.0, sh["length"] / (2 * sh["r"])
            else:
                long_local, elong = 0.0, 1.0
            phi = self.sim.body_yaw(name) + long_local - self.delta
            psi = math.degrees(math.atan2(o["y"], o["x"]))
            th = (phi - psi) % 180.0
            if th > 90.0:
                th -= 180.0
            o["axis_deg"], o["elong"] = round(th, 1), round(elong, 2)
        return objs


# -------------------------------------------------------------------- 결과 판정
def judge(sim, targets=None):
    """각 물체가 맞는 쪽 놓는 구역(sort_l2 DROP 자리 근처)에 놓였는지. 정상 = 오른쪽(y<0), defective = 왼쪽(y>0).
    구역: x -30~160, |y| 110~250 (DROP 8자리를 모두 포함)"""
    rows = []
    for name, cls, x0, y0, _ in sim.items:
        if targets is not None and name not in targets:
            continue
        p = sim.body_pos(name)
        want = targets[name] if targets is not None else ("left" if cls == "defective" else "right")
        moved = math.hypot(p[0] - x0, p[1] - y0) > 30
        zone = -30 < p[0] < 160 and 110 < abs(p[1]) < 250
        if math.hypot(p[0], p[1]) > 600:
            res = "날아감(sim 오류)"
        elif p[2] > 80 and scenes.SHAPES[cls]["kind"] != "bottle":
            res = "들린 채"
        elif zone and ((want == "right") == (p[1] < 0)):
            res = "성공"
        elif zone:
            res = "반대쪽"
        elif moved:
            res = "밀림/떨어뜨림"
        else:
            res = "안 옮겨짐"
        rows.append(dict(name=name, cls=cls, want=want, start=(round(x0), round(y0)),
                         end=(round(p[0]), round(p[1]), round(p[2])), result=res))
    return rows
