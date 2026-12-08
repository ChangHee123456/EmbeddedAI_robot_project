# -*- coding: utf-8 -*-
"""시뮬레이션 장면: 물체 모양(실물 근사)과 놓는 위치.

물체 치수는 강의 xml(dofbot_simple.xml)·강의 OBJ_H 값 기준의 근사다. 실물을 자로 재면 SHAPES 만 고치면 된다.
위치는 로봇 기준 mm (x 정면, y 왼쪽), yaw 는 위에서 본 회전 deg.
cls 는 우리 YOLO 클래스 이름 (sort_l2 / detect_bridge 와 같음).
"""
import math
import os
import random

# cls: 모양 정의. 길이 mm, 질량 g.  ※ '가정' 표시는 실측 필요
SHAPES = {
    "square":    dict(kind="box", size=(30, 30, 30), mass=15, rgba="0.95 0.80 0.20 1"),       # 노랑 큐브
    "defective": dict(kind="box", size=(30, 30, 30), mass=15, rgba="0.85 0.15 0.12 1"),       # 빨강 큐브 = 결함 대용
    "AA":        dict(kind="cyl_lying", r=7.0, length=50, mass=23, rgba="0.15 0.15 0.17 1"),  # 누운 건전지
    "ball":      dict(kind="sphere", r=20.0, mass=2.7, rgba="0.98 0.55 0.10 1"),              # 탁구공
    "eraser":    dict(kind="box", size=(40, 25, 10), mass=20, rgba="0.25 0.45 0.85 1"),       # 실측 2026-12-04 (눕힌 상태, 무게 가정)
    "cup":       dict(kind="cup", r=35.0, r_bot=25.0, h=75, wall=1.5, mass=4, rgba="0.96 0.96 0.94 1"),  # 실측 2026-12-04: 윗지름 70, 아랫지름 50, 높이 75 (무게 가정)
    "bita500":   dict(kind="bottle", r=21.0, h=140, mass=150, rgba="0.42 0.22 0.08 1"),       # 실측: 지름 42(11/28), 높이 뚜껑 포함 140·없으면 138(12/4) (무게 가정)
    # 2026-12-04 불량 병 (run_agent_sim.py 의 v4.3 비전 흉내용. 제어에는 bita500/defective 로 보인다)
    "bita_nocap": dict(kind="bottle", r=21.0, h=138, mass=150, rgba="0.45 0.25 0.10 1"),      # 뚜껑 없는 병
    "bita_label": dict(kind="bottle", r=21.0, h=140, mass=150, rgba="0.40 0.20 0.06 1"),      # 라벨 손상 병
}

# 장면: [(cls, x, y, yaw)]. 관측 자세 [86,126] 에서 화면에 들어오고 sort_l2 MAX_X(290) 안인 곳.
# 화면 바닥 범위 (calib H): 가까운 끝 x~170 (y -81~66), 먼 끝 x~345 (y -149~96). 물체끼리 겹치면 시작부터 튕겨 나감
SCENES = {
    "cube": [("square", 220, -20, 0)],
    "bottle": [("bita500", 205, 0, 0)],
    "bottle_side": [("bita500", 230, 35, 0)],        # 2026-12-03: 좌우로 비킨 병 (위치 오차 큰 곳)
    "bottle_side_r": [("bita500", 250, -30, 0)],
    "battery_swap": [("AA", 185, -35, 0), ("AA", 210, 55, 20)],
    # 2026-12-04 병 판정 검증 (run_agent_sim.py): 정상 앞줄 가운데 / 뚜껑 없음 뒷줄 / 라벨 손상 앞줄
    "bottles3": [("bita_label", 200, 0, 0), ("bita500", 260, -35, 0), ("bita_nocap", 265, 40, 0)],
    "bottles3_mix": [("bita_label", 200, 0, 0), ("bita500", 260, -35, 0), ("bita_nocap", 265, 40, 0),
                     ("square", 195, -60, 10), ("AA", 200, 65, 20)],
    "l2_basic": [
        ("bita500", 205, 0, 0),
        ("square", 200, -60, 10),
        ("AA", 215, 55, 20),
        ("eraser", 260, -30, 30),
        ("ball", 270, -90, 0),
        ("cup", 285, 20, 0),
        ("defective", 270, 70, -15),
    ],
}


