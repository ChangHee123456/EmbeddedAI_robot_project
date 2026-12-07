# -*- coding: utf-8 -*-
"""L2 분류 루프 (제어 v3, 2026-12-01): 관측 -> 인식(v3) -> 이동 -> 파지 -> 분류 (정상 = 오른쪽, defective = 왼쪽)

    python3 sort_l2.py                 # 지금 보이는 물체와 계획만 출력
    python3 sort_l2.py --execute --once     # 하나만 옮기고 끝
    python3 sort_l2.py --execute            # 더 집을 게 없을 때까지 반복 (최대 --max 개)
결과 기록: logs/sort_YYYYmmdd.csv
"""
import argparse
import csv
import datetime
import math
import os
import time

import dofbot_arm as arm
import detect_bridge

HERE = os.path.dirname(os.path.abspath(__file__))

# 물체별 잡는 높이 (그리퍼 끝 z, mm) 와 그리퍼 닫는 각도
GRASP = {            # cls: (z, grip)
    "square": (15, 170),     # 노랑 큐브 30 mm
    "AA": (8, 170),          # 12/7: grip=175 는 빈손(172)을 성공으로 오판 -> 170 원복 (빈손 168 정확 판별)
    "eraser": (8, 170),      # 12/7: 가로 지우개 z=10 실패 -> z=8 에서 g=115 성공 확인
    "ball": (18, 170),
    "cup": (25, 120),        # 정상 컵은 cup_grasp(CUP_GRIP=178) 사용
    "bita500": (60, 145),    # 2026-12-01: 실측 115도 정지 -> 135. 12/5: 135 는 들 때 병이 미끄러짐(118->134) -> 145 (실물 112~115 유지)
    "defective": (15, 170),  # 결함품은 infer_defective_shape 로 형상별 분기, 미분류 시 기본값
}
TALL_PX = 250                # 화면에서 상자 높이가 이보다 크면 키 큰 물체 -> 높게 잡는다
TALL_Z = 55.0                # 2026-12-01: 40 -> 55 (+15mm 상향)
TOP_CLIP_PX = 15             # 상단이 이 픽셀 이내로 잘린 키 큰 물체는 LOOK_HIGH 로 뚜껑 재확인
TOP_CHECK_MIN_PX = 100       # 2026-12-03: 뚜껑 재확인 대상 최소 높이. 뒷줄 병(136~240px)도 포함 (파지용 TALL_PX 와 분리)
LOOK_HIGH_DS4 = 18           # 뚜껑 확인 시 손목(4번 서보)만 위로 들어올리는 각도 (deg). H 재보정 불필요
LIFT = 105.0                 # 잡은 뒤 들어 올리는 높이 (z_grasp + LIFT)
APPROACH_CLEAR = 30.0        # 12/7: 잡으러 갈 때 물체 윗면 위로 둘 여유 (mm)
APPROACH_MIN = 40.0          # 접근 높이 최소 (잡는 높이 위 mm)
BITA_FWD = -10.0             # 비타500 반경 보정 (mm). -20 은 얕게 잡힘 -> -10 으로 +1cm 전진 (2026-12-01)

