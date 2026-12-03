# -*- coding: utf-8 -*-
"""DOFBOT 구동 래퍼 - 기구학(dofbot_kin) + 안전 검사 + Arm_Lib (제어 v3, 2026-12-01)

Arm_Lib 가 없는 PC 에서는 DRY-RUN 으로 동작해 명령만 출력한다.
"""
import json
import os
import time
import dofbot_kin as K

try:
    from Arm_Lib import Arm_Device
    _arm = Arm_Device()
    time.sleep(0.1)
except Exception as e:                      # PC, 또는 I2C 연결 실패
    _arm = None
    print("[dofbot_arm] DRY-RUN (Arm_Lib 없음):", e)

CALIB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "calib")
LOOK = [86, 126, 0, 1, 90]                  # 관측 자세 (서보 deg). calib/calib.json 이 있으면 그 값으로 덮어씀
try:                                        # H 를 찍은 자세와 항상 같게: 자세는 calib.json 에서만 읽는다
    with open(os.path.join(CALIB_DIR, "calib.json")) as _f:
        LOOK = [int(round(v)) for v in json.load(_f)["look_pose"][:5]]
except Exception as e:
    print("[dofbot_arm] calib.json 없음 -> 기본 LOOK 사용:", e)
GRIP_OPEN, GRIP_CLOSE = 30, 170             # 그리퍼: 허공에서 178 까지 닫힘. 30 mm 큐브는 131~137 에서 멈춤
MAX_SPEED = 30.0                            # deg/s
WORKSPACE = dict(x=(0, 350), y=(-260, 260), z=(5, 300))   # mm, 그리퍼 끝 기준
MARGIN = 3.0                                # 서보 한계 여유 (deg)
# 터치 테스트 및 11/28 파지 검증으로 구한 보정 (mm). 목표에 이만큼 더해서 IK 를 푼다.
# - 2026-11-21 (260,0,10) 터치: (+15.0, -, +8.0)
# - 2026-11-28 C2(218,0) 큐브(+17.4, 0, +8.7) · 비타500(+19.8, -1.5, +6.8) (dofbot_kin.S1_ZERO=85.0 적용 후)
CORR = (17.5, 0.0, 8.5)


def read_servos():
    """현재 서보 6개 각도를 읽는다 (읽기 실패한 값은 None)."""
    out = []
    for i in range(1, 7):
        v = None
        for _ in range(5):
            v = _arm.Arm_serial_servo_read(i) if _arm else None
            time.sleep(0.03)
            if v is not None:
                break
        out.append(v)
    return out


# 마지막으로 보낸 명령. 실제 각도로 시작해야 첫 이동의 속도 계산이 맞다.
_last = [90, 90, 90, 90, 90, GRIP_OPEN]
if _arm is not None:
    _now = read_servos()
    _last = [v if v is not None else d for v, d in zip(_now, _last)]
    if any(v is None for v in _now):
        print("[dofbot_arm] 일부 서보 읽기 실패 -> 해당 축은 기본값으로 가정:", _now)


def _send(s6, t_ms=None):
    """모든 모터 명령이 지나가는 유일한 출구."""
    global _last
    for i, v in enumerate(s6):
        if not (K.SERVO_MIN[i] <= v <= K.SERVO_MAX[i]):
            raise ValueError("서보 %d 범위 초과: %.1f" % (i + 1, v))
    dmax = max(abs(a - b) for a, b in zip(s6[:5], _last[:5]))
    t_ms = int(t_ms or max(500, dmax / MAX_SPEED * 1000))
    s6 = [int(round(v)) for v in s6]
    if _arm is None:
        print("  servo", s6, "time", t_ms, "ms")
    else:
        _arm.Arm_serial_servo_write6(s6[0], s6[1], s6[2], s6[3], s6[4], s6[5], t_ms)
        time.sleep(t_ms / 1000.0 + 0.1)
    _last = list(s6)


def move_pose(servo5, t_ms=None):
    """서보 각도 [s1..s5] 로 직접 이동 (그리퍼는 유지)."""
    _send(list(servo5) + [_last[5]], t_ms)


