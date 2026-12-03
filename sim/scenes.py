# -*- coding: utf-8 -*-
"""시뮬레이션 장면: 물체 모양(실물 근사)과 놓는 위치.

물체 치수는 강의 xml(dofbot_simple.xml)·강의 OBJ_H 값 기준의 근사다. 실물을 자로 재면 SHAPES 만 고치면 된다.
위치는 로봇 기준 mm (x 정면, y 왼쪽), yaw 는 위에서 본 회전 deg.
cls 는 우리 YOLO 클래스 이름 (sort_l2 / detect_bridge 와 같음).
"""
import math
import random

# cls: 모양 정의. 길이 mm, 질량 g.  ※ '가정' 표시는 실측 필요
SHAPES = {
    "square":    dict(kind="box", size=(30, 30, 30), mass=15, rgba="0.95 0.80 0.20 1"),       # 노랑 큐브
    "defective": dict(kind="box", size=(30, 30, 30), mass=15, rgba="0.85 0.15 0.12 1"),       # 빨강 큐브 = 결함 대용
    "AA":        dict(kind="cyl_lying", r=7.0, length=50, mass=23, rgba="0.15 0.15 0.17 1"),  # 누운 건전지
    "ball":      dict(kind="sphere", r=20.0, mass=2.7, rgba="0.98 0.55 0.10 1"),              # 탁구공
    "eraser":    dict(kind="box", size=(44, 22, 12), mass=20, rgba="0.25 0.45 0.85 1"),       # 강의 치수
    "cup":       dict(kind="cup", r=24.0, h=56, wall=1.5, mass=3, rgba="0.96 0.96 0.94 1"),   # 미니 종이컵 (강의 56 mm)
    "bita500":   dict(kind="bottle", r=21.0, h=138, mass=150, rgba="0.42 0.22 0.08 1"),       # 2026-11-28 실측 높이 138, 지름 42 (무게는 가정)
}

# 장면: [(cls, x, y, yaw)]. 관측 자세 [86,126] 에서 화면에 들어오고 sort_l2 MAX_X(290) 안인 곳.
# 화면 바닥 범위 (calib H): 가까운 끝 x~170 (y -81~66), 먼 끝 x~345 (y -149~96). 물체끼리 겹치면 시작부터 튕겨 나감
SCENES = {
    "cube": [("square", 220, -20, 0)],
    "bottle": [("bita500", 205, 0, 0)],
    "bottle_side": [("bita500", 230, 35, 0)],        # 2026-12-03: 좌우로 비킨 병 (위치 오차 큰 곳)
    "bottle_side_r": [("bita500", 250, -30, 0)],
    "battery_swap": [("AA", 185, -35, 0), ("AA", 210, 55, 20)],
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
        r, h, w = s["r"], s["h"], s["wall"]
        z = 0.0
        n = 16
        seg = 2 * math.pi * r / n * 0.55
        for i in range(n):
            a = 2 * math.pi * i / n
            g.append('<geom type="box" size="%s %s %s" pos="%s %s %s" euler="0 0 %g" rgba="%s" mass="%g"/>'
                     % (_m(w / 2), _m(seg), _m(h / 2), _m(r * math.cos(a)), _m(r * math.sin(a)), _m(h / 2),
                        math.degrees(a), c, mass / (n + 1)))
        g.append('<geom type="cylinder" size="%s %s" pos="0 0 %s" rgba="%s" mass="%g"/>'
                 % (_m(r * 0.8), _m(w / 2), _m(w / 2), c, mass / (n + 1)))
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
    return xml, items

# 물체별 단독 시험: l2_basic 과 같은 자리에 하나만 (연쇄 실패와 진짜 잡기 실패를 나누기 위함). 예: --scene solo_AA
# 공을 두 H(기존 큐브 H / v3 마커 H) 모두의 화면 안쪽에 둔 단독 시험 (l2_basic 의 (270,-90)은 v3 H 에서 화면 오른쪽 끝에 잘림)
SCENES["solo_ball_in"] = [("ball", 260, -50, 0)]
for _cls, _x, _y, _yaw in SCENES["l2_basic"]:
    SCENES["solo_" + _cls] = [(_cls, _x, _y, _yaw)]
