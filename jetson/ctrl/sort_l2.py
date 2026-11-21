# -*- coding: utf-8 -*-
"""L2 분류 루프: 관측 -> 인식(v2c) -> 이동 -> 파지 -> 분류 (정상 = 로봇 오른쪽, defective = 로봇 왼쪽)

상자는 없고 바닥의 정해진 자리에 내려놓는다. 좌우는 로봇이 바라보는 방향 기준.
기본은 계산만 한다 (모터 안 움직임). --execute 를 붙여야 움직인다.

    python3 sort_l2.py                 # 지금 보이는 물체와 계획만 출력
    python3 sort_l2.py --execute --once     # 하나만 옮기고 끝
    python3 sort_l2.py --execute            # 더 집을 게 없을 때까지 반복 (최대 --max 개)
결과 기록: logs/sort_YYYYmmdd.csv
"""
import argparse
import csv
import datetime
import os
import time

import dofbot_arm as arm
import detect_bridge

HERE = os.path.dirname(os.path.abspath(__file__))

# 물체별 잡는 높이 (그리퍼 끝 z, mm) 와 그리퍼 닫는 각도. 실제로 집어 보며 고칠 것
GRASP = {            # cls: (z, grip)
    "square": (15, 170),     # 노랑 큐브 30 mm: 2026-11-21 (252,14) 에서 성공 (z 15, 135)
    "AA": (8, 170),
    "eraser": (12, 170),
    "ball": (18, 170),
    "cup": (25, 120),        # 종이컵: 너무 세게 쥐면 찌그러짐
    "bita500": (45, 170),
    "defective": (15, 170),  # 결함품은 모양이 제각각 -> 기본값
}
TALL_PX = 250                # 화면에서 상자 높이가 이보다 크면 키 큰 물체 -> 높게 잡는다. 관측 자세 [86,126] 기준 (큐브 약 170 px)
TALL_Z = 40.0
LIFT = 65.0                  # 잡은 뒤 들어 올리는 높이 (z_grasp + LIFT)

# 내려놓는 자리 (mm). 정상 = 오른쪽(y<0), 결함 = 왼쪽(y>0). 겹치지 않게 차례로 쓴다
# 한쪽 8자리, 서로 4 cm 이상 떨어짐. 바깥 줄(4) 먼저, 그다음 안쪽 줄(4). 모두 높이 15~110 mm 에서 IK 확인
_SLOTS = [(45, 215), (85, 200), (5, 220), (120, 180), (40, 175), (80, 160), (0, 180), (115, 140)]
DROP = {
    "left": list(_SLOTS),
    "right": [(x, -y) for x, y in _SLOTS],
}
DROP_ABOVE = 5.0             # 놓는 높이 = 잡은 높이 + 이 값 (물체 바닥이 바닥 바로 위에 오게. 키 큰 물체가 바닥을 누르지 않게)
CARRY_Z = 90.0               # 옮길 때 높이 (잡은 높이 + 45 보다 낮으면 그쪽을 씀)
MIN_SCORE = 0.5
MAX_X = 290.0                # 이보다 멀면 팔이 거의 수평으로 뻗어 옆에서 밀게 됨 -> 집지 않음
EMPTY_MARGIN = 2             # 들어 올린 뒤 그리퍼가 (닫는 값 - 이 값) 이상 닫혔으면 빈손.
                             # 실측 2026-11-21: 170 명령 시 빈손 169 (여러 번), AA 잡음 164, 찌그러진 컵 164
EMPTY_MARGIN_CLS = {"cup": -999}   # 물체별로 다르게 할 때 {cls: margin}. 컵은 벽만 집어 판정 불가 -> 끔
FAILED = []                  # 실패한 자리 [(x, y)]: 같은 자리 두 번 실패하면 건너뜀
SKIP = set()                 # --skip 으로 채움