# 내려놓는 자리 (mm). 정상 = 오른쪽(y<0), 결함 = 왼쪽(y>0). S1_ZERO=85, CORR=(17.5,0,8.5) 기준 IK 검증
# 2026-12-05 경진대회 배치(안내 6쪽: 박스는 로봇 양옆 좌·우 2개, 로봇 뒤에서 본 좌우) + 실측 박스에 맞춤.
#   실측 박스: 안쪽 앞뒤 205 mm x 옆 110 mm, 긴 쪽이 앞뒤. 회전축에서 박스 안쪽 벽까지 옆으로 120 mm,
#   박스 가운데는 회전축보다 약 40 mm 앞 -> 가운데 (40, ±175), 앞뒤 범위 x -62 ~ 142, 옆 범위 |y| 120 ~ 230.
#   예전 8자리(x 20~120, |y| 140~215)는 박스 앞쪽에 몰려 실물에서 앞쪽에 놓였다 (12/5).
#   오른쪽은 1번 서보 여유가 적어(S1_ZERO 85 -> 오른쪽 최대 82도) x <= 0 에는 팔이 안 닿는다 -> 놓는 자리는 x 15 ~ 100.
#   물체 지름 ~44 기준 벽까지 여유: 앞 20 mm 이상, 옆 20 mm 이상. 모든 자리 z 13~145 mm IK 통과 (12/5, PC 드라이런).
# 2026-12-07 실물 배치 (사진·팔 확인): 두 박스 모두 앞뒤 가운데가 회전축 근처 (시트와 안 겹치게 옆에 붙임).
#   팔을 (15, ±175) 높이 100 에 보내 확인: 왼쪽 = 박스 한가운데·바깥 벽에 아주 약간 가까움,
#   오른쪽 = 가운데보다 조금 뒤·바깥 벽에 아주 약간 가까움 -> 가운데 왼 (15, 168), 오 (25, -168).
#   팔은 회전축보다 앞(x 약 10 이상)에만 닿으므로 박스 앞쪽 절반에만 놓는다. 대회 때 박스 네 모서리 테이프 표시 자리에 둘 것
BOX_CENTER = {"left": (15.0, 168.0), "right": (25.0, -168.0)}
BOX_SIZE = (205.0, 110.0)    # 박스 안쪽 (앞뒤, 옆) mm
# 놓는 순서 (앞뒤 x, 바깥쪽 +) mm. 바깥쪽 = 로봇에서 멀어지는 쪽 (|y| 커짐).
#   처음 세 자리를 앞뒤로 ~43 mm 씩 띄워 3개까지는 서로 안 겹치게, 4·5번째는 사이에 옆으로 비켜 놓는다.
# 2026-12-07: 박스 가운데 기준 (앞뒤 +, 바깥쪽 +). 앞쪽 절반에 가운데 1자리 + 2줄 x 2칸 (줄 사이 44, 칸 사이 60 mm)
#   왼쪽 x 20/50/80, 오른쪽 x 30/60/90. 앞벽(가운데+102)까지 37 mm 이상, 옆벽까지 병 21 mm 이상
DROP_SLOTS_REL = [(35.0, 0.0), (5.0, -22.0), (65.0, 22.0), (5.0, 22.0), (65.0, -22.0)]
# 좌우 베이스 회전 보정 (deg, + = 위에서 볼 때 반시계 = 로봇 왼쪽으로 더 돎). 1번 서보 각도에 그대로 더해지는 값.
#   실측 박스 자리로 바꿨으므로 0. 그래도 앞(매트 쪽)으로 d mm 빗나가면 왼쪽 +, 오른쪽 - (d / 180 * 57.3) 도.
#   뒤(로봇 몸 쪽)로 빗나가면 부호 반대. 앞뒤 1 cm ≈ 3.2도. 오른쪽에 - 를 크게 주면 x 15 자리가 안 닿을 수 있다(그땐 다음 자리로 넘어감).
DROP_TURN_TRIM = {"left": 0.0, "right": 0.0}


def _turn(x, y, deg):
    """베이스 회전축 (x = -CORR[0], y = 0) 둘레로 deg 만큼 돌린 점. 1번 서보 각도에 deg 를 더하는 것과 같다."""
    if not deg:
        return x, y
    ax = -arm.CORR[0]
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    dx = x - ax
    return ax + dx * c - y * s, dx * s + y * c


def _box_slots(side):
    cx, cy = BOX_CENTER[side]
    out = 1.0 if cy >= 0 else -1.0
    pts = [(cx + rx, cy + out * ry) for rx, ry in DROP_SLOTS_REL]
    return [tuple(round(v, 1) for v in _turn(x, y, DROP_TURN_TRIM.get(side, 0.0))) for x, y in pts]


