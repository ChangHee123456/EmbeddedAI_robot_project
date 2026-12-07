# -*- coding: utf-8 -*-
"""DOFBOT 구동 래퍼 - 기구학(dofbot_kin) + 안전 검사 + Arm_Lib (제어 v3, 2026-12-01)

Arm_Lib 가 없는 PC 에서는 DRY-RUN 으로 동작해 명령만 출력한다.
"""
import json
import os
import time
import dofbot_kin as K

try:
    import fcntl
except ImportError:                         # PC(Windows)
    fcntl = None


class _BusLock(object):
    """(2026-12-04) 프로그램 사이 I2C 잠금. 명령 하나가 I2C 두 번(시간, 각도)이라 그 사이에 다른 프로그램의
    서보 읽기가 끼면 보드가 명령을 조용히 버린다 (실물: 시험 스크립트 집게 닫기 2회 무시, 오류 출력 없음).
    제어 서버·시험 스크립트·웹 UI 읽기 모두 dofbot_arm 을 거치므로 여기서 파일 잠금을 잡는다."""
    PATH = "/tmp/dofbot_i2c.lock"

    def __enter__(self):
        self.f = None
        if fcntl is not None:
            try:
                self.f = open(self.PATH, "a")
                fcntl.flock(self.f, fcntl.LOCK_EX)
            except Exception as e:
                print("[dofbot_arm] I2C 잠금 실패 (잠금 없이 진행):", e)
                self.f = None
        return self

    def __exit__(self, *a):
        if self.f is not None:
            try:
                fcntl.flock(self.f, fcntl.LOCK_UN)
            finally:
                self.f.close()
        return False


_bus = _BusLock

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
            with _bus():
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
        with _bus():
            _arm.Arm_serial_servo_write6(s6[0], s6[1], s6[2], s6[3], s6[4], s6[5], t_ms)
            time.sleep(0.01)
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
SIDE_BACK = 30.0             # 옆에서 접근할 때 물체 앞(로봇 쪽) 몇 mm 에서 내려가 밀고 들어갈지
SIDE_MAX_PITCH = 140         # 둥근 물체: 그리퍼가 이보다 눕혀지면(멀리 있으면) 위에서 누르지 않고 옆에서 접근
LIFT_VERTICAL = False        # 2026-12-03: 쥔 뒤 FINAL_DROP 만큼 손목 기울기 고정 수직 상승 후 크레인 자세 (False = 기존 동작)
LIFT_UP = float(os.environ.get("LIFT_UP", "60"))   # 2026-12-04: 쥔 뒤 들어 올리는 높이 (mm, 한 번에 부드럽게). 0 = 바로 크레인 자세
LIFT_MS = int(os.environ.get("LIFT_MS", "1200"))   # 들기 시간 (어깨만 한 번에)
LIFT_MAX_DEG = 25.0
LAST_PICK = {}               # 2026-12-03: 마지막 집기 진단값 (g_close=쥔 직후 그리퍼, g_lift_v=수직 상승 직후 그리퍼, pitch)


def ensure_pose(s5, tol=6.0, joints=(1, 2), wait_s=4.0):
    """(2026-12-04) 운반 자세에 실제로 도착했는지 읽어 확인한다. 명령은 다시 보내지 않고 따라올 때까지 기다린다
    (실물 P4 병: 어깨가 무게 때문에 늦게 올라옴 61 -> 103 -> 135. 그 전에 밑판을 돌리면 병을 끌고 감).
    joints: 0부터 센 서보 번호 (1=어깨, 2=팔꿈치)."""
    if _arm is None:
        return True
    t0 = time.time()
    r = None
    while True:
        r = read_servos()
        bad = [i for i in joints if r[i] is not None and abs(r[i] - s5[i]) > tol]
        if not bad:
            if time.time() - t0 > 0.5:
                print("[도착확인] %.1f초 기다려 도착 %s" % (time.time() - t0, [r[i] for i in joints]))
            return True
        if time.time() - t0 > wait_s:
            print("[도착확인] %.0f초 안에 도착 못 함: 서보 %s 목표 %s / 읽음 %s"
                  % (wait_s, [i + 1 for i in bad], [s5[i] for i in bad], [r[i] for i in bad]))
            return False
        time.sleep(0.3)


def _check_grip(grip):
    """(2026-12-05) 집게 닫기 명령이 빠졌는지 확인 (실물: 보드->서보 통신에서 가끔 한 서보가 명령을 놓침).
    닫으라 했는데 아직 열린 값 근처면 한 번 다시 보낸다."""
    g = read_gripper()
    if g is not None and g < GRIP_OPEN + 15:
        print("[집게확인] 닫기 명령 후에도 %d (열림) -> 다시 보냄" % g)
        gripper(grip)