def plan_xyz(x, y, z, roll=0.0, pitch=None):
    """move_xyz 와 같은 검사를 하고 보낼 서보 각도 [s1..s5] 와 pitch 를 돌려준다 (움직이지 않음).
    pitch 를 주면 그 기울기로만 푼다 (수직 하강할 때 손목 기울기 고정용)."""
    for k, v in zip("xyz", (x, y, z)):
        lo, hi = WORKSPACE[k]
        if not (lo <= v <= hi):
            return None, "%s=%.0f 가 작업 영역 [%d, %d] 밖" % (k, v, lo, hi)
    cx, cy, cz = x + CORR[0], y + CORR[1], z + CORR[2]
    for p in ([pitch] if pitch is not None else range(180, 89, -5)):
        for elbow in (+1, -1):
            cand = K.ik(cx, cy, cz, p, elbow)
            if cand is not None and K.in_limits(cand, MARGIN):
                return (K.q_to_servo(cand + [roll]), p), None
    return None, "IK 해 없음: (%.0f, %.0f, %.0f)" % (x, y, z)


def move_xyz(x, y, z, roll=0.0):
    """베이스 좌표 (mm) 로 그리퍼 끝을 이동 (CORR 보정 포함). 갈 수 없으면 False."""
    plan, why = plan_xyz(x, y, z, roll)
    if plan is None:
        print("[거부]", why)
        return False
    _send(plan[0] + [_last[5]])
    return True


def gripper(angle):
    _send(_last[:5] + [angle], 600)


def move_vertical(x, y, z_from, z_to, pitch, steps=4, roll=0.0):
    """손목 기울기(pitch)를 고정하고 z 만 여러 단계로 바꿔 곧게 오르내린다."""
    for i in range(1, steps + 1):
        z = z_from + (z_to - z_from) * i / float(steps)
        plan, why = plan_xyz(x, y, z, roll, pitch)
        if plan is None:
            print("[거부] 수직 이동 중", why)
            return False
        _send(plan[0] + [_last[5]], 400)
    return True


FINAL_DROP = 30.0            # 마지막 이만큼은 손목 기울기를 고정하고 곧게 내려간다 (mm)
LIFT_VERTICAL = False        # 2026-12-03: 쥔 뒤 FINAL_DROP 만큼 손목 기울기 고정 수직 상승 후 크레인 자세 (False = 기존 동작)
LAST_PICK = {}               # 2026-12-03: 마지막 집기 진단값 (g_close=쥔 직후 그리퍼, g_lift_v=수직 상승 직후 그리퍼, pitch)


def read_gripper():
    """그리퍼(6번 서보) 각도만 빠르게 읽는다. PC(DRY-RUN)에서는 None."""
    if _arm is None:
        return None
    for _ in range(5):
        v = _arm.Arm_serial_servo_read(6)
        time.sleep(0.03)
        if v is not None:
            return v
    return None


def _after_grasp(x, y, z_grasp, pitch, roll, on_grasp):
    """쥔 직후 진단 기록 + (가능하면) 곧게 들어 올리기. 크레인 자세 이동은 호출한 쪽이 한다."""
    LAST_PICK["g_close"] = read_gripper()
    if on_grasp is not None:
        try:
            on_grasp()
        except Exception as e:
            print("[진단] on_grasp 오류:", e)
    if LIFT_VERTICAL and pitch is not None:
        if move_vertical(x, y, z_grasp, z_grasp + FINAL_DROP, pitch, steps=2, roll=roll):
            LAST_PICK["g_lift_v"] = read_gripper()
SIDE_BACK = 30.0             # 옆에서 접근할 때 물체 앞(로봇 쪽) 몇 mm 에서 내려가 밀고 들어갈지
SIDE_MAX_PITCH = 140         # 둥근 물체: 그리퍼가 이보다 눕혀지면(멀리 있으면) 위에서 누르지 않고 옆에서 접근


def move_line(p_from, p_to, z, pitch, steps=3, roll=0.0):
    """손목 기울기 고정, 높이 z 에서 수평으로 p_from -> p_to 직선 이동."""
    for i in range(1, steps + 1):
        t = i / float(steps)
        x = p_from[0] + (p_to[0] - p_from[0]) * t
        y = p_from[1] + (p_to[1] - p_from[1]) * t
        plan, why = plan_xyz(x, y, z, roll, pitch)
        if plan is None:
            print("[거부] 수평 이동 중", why)
            return False
        _send(plan[0] + [_last[5]], 400)
    return True