DROP = {side: _box_slots(side) for side in ("left", "right")}
DROP_ABOVE = 5.0             # 놓는 높이 = 잡은 높이 + 이 값 (박스 없을 때)
BOX_WALL_H = 66.0            # 2026-12-07: 박스 벽 높이 (책상 -> 위 끝, mm). 1번 서보 높이와 같음 (사용자)
BOX_TIP_CLEAR = 10.0         # 집게 끝을 벽 위 끝보다 이만큼 위에서 연다 (집게가 박스 안으로 안 들어감)


def drop_height(z):
    """(12/7) 놓는 높이 (그리퍼 끝 z). 집게 끝 = 벽 위 + BOX_TIP_CLEAR (76mm).
    병·컵은 손가락 아래로 60mm 매달려 바닥 16mm 위에서 놓임 (세운 채). 작은 물체는 50~70mm 떨어짐.
    (처음안 '물체 바닥이 벽 위 15mm' 는 병이 81mm 떨어져 쓰러지면 110mm 폭 박스 벽에 걸칠 수 있음)"""
    return max(z + DROP_ABOVE, BOX_WALL_H + BOX_TIP_CLEAR)
CARRY_Z = 130.0              # 옮길 때 최소 높이
MIN_SCORE = 0.5
MIN_SCORE_CLS = {"eraser": 0.40}   # 지우개는 신뢰도가 낮게 나오는 경우가 많아 기준 완화 (다른 품목은 0.5 유지)
MAX_X = 290.0                # 이보다 멀면 집지 않음
EMPTY_MARGIN = 3             # 들어 올린 뒤 그리퍼가 (닫는 값 - 이 값) 이상 닫혔으면 빈손 (12/7: 2->3, 빈손 167 오판 방지)
EMPTY_MARGIN_CLS = {"cup": -999}   # 컵은 벽만 집어 빈손 판정 끔
AA_HORIZ_FWD = -10.0         # 12/7: 가로 건전지(14mm)는 그리퍼 닫힐 때 손가락 끝이 ~10mm 앞으로 뻗어 지나침 -> 로봇 쪽 10mm 보정
FAILED = []
SKIP = set()


ROUND_CLS = ("ball", "defective")
ROUND_W = (25.0, 55.0)
# 둥근 물체 반경 보정 (mm). 2026-12-01 탁구공 실측: 0.0(0.5cm 짧음) -> +5.0
ROUND_FWD = 5.0


def effective_cls(o):
    """파지법 선택용 실제 형상 클래스. defective 는 shape/real_cls 가 있으면 그 형상을 따른다."""
    if o["cls"] == "defective":
        return o.get("shape") or o.get("real_cls") or "defective"
    return o["cls"]


def is_round(o):
    """상자가 거의 정사각형이고 실제 폭이 공 크기면 둥근 물체로 본다."""
    eff = effective_cls(o)
    if eff == "ball":
        return True
    if o["cls"] == "defective" and eff in ("square", "cup", "bita500"):
        return False
    x1, y1, x2, y2 = o["box"]
    w, h = float(x2 - x1), float(y2 - y1)
    wmm = o.get("width_mm")
    return (o["cls"] in ROUND_CLS and wmm is not None and ROUND_W[0] <= wmm <= ROUND_W[1]
            and 0.75 <= w / max(h, 1.0) <= 1.33 and h <= TALL_PX)


def approach_lift(o, z):
    """(12/7) 잡으러 갈 때 잡는 높이 위로 얼마나 올라가 있을지 (mm). 물체 윗면 + APPROACH_CLEAR, 최대 LIFT.
    예전엔 모든 물체가 LIFT(105) -> 낮은 물체도 높이 들었다 내리꽂음. 병·키 큰 물체는 그대로 LIFT."""
    eff = effective_cls(o)
    box = o.get("box")
    if eff == "bita500" or (box and len(box) == 4 and box[3] - box[1] > TALL_PX):
        return LIFT
    h = detect_bridge.HEIGHT.get(eff, detect_bridge.HEIGHT.get("defective", 40))
    return min(LIFT, max(APPROACH_MIN, h - z + APPROACH_CLEAR))