def _m(v):
    return "%.5f" % (v / 1000.0)


def body_xml(name, cls, x, y, yaw):
    s = SHAPES[cls]
    k = s["kind"]
    mass = s["mass"] / 1000.0
    c = s["rgba"]
    g = []
    if k == "box":
        a, b, h = s["size"]
        z = h / 2.0
        g.append('<geom type="box" size="%s %s %s" rgba="%s" mass="%g"/>' % (_m(a / 2), _m(b / 2), _m(h / 2), c, mass))
    elif k == "sphere":
        z = s["r"]
        g.append('<geom type="sphere" size="%s" rgba="%s" mass="%g" condim="6" friction="1 0.005 0.0002"/>'
                 % (_m(s["r"]), c, mass))
    elif k == "cyl_lying":
        z = s["r"]
        # condim 6 = 구름 마찰 포함. 기본(condim 3)이면 누운 원기둥이 놓인 뒤 끝없이 굴러가 버림 (sim 오류)
        g.append('<geom type="cylinder" size="%s %s" euler="0 90 0" rgba="%s" mass="%g" condim="6" friction="1 0.005 0.0005"/>'
                 % (_m(s["r"]), _m(s["length"] / 2), c, mass))
        g.append('<geom type="cylinder" size="%s %s" pos="%s 0 0" euler="0 90 0" rgba="0.85 0.65 0.15 1" mass="0.0005"/>'
                 % (_m(s["r"] + 0.2), _m(4), _m(s["length"] / 2 - 4)))
    elif k == "bottle":
        r, h = s["r"], s["h"]
        z = 0.0
        body_h, neck_h, cap_h = h * 0.70, h * 0.20, h * 0.10
        g.append('<geom type="cylinder" size="%s %s" pos="0 0 %s" rgba="%s" mass="%g"/>'
                 % (_m(r), _m(body_h / 2), _m(body_h / 2), c, mass * 0.9))
        g.append('<geom type="cylinder" size="%s %s" pos="0 0 %s" rgba="%s" mass="%g"/>'
                 % (_m(r * 0.65), _m(neck_h / 2), _m(body_h + neck_h / 2), c, mass * 0.08))
        g.append('<geom type="cylinder" size="%s %s" pos="0 0 %s" rgba="0.95 0.78 0.10 1" mass="%g"/>'
                 % (_m(r * 0.75), _m(cap_h / 2), _m(body_h + neck_h + cap_h / 2), mass * 0.02))
    elif k == "cup":
        # 속이 빈 컵: 벽 조각 16개 + 바닥 (cup_grasp 가 벽 한 겹을 집으므로 꽉 찬 원기둥이면 안 됨)
        # 2026-12-04: 위가 넓은 원뿔대 (r=윗 반지름, r_bot=아랫 반지름). 벽 조각을 바깥으로 기울여 놓는다
        r, h, w = s["r"], s["h"], s["wall"]
        rb = s.get("r_bot", r)
        rm = (r + rb) / 2.0
        tilt = math.atan2(r - rb, h)
        slant = math.hypot(h, r - rb)
        z = 0.0
        n = 16
        seg = 2 * math.pi * rm / n * 0.55
        for i in range(n):
            a = 2 * math.pi * i / n
            # 회전 = z 축 a 다음 (돌린) y 축 tilt: 조각 높이 방향 위쪽이 바깥(반지름 방향)으로 기움
            qz = (math.cos(a / 2), 0.0, 0.0, math.sin(a / 2))
            qy = (math.cos(tilt / 2), 0.0, math.sin(tilt / 2), 0.0)
            q = (qz[0] * qy[0], -qz[3] * qy[2], qz[0] * qy[2], qz[3] * qy[0])
            g.append('<geom type="box" size="%s %s %s" pos="%s %s %s" quat="%.6f %.6f %.6f %.6f" rgba="%s" mass="%g"/>'
                     % (_m(w / 2), _m(seg), _m(slant / 2), _m(rm * math.cos(a)), _m(rm * math.sin(a)), _m(h / 2),
                        q[0], q[1], q[2], q[3], c, mass / (n + 1)))
        g.append('<geom type="cylinder" size="%s %s" pos="0 0 %s" rgba="%s" mass="%g"/>'
                 % (_m(rb), _m(w / 2), _m(w / 2), c, mass / (n + 1)))
    else:
        raise ValueError(k)
    return ('<body name="%s" pos="%s %s %s" euler="0 0 %g"><freejoint/>%s</body>'
            % (name, _m(x), _m(y), _m(z + 0.5), yaw, "".join(g)))