ROUND_CLS = ("ball", "defective")   # 공처럼 둥글 수 있는 클래스 (찌그러진 탁구공은 defective 로 나옴)
ROUND_W = (25.0, 55.0)              # 둥근 물체로 볼 실제 폭 범위 (mm). 탁구공 40 mm
# 둥근 물체는 화면 속 가운데가 실제 중심보다 로봇 쪽으로 보인다 -> 로봇에서 먼 쪽으로 이만큼 옮겨 잡는다.
# 2026-11-21 현장 관찰: 공을 중앙이 아닌 앞쪽(로봇 쪽)에서 잡으려다 실패. 시험하며 조정할 것
ROUND_FWD = 15.0


def is_round(o):
    """상자가 거의 정사각형이고 실제 폭이 공 크기면 둥근 물체로 본다 (클래스가 틀려도 크기로 판단)."""
    x1, y1, x2, y2 = o["box"]
    w, h = float(x2 - x1), float(y2 - y1)
    wmm = o.get("width_mm")
    return (o["cls"] in ROUND_CLS and wmm is not None and ROUND_W[0] <= wmm <= ROUND_W[1]
            and 0.75 <= w / max(h, 1.0) <= 1.33 and h <= TALL_PX)


def grasp_of(o):
    """(잡는 높이 z, 닫는 값, 둥근 물체 여부). 둥근 물체는 실제 폭의 절반 = 공 가운데 높이를 잡는다."""
    z, grip = GRASP.get(o["cls"], GRASP["defective"])
    rnd = is_round(o)
    if rnd:
        z = max(10.0, min(30.0, o["width_mm"] / 2.0))
    elif o["box"][3] - o["box"][1] > TALL_PX:
        z = max(z, TALL_Z)
    return z, grip, rnd


ELONG_CLS = ("AA", "eraser", "defective", "bita500")   # 누워 있으면 길쭉할 수 있는 클래스
ELONG_RATIO = 1.5            # 한 방향이 다른 방향보다 이만큼 길면 길쭉한 물체
# 손목 회전 0 일 때 손가락이 닫히는 방향: "lateral" = 로봇에서 본 좌우 (가정, 시험으로 확인할 것).
# 반대로 확인되면 "radial" 로 바꾸면 회전 판단이 뒤집힌다.
FINGER_CLOSE = "lateral"


ROLL_SIGN = 1.0              # 손목 서보 회전 방향 (시험에서 반대로 돌면 -1.0)
AXIS_ELONG = 1.4             # 사진에서 구한 긴 변/짧은 변 비율이 이 이상이면 방향을 맞춘다


def _norm90(a):
    a = a % 180.0
    return a - 180.0 if a > 90.0 else a


def roll_of(o):
    """길쭉한 물체의 긴 방향에 맞춰 손목 회전 (deg). 손가락이 짧은 쪽(두께)을 쥐게 한다.
    1순위: 원본 사진으로 구한 실제 방향 (axis_deg, 대각선 포함, detect_bridge.enrich)
    2순위: 상자 모양 (가로/세로만)"""
    if o["cls"] not in ELONG_CLS or is_round(o) or o["box"][3] - o["box"][1] > TALL_PX:
        return 0.0
    if o.get("axis_deg") is not None and (o.get("elong") or 0) >= AXIS_ELONG:
        th = o["axis_deg"]               # 긴 방향과 '로봇->물체' 방향 사이 각
        # 손가락 닫히는 방향이 긴 방향에 수직이 되도록: lateral(로봇->물체 + 90) 기준이면 roll = th
        r = th if FINGER_CLOSE == "lateral" else th + 90.0
        return round(ROLL_SIGN * _norm90(r), 1)
    w, d = o.get("width_mm"), o.get("depth_mm")
    if not w or not d:
        return 0.0
    if w > ELONG_RATIO * d:
        long_axis = "lateral"        # 좌우로 길게 누움
    elif d > ELONG_RATIO * w:
        long_axis = "radial"         # 앞뒤로 길게 누움
    else:
        return 0.0
    # 손가락이 긴 방향과 같은 방향으로 닫히면 길이를 쥐게 됨 -> 90 도 돌린다
    return 90.0 if long_axis == FINGER_CLOSE else 0.0