def grasp_of(o):
    """(잡는 높이 z, 닫는 값, 둥근 물체 여부). defective 내부 4종도 실제 형상에 맞는 파지법을 적용한다."""
    eff = effective_cls(o)
    if o["cls"] == "defective" and eff == "cup" and not DEFECTIVE_CUP_LIKE_NORMAL:
        # 찌그러진 종이컵은 테두리 벽 집기 대신 몸통 중간을 파지 (12/7: z=35->30, grip=150->170 헐거움·빈손 오판 방지)
        return 30.0, 170, False
    z, grip = GRASP.get(eff, GRASP["defective"])
    rnd = is_round(o)
    if rnd:
        wmm = o.get("width_mm")
        z = max(10.0, min(30.0, wmm / 2.0)) if wmm else 18.0
    elif o["box"][3] - o["box"][1] > TALL_PX:
        z = max(z, TALL_Z)
    return z, grip, rnd


ELONG_CLS = ("defective", "bita500")   # 12/7: AA/eraser 는 손목 회전 시 기울기 높이차·우측 각도 어긋남으로 전패 -> roll=0 고정
ELONG_RATIO = 1.5
FINGER_CLOSE = "lateral"
SQUARE_ROLL = os.environ.get("SQUARE_ROLL", "1") == "1"   # 2026-12-04: 정육면체 손목을 면 방향에 맞춤 (0 이면 예전처럼 회전 0)

# 2026-12-04: 미리 벌림. 그리퍼가 수직에서 20~40도 기울어 손목을 돌리면 두 손가락 높이가 달라진다 (차이 ~ 벌린 폭).
# 손목을 돌리는 정육면체/건전지/지우개만 '물체 폭 + 여유' 까지만 벌린다. 0 이면 끔.
PRESHAPE_MARGIN = float(os.environ.get("PRESHAPE_MARGIN", "0"))   # sim: 50mm 로 벌리면 P1 정육면체 6/6 -> 1/6 (빈손) -> 기본 끔
PRESHAPE_W = {"square": 30.0, "AA": 14.0, "eraser": 22.0}
GRIP_MAP = [(30, 63.0), (115, 42.0), (137, 30.0), (164.5, 14.0), (168.5, 0.0)]   # 서보 -> 손가락 사이 mm (실측 큐브 137·병 115)


def preshape_open(o, roll):
    """미리 벌릴 그리퍼 서보 값. 해당 없으면 None (기존처럼 최대로 벌림)."""
    w = PRESHAPE_W.get(effective_cls(o))
    if PRESHAPE_MARGIN <= 0 or w is None or abs(roll) < 5.0 or is_round(o):
        return None
    target = w + PRESHAPE_MARGIN
    for (s0, w0), (s1, w1) in zip(GRIP_MAP, GRIP_MAP[1:]):
        if w1 <= target <= w0:
            return int(round(s0 + (w0 - target) / (w0 - w1) * (s1 - s0)))
    return None
ROLL_SIGN = 1.0
AXIS_ELONG = 1.4


def _norm90(a):
    a = a % 180.0
    return a - 180.0 if a > 90.0 else a


def roll_of(o):
    """길쭉한 물체의 긴 방향에 맞춰 손목 회전 (deg). 손가락이 짧은 쪽(두께)을 쥐게 한다."""
    if SQUARE_ROLL and effective_cls(o) == "square" and o.get("x") is not None:
        # 2026-12-04: 정면이 아닌 칸(P1/P3/P4/P6)에서 정육면체를 비스듬히 물어 밀리던 문제.
        # 면 방향(로봇->물체 기준, 90도마다 같음)에 손목을 맞춘다. 방향을 못 재면 시트와 나란히 놓였다고 본다.
        th = o.get("axis_deg")
        if th is None:
            th = -math.degrees(math.atan2(o["y"], o["x"]))
        r = (th + 45.0) % 90.0 - 45.0
        return round(ROLL_SIGN * r, 1)
    if o["cls"] not in ELONG_CLS or is_round(o) or o["box"][3] - o["box"][1] > TALL_PX:
        return 0.0
    if o.get("axis_deg") is not None and (o.get("elong") or 0) >= AXIS_ELONG:
        th = o["axis_deg"]
        r = th if FINGER_CLOSE == "lateral" else th + 90.0
        return round(ROLL_SIGN * _norm90(r), 1)
    w, d = o.get("width_mm"), o.get("depth_mm")
    if not w or not d:
        return 0.0
    if w > ELONG_RATIO * d:
        long_axis = "lateral"
    elif d > ELONG_RATIO * w:
        long_axis = "radial"
    else:
        return 0.0
    return 90.0 if long_axis == FINGER_CLOSE else 0.0