def build(scene, jitter=0.0, seed=None):
    """장면 이름 -> (물체 xml 문자열, 물체 목록 [(body 이름, cls, x, y, yaw)]). jitter: 위치 흔들기 mm (yaw 는 x3)"""
    rng = random.Random(seed)
    items = []
    for i, (cls, x, y, yaw) in enumerate(SCENES[scene]):
        if jitter:
            x += rng.uniform(-jitter, jitter)
            y += rng.uniform(-jitter, jitter)
            yaw += rng.uniform(-3 * jitter, 3 * jitter)
        items.append(("obj%d_%s" % (i, cls), cls, x, y, yaw))
    xml = "\n    ".join(body_xml(*it) for it in items)
    if os.environ.get("SIM_BOXES", "0") == "1":
        xml += "\n    " + boxes_xml()
    return xml, items


# 2026-12-07: 실물 박스 (안쪽 205 x 110, 벽 높이 50 (12/8 잘라 낮춤), 긴 쪽 앞뒤). 가운데는 vlm_control_v3/sort_l2.BOX_CENTER 와 같게.
# SIM_BOXES=1 일 때만 넣는다 (예전 결과와 비교할 땐 끔). 벽이 없으면 위에서 놓은 물체가 굴러 나가 실패로 판정됨
BOX_CENTERS = [(32.5, 215.0), (32.5, -200.0)]   # 12/8 실측
BOX_IN = (205.0, 110.0)
BOX_H, BOX_T = 50.0, 4.0


def boxes_xml():
    g = []
    L, W = BOX_IN
    for cx, cy in BOX_CENTERS:
        for dx, dy, hx, hy in ((L / 2 + BOX_T / 2, 0, BOX_T / 2, W / 2 + BOX_T), (-L / 2 - BOX_T / 2, 0, BOX_T / 2, W / 2 + BOX_T),
                               (0, W / 2 + BOX_T / 2, L / 2, BOX_T / 2), (0, -W / 2 - BOX_T / 2, L / 2, BOX_T / 2)):
            g.append('<geom type="box" pos="%s %s %s" size="%s %s %s" rgba="0.75 0.6 0.4 0.6"/>'
                     % (_m(cx + dx), _m(cy + dy), _m(BOX_H / 2), _m(hx), _m(hy), _m(BOX_H / 2)))
    return '<body name="boxes" pos="0 0 0">%s</body>' % "".join(g)

# 물체별 단독 시험: l2_basic 과 같은 자리에 하나만 (연쇄 실패와 진짜 잡기 실패를 나누기 위함). 예: --scene solo_AA
# 공을 두 H(기존 큐브 H / v3 마커 H) 모두의 화면 안쪽에 둔 단독 시험 (l2_basic 의 (270,-90)은 v3 H 에서 화면 오른쪽 끝에 잘림)
SCENES["solo_ball_in"] = [("ball", 260, -50, 0)]
for _cls, _x, _y, _yaw in SCENES["l2_basic"]:
    SCENES["solo_" + _cls] = [(_cls, _x, _y, _yaw)]