def pick_side(x, y, z_grasp, grip=GRIP_CLOSE, lift=60.0, roll=0.0, on_grasp=None):
    """둥근 물체용 옆 접근: 물체 앞 SIDE_BACK mm 지점에서 z_grasp 까지 곧게 내려간 뒤 수평으로 들어가 쥔다."""
    import math
    r = math.hypot(x, y) or 1.0
    bx, by = x - x / r * SIDE_BACK, y - y / r * SIDE_BACK
    pitch = None
    for p in range(SIDE_MAX_PITCH, 89, -5):
        if all(plan_xyz(px, py, pz, roll, p)[0] for px, py, pz in
               ((x, y, z_grasp), (bx, by, z_grasp), (bx, by, z_grasp + FINAL_DROP), (x, y, z_grasp + FINAL_DROP))):
            pitch = p
            break
    if pitch is None:
        return None
    if not move_xyz(bx, by, z_grasp + lift, roll):
        return False
    gripper(GRIP_OPEN)
    _send(plan_xyz(bx, by, z_grasp + FINAL_DROP, roll, pitch)[0][0] + [_last[5]])
    if not move_vertical(bx, by, z_grasp + FINAL_DROP, z_grasp, pitch, steps=3, roll=roll):
        return False
    if not move_line((bx, by), (x, y), z_grasp, pitch, steps=3, roll=roll):
        return False
    gripper(grip)
    LAST_PICK["pitch"] = pitch
    _after_grasp(x, y, z_grasp, pitch, roll, on_grasp)
    # 3번(팔꿈치) 서보 토크 한계/과열 처짐 방지: s3=0(기구 끝단 스토퍼)에 기대고 어깨(s2=135)로 들어올리는 크레인 자세(Z≈252mm)
    _send([_last[0], 135, 0, 55, _last[4], _last[5]], 900)
    return True


def pick(x, y, z_grasp=20.0, grip=GRIP_CLOSE, lift=60.0, round_obj=False, roll=0.0, on_grasp=None):
    """round_obj=True 이고 그리퍼가 SIDE_MAX_PITCH 보다 눕혀지는 거리면 옆 접근(pick_side)을 쓴다.
    roll: 손목 회전 (deg, 0 = 기본). 길쭉한 물체 방향 맞추기용
    on_grasp: 쥔 직후(들어 올리기 전) 부를 함수 (진단 사진 저장 등, 없으면 None)"""
    LAST_PICK.clear()
    if round_obj:
        low = plan_xyz(x, y, z_grasp, roll)[0]
        if low is not None and low[1] < SIDE_MAX_PITCH:
            res = pick_side(x, y, z_grasp, grip, lift, roll, on_grasp)
            if res is not None:
                return res
    # 잡는 높이와 그 위 FINAL_DROP 둘 다 같은 기울기로 풀리는 pitch (수직에 가까운 것부터)
    pitch = None
    for p in range(180, 89, -5):
        if plan_xyz(x, y, z_grasp, roll, p)[0] and plan_xyz(x, y, z_grasp + FINAL_DROP, roll, p)[0]:
            pitch = p
            break
    if not move_xyz(x, y, z_grasp + lift, roll):          # 위쪽 접근은 기존 방식
        return False
    gripper(GRIP_OPEN)
    if pitch is None:                                # 고정 기울기 해가 없으면 기존 방식
        if not move_xyz(x, y, z_grasp, roll):
            return False
    else:
        _send(plan_xyz(x, y, z_grasp + FINAL_DROP, roll, pitch)[0][0] + [_last[5]])
        if not move_vertical(x, y, z_grasp + FINAL_DROP, z_grasp, pitch, steps=3, roll=roll):
            return False
    gripper(grip)
    LAST_PICK["pitch"] = pitch
    _after_grasp(x, y, z_grasp, pitch, roll, on_grasp)
    # 3번(팔꿈치) 서보가 s3=60 에서 무게를 못 버티고 0도로 주저앉는 현상 원천 차단:
    # 처음부터 s3=0(기구 끝단 스토퍼)에 고정하고 어깨(s2=135)·손목(s4=55)으로 들어올린다 (Z≈252mm, 병 바닥 ~19cm 공중)
    _send([_last[0], 135, 0, 55, _last[4], _last[5]], 900)
    return True


def place(x, y, z=95.0):
    ok = move_xyz(x, y, z)
    if ok:
        gripper(GRIP_OPEN)
    move_pose(LOOK)
    return ok


if __name__ == "__main__":
    move_pose(LOOK)
    pick(170, -60, 18)
    place(45, -215)