def move_pose_checked(s5, t_ms=None, tol=3.0):
    """(2026-12-05) 관측·옆 시선처럼 카메라 위치가 중요한 자세: 움직인 뒤 읽어서 어긋난 관절이 있으면 한 번 다시 보낸다.
    (실물: 관측 자세 복귀 때 손목만 명령을 놓쳐 66 에 머묾 -> 화면이 틀어지면 좌표가 전부 틀림)"""
    move_pose(s5, t_ms)
    if _arm is None:
        return True
    for attempt in range(2):
        r = read_servos()
        bad = [i for i in range(5) if r[i] is not None and abs(r[i] - s5[i]) > tol]
        if not bad:
            return True
        print("[자세확인] 서보 %s 목표 %s / 읽음 %s -> %s" % ([i + 1 for i in bad], [s5[i] for i in bad],
              [r[i] for i in bad], "다시 보냄" if attempt == 0 else "실패"))
        if attempt == 0:
            _send(list(s5[:5]) + [_last[5]], 800)
    return False


def read_gripper():
    """그리퍼(6번 서보) 각도만 빠르게 읽는다. PC(DRY-RUN)에서는 None."""
    if _arm is None:
        return None
    for _ in range(5):
        with _bus():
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
    if LIFT_UP > 0:
        _lift_up(x, y, z_grasp, pitch, roll)
        LAST_PICK["g_lift_v"] = read_gripper()


def _lift_up(x, y, z_grasp, pitch, roll):
    """(2026-12-05) 쥔 뒤 어깨(2번)만 올려 LIFT_UP mm 들어 올린다. 어깨만 돌리면 집게 끝이 거의 수직으로 오른다
    (P4 병 쥔 자세: 어깨 +15도 = 높이 +63mm, 앞뒤 +2mm). 여러 관절을 함께 보내면 가벼운 손목이 먼저 움직이고
    병 무게를 받는 어깨·팔꿈치가 늦게 따라와, 그 사이 집게 끝이 내려가 병을 내려침 (실물 P4, 손목 -10도 = -18mm)."""
    s = list(_last)
    z0 = K.fk(K.servo_to_q(s[:5]))[2]
    deg = None
    for d in range(1, int(LIFT_MAX_DEG) + 1):
        t = list(s[:5])
        t[1] = s[1] + d
        if t[1] > K.SERVO_MAX[1] - MARGIN:
            break
        if K.fk(K.servo_to_q(t))[2] - z0 >= LIFT_UP:
            deg = d
            break
        deg = d
    if not deg:
        print("[들기] 어깨를 더 못 올림 -> 바로 크레인 자세")
        return False
    s[1] += deg
    _send(s, LIFT_MS)
    return True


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


CARRY_SPEED = 30.0          # 병을 든 채 어깨를 올리는 속도 상한 (도/초)
CARRY_S2 = int(os.environ.get("CARRY_S2", "135"))   # 운반 자세 어깨. 12/5 125 로 낮췄다가 실물에서 어깨가 힘이 빠져 병을 끌고 감 -> 135 로 되돌림


def _to_carry():
    """(2026-12-05) 운반(크레인) 자세 [s1, CARRY_S2, 0, 55] 로 두 단계 이동.
    한 번에 보내면 병 무게로 어깨가 68~70 에서 멈춘 채 팔꿈치만 먼저 펴져 집게 끝이 100 -> 38mm 로 떨어지며
    병이 바닥을 침 (실물 P4 기록). 1) 어깨만 135 (끝이 계속 오름) -> 도착까지 기다림 2) 팔꿈치·손목.
    계산: 2단계는 어느 관절이 먼저 가도 끝 높이 183mm 이상 (P1~P6)."""
    s1 = [_last[0], CARRY_S2, _last[2], _last[3], _last[4]]
    t1 = max(1200, int(abs(CARRY_S2 - _last[1]) / CARRY_SPEED * 1000))   # 12/5: 60도를 1.2초(50도/초)에 올려 힘이 빠짐 -> 30도/초 이하
    _send(s1 + [_last[5]], t1)
    if not ensure_pose(s1, joints=(1,)):
        print("[운반] 어깨가 안 올라옴 -> 어깨 명령 다시 보냄")      # (12/5 실물: 먼 병에서 어깨 56 에 머묾)
        _send(s1 + [_last[5]], t1)
        if not ensure_pose(s1, joints=(1,), wait_s=3.0):
            print("[운반] 어깨가 끝내 안 올라옴 -> 팔꿈치를 펴지 않고 멈춤 (펴면 집게 끝이 떨어져 물체가 바닥을 침)")
            LAST_PICK["carry_ok"] = False
            return False
    _send([_last[0], CARRY_S2, 0, 55, _last[4], _last[5]], 900)
    LAST_PICK["carry_ok"] = True
    return True


APPROACH_SPEED = float(os.environ.get("APPROACH_SPEED", "25"))   # 12/7: 잡으러 갈 때 관절 속도 상한 (도/초). 예전 30. 20 은 집기당 +1.3초(6개 +8초) 라 25 (+0.5초)
DESCENT_STEP_MM = 15.0       # 잡는 기울기 고정 하강 한 단계 높이 (mm, 한 단계 400ms)