CUP_BELOW_RIM = 15.0         # 컵 테두리에서 이만큼 아래 벽을 집는다 (mm, 말린 테두리 턱 바로 아래)
CUP_GRIP = 180               # 얇은 종이컵 벽이 틈으로 빠지지 않게 서보 최대치(180) 완전 밀착 (178 -> 180)
DEFECTIVE_CUP_LIKE_NORMAL = False  # True: 모든 불량 종이컵을 벽 파지. False: 좁으면(세로) 몸통 파지, 넓으면(가로) 벽 파지
DEFECTIVE_CUP_WIDE_MM = 55.0       # 가로 폭이 이 이상이면 그리퍼가 컵 안으로 빠지므로 정상 컵처럼 벽 파지(cup_grasp) 전환


def is_cup_grasp(o):
    """정상 컵 테두리 벽 파지(cup_grasp)를 적용할지 여부."""
    if o["cls"] == "cup":
        return True
    if effective_cls(o) == "cup":
        if DEFECTIVE_CUP_LIKE_NORMAL:
            return True
        wmm = o.get("width_mm")
        if wmm is not None and wmm >= DEFECTIVE_CUP_WIDE_MM:
            return True
        box = o.get("box")
        if box and len(box) == 4 and (box[0] <= 5 or box[2] >= 635):
            return True
    return False


def cup_grasp(o):
    """종이컵 전용: 컵이 그리퍼보다 넓으므로 몸통 대신 로봇 쪽 벽을 손가락 하나는 안, 하나는 밖으로 집는다."""
    import math
    g = o.get("cup")
    ox, oy = o.get("x"), o.get("y")
    box = o.get("box")
    clipped = bool(box and len(box) == 4 and (box[0] <= 5 or box[1] <= 10 or box[2] >= 635))
    use_g = False
    if g and not clipped:
        rcx, rcy = g["rim_center"]
        r_top = float(g.get("r_top", 0.0))
        h = float(g.get("h", 0.0))
        dist_ok = (ox is None or oy is None) or (math.hypot(rcx - ox, rcy - oy) <= 30.0)
        if 20.0 <= r_top <= 45.0 and 50.0 <= h <= 95.0 and dist_ok:
            use_g = True
    if use_g:
        cx, cy = g["rim_center"]
        r_top = float(g["r_top"])
        h = float(g["h"])
    elif ox is not None and oy is not None:
        # 화면 끝/상단 잘림 또는 cup_geometry 이상치일 때: 안정적인 바닥 중심 (x, y) + 실측 종이컵 치수(r=34, h=75) 사용
        cx, cy = float(ox), float(oy)
        r_top = 34.0
        h = 75.0
    else:
        return None
    r = math.hypot(cx, cy) or 1.0
    wx, wy = cx - cx / r * r_top, cy - cy / r * r_top
    z = max(25.0, h - CUP_BELOW_RIM)
    roll = 90.0 if FINGER_CLOSE == "lateral" else 0.0
    return wx, wy, z, CUP_GRIP, ROLL_SIGN * roll


def needs_top_check(o):
    """상단이 잘린 키 큰 물체(예: 세운 비타500)는 LOOK_HIGH 로 뚜껑 재확인이 필요하다."""
    x1, y1, x2, y2 = o["box"]
    # 먼 쪽 병은 아래 절반만 보여 박스가 세로로 길지 않으므로 가로세로 비율은 보지 않는다 (12/3 실측)
    return y1 <= TOP_CLIP_PX and (y2 - y1) > TOP_CHECK_MIN_PX and o["cls"] in ("defective", "bita500")