CUP_BELOW_RIM = 15.0         # 컵 테두리에서 이만큼 아래 벽을 집는다 (mm)
CUP_GRIP = 160               # 벽 한 겹만 집으므로 거의 다 닫힘 -> 빈손 판정은 하지 않음


def cup_grasp(o):
    """종이컵 전용: 컵이 그리퍼보다 넓으므로 몸통 대신 로봇 쪽 벽을 손가락 하나는 안, 하나는 밖으로 집는다.
    (gx, gy, z, grip, roll) 또는 None (사진으로 컵 모양을 못 구했을 때)"""
    import math
    g = o.get("cup")
    if not g:
        return None
    cx, cy = g["rim_center"]
    r = math.hypot(cx, cy) or 1.0
    wx, wy = cx - cx / r * g["r_top"], cy - cy / r * g["r_top"]     # 로봇 쪽 벽
    z = max(25.0, g["h"] - CUP_BELOW_RIM)
    roll = 90.0 if FINGER_CLOSE == "lateral" else 0.0               # 손가락이 벽을 가로질러(앞뒤로) 닫히게
    return wx, wy, z, CUP_GRIP, ROLL_SIGN * roll


def side_of(cls):
    return "left" if cls == "defective" else "right"


def plan(objs):
    """집을 수 있는 물체만 골라 (물체, 이유) 목록과 첫 후보를 돌려준다."""
    rows, first = [], None
    objs = sorted(objs, key=lambda o: o["x"] if o.get("x") is not None else 1e9)   # 가까운 것부터
    for o in objs:
        why = None
        if o.get("skip"):
            why = o["skip"]
        elif o["cls"] in SKIP:
            why = "건너뜀 (--skip)"
        elif o["score"] < MIN_SCORE:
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


def pick_and_place(o, slot):
    z, grip, rnd = grasp_of(o)
    roll = roll_of(o)
    gx, gy = o["x"], o["y"]
    cg = cup_grasp(o) if o["cls"] == "cup" else None
    if cg:
        gx, gy, z, grip, roll = cg
    if rnd:
        import math
        r = math.hypot(gx, gy) or 1.0
        gx, gy = gx + gx / r * ROUND_FWD, gy + gy / r * ROUND_FWD
    if not arm.pick(gx, gy, z_grasp=z, grip=grip, lift=LIFT, round_obj=rnd, roll=roll):
        return False, "집기 이동 실패"
    time.sleep(0.3)
    g = arm.read_servos()[5]
    if g is not None and g >= grip - EMPTY_MARGIN_CLS.get(o["cls"], EMPTY_MARGIN):
        arm.gripper(arm.GRIP_OPEN)
        return False, "빈손 (그리퍼 %d / 닫는 값 %d)" % (g, grip)
    side = side_of(o["cls"])
    dx, dy = DROP[side][slot % len(DROP[side])]
    drop_z = z + DROP_ABOVE
    carry_z = max(CARRY_Z, z + 45.0)
    for zz in (carry_z, drop_z):
        if not arm.move_xyz(dx, dy, zz, roll):
            return False, "놓을 자리 이동 실패"
    arm.gripper(arm.GRIP_OPEN)
    arm.move_xyz(dx, dy, CARRY_Z)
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
        side = side_of(o["cls"])
        gz, gg, gr = grasp_of(o)
        cg = cup_grasp(o) if o["cls"] == "cup" else None
        if cg:
            print("[컵] 높이 %.0f, 테두리 반지름 %.0f -> 벽 (%.0f, %.0f) 높이 %.0f 를 집음" % (
                o["cup"]["h"], o["cup"]["r_top"], cg[0], cg[1], cg[2]))
        print("[잡기] 높이 %.0f mm, 닫기 %d, 폭 %s x 앞뒤 %s mm, 손목 %.0f%s" % (
            gz, gg, o.get("width_mm"), o.get("depth_mm"), roll_of(o), ", 둥근 물체" if gr else ""))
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