def _send_slow(s6):
    """잡으러 가는 이동: APPROACH_SPEED 로 천천히 (최소 0.7초)."""
    dmax = max(abs(a - b) for a, b in zip(s6[:5], _last[:5]))
    _send(s6, max(700, int(dmax / APPROACH_SPEED * 1000)))


def _move_xyz_slow(x, y, z, roll=0.0, pitch=None):
    plan, why = plan_xyz(x, y, z, roll, pitch)
    if plan is None:
        print("[거부]", why)
        return False
    _send_slow(plan[0] + [_last[5]])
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
    if not _move_xyz_slow(bx, by, z_grasp + lift, roll):
        return False
    gripper(GRIP_OPEN)
    _send_slow(plan_xyz(bx, by, z_grasp + FINAL_DROP, roll, pitch)[0][0] + [_last[5]])
    if not move_vertical(bx, by, z_grasp + FINAL_DROP, z_grasp, pitch, steps=3, roll=roll):
        return False
    if not move_line((bx, by), (x, y), z_grasp, pitch, steps=3, roll=roll):
        return False
    gripper(grip)
    _check_grip(grip)
    LAST_PICK["pitch"] = pitch
    _after_grasp(x, y, z_grasp, pitch, roll, on_grasp)
    # 3번(팔꿈치) 서보 토크 한계/과열 처짐 방지: s3=0(기구 끝단 스토퍼)에 기대고 어깨(s2=135)로 들어올리는 크레인 자세(Z≈252mm)
    _to_carry()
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
    if pitch is None:                                # 고정 기울기 해가 없으면 기존 방식
        if not _move_xyz_slow(x, y, z_grasp + lift, roll):
            return False
        gripper(GRIP_OPEN)
        if not _move_xyz_slow(x, y, z_grasp, roll):
            return False
    else:
        # 12/7: 잡는 기울기(pitch)를 그대로 쓸 수 있는 가장 높은 곳(최대 lift)부터 곧게 내려간다.
        # 그보다 높게 들어야 할 때(병)만 먼저 위로 갔다가 그 점으로 내려온다 (예전: 늘 z+105 로 갔다가 손목을 바꾸며 한 번에 내리꽂음)
        top = FINAL_DROP
        for h in range(int(lift), int(FINAL_DROP), -5):
            if plan_xyz(x, y, z_grasp + h, roll, pitch)[0]:
                top = float(h)
                break
        if lift > top + 1:
            # 높이 들어야 하는 물체(병): 고정 기울기 구간이 병 윗부분 아래에서 시작돼 기울어진 집게가 병에 걸림
            # (12/7 실물 P6: 손목 34 명령에 6 에서 막힘 -> 빈손) -> 예전처럼 위에서 FINAL_DROP(30mm) 위까지 바로 내려옴
            top = FINAL_DROP
            if not _move_xyz_slow(x, y, z_grasp + lift, roll):
                return False
            gripper(GRIP_OPEN)
            _send_slow(plan_xyz(x, y, z_grasp + top, roll, pitch)[0][0] + [_last[5]])
        else:
            top = float(lift)
            _send_slow(plan_xyz(x, y, z_grasp + top, roll, pitch)[0][0] + [_last[5]])
            gripper(GRIP_OPEN)
        steps = max(3, int(round(top / DESCENT_STEP_MM)))
        for i in range(1, steps + 1):          # 12/7: 단계마다 관절 움직임에 맞춘 시간 (고정 400ms 는 손목이 못 따라옴)
            zz = z_grasp + top + (0.0 - top) * i / float(steps)
            plan, why = plan_xyz(x, y, zz, roll, pitch)
            if plan is None:
                print("[거부] 수직 이동 중", why)
                return False
            s6 = plan[0] + [_last[5]]
            dmax = max(abs(a - b) for a, b in zip(s6[:5], _last[:5]))
            _send(s6, max(400, int(dmax / APPROACH_SPEED * 1000)))
    # 12/7: 집게를 닫기 전에 어깨·팔꿈치·손목이 잡는 자세에 왔는지 확인 (실물 P6 병: 손목 45 명령 0.5초 뒤 31 -> 허공을 쥠)
    LAST_PICK["arrived"] = ensure_pose(_last[:5], tol=4.0, joints=(1, 2, 3), wait_s=1.5)
    gripper(grip)
    _check_grip(grip)
    LAST_PICK["pitch"] = pitch
    _after_grasp(x, y, z_grasp, pitch, roll, on_grasp)
    # 3번(팔꿈치) 서보가 s3=60 에서 무게를 못 버티고 0도로 주저앉는 현상 원천 차단:
    # 처음부터 s3=0(기구 끝단 스토퍼)에 고정하고 어깨(s2=135)·손목(s4=55)으로 들어올린다 (Z≈252mm, 병 바닥 ~19cm 공중)
    _to_carry()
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