def verify_clipped_class(o):
    """손목(4번 서보)만 살짝 위로 들어 뚜껑이 보이게 재검출해 정상(bita500)/불량(defective)을 최종 확정한다.
    바닥 좌표 (x, y)는 기존 LOOK 자세에서 H 로 구한 값을 그대로 유지한다."""
    look_high = [arm.LOOK[0], arm.LOOK[1], arm.LOOK[2], min(175, arm.LOOK[3] + LOOK_HIGH_DS4), arm.LOOK[4]]
    print("[뚜껑확인] 상단 잘림(y1=%d) -> 손목 +%d도 올려 재관측 %s" % (o["box"][1], LOOK_HIGH_DS4, look_high))
    arm.move_pose(look_high)
    high_objs = detect_bridge.detect(settle=0.6, frames=4)
    u0 = (o["box"][0] + o["box"][2]) / 2.0
    cands = [h for h in high_objs if h["cls"] in ("bita500", "defective") and h["score"] >= MIN_SCORE
             and abs((h["box"][0] + h["box"][2]) / 2.0 - u0) <= 140.0]
    if not cands:
        print("[뚜껑확인] 재검출 실패 -> 기존 판정 유지 (%s)" % o["cls"])
        return o
    best = min(cands, key=lambda h: abs((h["box"][0] + h["box"][2]) / 2.0 - u0))
    old_cls = o["cls"]
    o["cls"] = best["cls"]
    o["score"] = best["score"]
    if best["cls"] == "defective":
        o["shape"] = "bita500"
    print("[뚜껑확인] %s -> %s (신뢰도 %.2f, box=%s, 좌표 (%.0f, %.0f) 유지)"
          % (old_cls, o["cls"], o["score"], best["box"], o["x"], o["y"]))
    return o


def side_of(cls):
    return "left" if cls == "defective" else "right"


def plan(objs):
    """집을 수 있는 물체만 골라 (물체, 이유) 목록과 첫 후보를 돌려준다."""
    rows, first = [], None
    objs = sorted(objs, key=lambda o: o["x"] if o.get("x") is not None else 1e9)
    for o in objs:
        why = None
        if o.get("skip"):
            why = o["skip"]
        elif o["cls"] in SKIP:
            why = "건너뜀 (--skip)"
        elif o["score"] < MIN_SCORE_CLS.get(o["cls"], MIN_SCORE):
            why = "신뢰도 낮음"
        elif o["x"] > MAX_X:
            why = "멂 (%.0f mm > %.0f, 로봇 쪽으로 당길 것)" % (o["x"], MAX_X)
        elif sum(1 for fc, fx, fy in FAILED
                 if fc == o["cls"] and abs(fx - o["x"]) < 25 and abs(fy - o["y"]) < 25) >= 2:
            why = "이 자리에서 두 번 실패"
        else:
            z, _, _ = grasp_of(o)
            for zz in (z, z + LIFT):
                p, err = arm.plan_xyz(o["x"], o["y"], zz)
                if p is None:
                    why = "팔이 닿지 않음 (%s)" % err
                    break
        rows.append((o, why))
        if why is None and first is None:
            first = o
    return rows, first


def log(row):
    d = os.path.join(HERE, "logs")
    if not os.path.isdir(d):
        os.makedirs(d)
    path = os.path.join(d, "sort_%s.csv" % datetime.date.today().strftime("%Y%m%d"))
    new = not os.path.exists(path)
    with open(path, "a") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "cls", "score", "x", "y", "side", "result", "note"])
        w.writerow(row)


DIAG = True                  # 2026-12-03: 집기마다 진단 기록 (logs/pick_diag_날짜.jsonl + 쥔 순간 사진 logs/diag/)
DIAG_DIR = os.path.join(HERE, "logs")   # sim 은 sim/logs 로 바꿔 끼운다


def diag_grasp_photo(tag):
    """arm.pick(on_grasp=...) 용: 쥔 직후(들어 올리기 전) 손목 카메라 사진을 저장하고 경로를 LAST_PICK 에 남긴다."""
    def _f():
        if not DIAG:
            return
        import cv2
        img, _ = detect_bridge.request_frame(timeout=1.0)
        if img is None:
            return
        d = os.path.join(DIAG_DIR, "diag")
        if not os.path.isdir(d):
            os.makedirs(d)
        p = os.path.join(d, "%s_%s.jpg" % (time.strftime("%Y%m%d_%H%M%S"), tag))
        cv2.imwrite(p, img)
        arm.LAST_PICK["photo"] = os.path.basename(p)
    return _f


def diag_log(o, side, z, grip, roll, rnd, ok, note, g_after=None, src="l2"):
    """집기 1회의 진단 기록. 실패 원인 구분용: 쥔 직후(g_close) / 수직 상승 뒤(g_lift_v) / 크레인 뒤(g_after) 그리퍼 각도."""
    if not DIAG:
        return
    try:
        _diag_write(o, side, z, grip, roll, rnd, ok, note, g_after, src)
    except Exception as e:            # 진단 기록 실패가 집기 동작을 막지 않게
        print("[진단] 기록 실패:", e)


def _diag_write(o, side, z, grip, roll, rnd, ok, note, g_after, src):
    import io
    import json
    d = DIAG_DIR
    if not os.path.isdir(d):
        os.makedirs(d)
    rec = dict(t=time.strftime("%H:%M:%S"), src=src, cls=o.get("cls"), eff=effective_cls(o),
               score=o.get("score"), x=o.get("x"), y=o.get("y"), box=o.get("box"),
               z=z, grip=grip, roll=roll, round=rnd, side=side, ok=ok, note=note,
               g_after=g_after, **arm.LAST_PICK)
    with io.open(os.path.join(d, "pick_diag_%s.jsonl" % datetime.date.today().strftime("%Y%m%d")), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def pick_and_place(o, slot):
    z, grip, rnd = grasp_of(o)
    roll = roll_of(o)
    gx, gy = o["x"], o["y"]
    cg = cup_grasp(o) if is_cup_grasp(o) else None
    if cg:
        gx, gy, z, grip, roll = cg
    if rnd:
        import math
        r = math.hypot(gx, gy) or 1.0
        gx, gy = gx + gx / r * ROUND_FWD, gy + gy / r * ROUND_FWD
    elif effective_cls(o) == "bita500" and BITA_FWD != 0.0:
        import math
        r = math.hypot(gx, gy) or 1.0
        gx, gy = gx + gx / r * BITA_FWD, gy + gy / r * BITA_FWD
    side = side_of(o["cls"])
    if not arm.pick(gx, gy, z_grasp=z, grip=grip, lift=approach_lift(o, z), round_obj=rnd, roll=roll,
                    on_grasp=diag_grasp_photo(o["cls"])):
        diag_log(o, side, z, grip, roll, rnd, False, "집기 이동 실패")
        return False, "집기 이동 실패"
    time.sleep(0.3)
    g = arm.read_servos()[5]
    if g is not None and g >= grip - EMPTY_MARGIN_CLS.get("cup" if is_cup_grasp(o) else o["cls"], EMPTY_MARGIN):
        arm.gripper(arm.GRIP_OPEN)
        diag_log(o, side, z, grip, roll, rnd, False, "빈손", g)
        return False, "빈손 (그리퍼 %d / 닫는 값 %d)" % (g, grip)
    diag_log(o, side, z, grip, roll, rnd, True, "들어 올림", g)
    dx, dy = DROP[side][slot % len(DROP[side])]
    drop_z = drop_height(z)
    drop_plan, _ = arm.plan_xyz(dx, dy, drop_z, roll)
    if drop_plan is None:
        return False, "놓을 자리 IK 실패"
    drop_s1 = drop_plan[0][0]
    # 3번 서보(팔꿈치) 처짐 원천 차단 크레인 이동 자세: s2=135, s3=0(스토퍼 고정), s4=55 -> Z≈252mm (병 바닥 ~19cm 공중)
    cur_s1 = arm._last[0]
    arm.move_pose([cur_s1, arm.CARRY_S2, 0, 55, 90])
    arm.move_pose([drop_s1, arm.CARRY_S2, 0, 55, 90])
    if not arm.move_xyz(dx, dy, drop_z, roll):
        return False, "놓을 자리 이동 실패"
    arm.gripper(arm.GRIP_OPEN)
    arm.move_pose([drop_s1, arm.CARRY_S2, 0, 55, 90])
    return True, "%s (%d,%d), 그리퍼 %s" % (side, dx, dy, g)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true", help="실제로 움직인다")
    ap.add_argument("--once", action="store_true", help="하나만 옮긴다")
    ap.add_argument("--max", type=int, default=12, help="최대 옮길 개수")
    ap.add_argument("--skip", nargs="*", default=[], help="건너뛸 클래스 (예: --skip eraser AA)")
    args = ap.parse_args()
    SKIP.update(args.skip)

    count = {"right": 0, "left": 0}
    done = 0
    if args.execute:
        arm.move_pose(arm.LOOK)
    while done < args.max:
        objs = detect_bridge.enrich(detect_bridge.detect())
        rows, o = plan(objs)
        print("\n[관측] 검출 %d개" % len(objs))
        for r, why in rows:
            pos = "(%.0f, %.0f)" % (r["x"], r["y"]) if r.get("x") is not None else "-"
            print("  %-9s %.2f %-12s %s" % (r["cls"], r["score"], pos,
                                           ("-> " + side_of(r["cls"])) if why is None else ("제외: " + why)))
        if o is None:
            print("집을 물체 없음 -> 끝")
            break
        if needs_top_check(o):
            if args.execute:
                o = verify_clipped_class(o)
            else:
                print("[뚜껑확인 예정] 상단 잘림(y1=%d) -> --execute 시 손목 +%d도 올려 정상/불량 재판정"
                      % (o["box"][1], LOOK_HIGH_DS4))
        side = side_of(o["cls"])
        eff = effective_cls(o)
        gz, gg, gr = grasp_of(o)
        cg = cup_grasp(o) if is_cup_grasp(o) else None
        if cg:
            print("[컵] 높이 %.0f, 테두리 반지름 %.0f -> 벽 (%.0f, %.0f) 높이 %.0f 를 집음" % (
                o["cup"]["h"], o["cup"]["r_top"], cg[0], cg[1], cg[2]))
        sh_note = (" (형상=%s)" % eff) if eff != o["cls"] else ""
        print("[잡기] 높이 %.0f mm, 닫기 %d, 폭 %s x 앞뒤 %s mm, 손목 %.0f%s%s" % (
            gz, gg, o.get("width_mm"), o.get("depth_mm"), roll_of(o), sh_note, ", 둥근 물체" if gr else ""))
        if o.get("axis_deg") is not None:
            print("[방향] 긴 방향 %.0f도 (로봇->물체 기준), 길쭉함 %.1f" % (o["axis_deg"], o["elong"]))
        print("[선택] %s %.2f (%.0f, %.0f) -> %s" % (o["cls"], o["score"], o["x"], o["y"],
                                                     "오른쪽(정상)" if side == "right" else "왼쪽(결함)"))
        if not args.execute:
            print("[계산만] 실제로 움직이려면 --execute")
            break
        t = time.strftime("%H:%M:%S")
        ok, note = pick_and_place(o, count[side])
        arm.move_pose(arm.LOOK)
        log([t, o["cls"], o["score"], o["x"], o["y"], side, "ok" if ok else "fail", note])
        print("[결과]", "완료" if ok else "실패", note)
        if ok:
            count[side] += 1
        else:
            FAILED.append((o["cls"], o["x"], o["y"]))
        done += 1
        if args.once:
            break


if __name__ == "__main__":
    main()
