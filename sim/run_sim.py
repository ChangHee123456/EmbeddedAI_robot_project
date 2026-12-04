# -*- coding: utf-8 -*-
"""L2 분류 루프(vlm_control_v3/sort_l2.py)를 고치지 않고 MuJoCo 에서 그대로 돌린다. PC 전용, 로봇·Jetson 불필요.

    python sim/run_sim.py --view                       # 3D 창으로 보면서 한 번 실행
    python sim/run_sim.py --scene cube --view          # 큐브 하나만
    python sim/run_sim.py --trials 10 --jitter 10      # 위치를 흔들어 10번 반복 -> 클래스별 성공률

바꿔 끼우는 것 (전부 이 프로세스 메모리 안에서만, 파일은 안 바뀜):
    Arm_Lib            -> sim_core.SimArm   (서보 명령 -> MuJoCo 관절 목표)
    dofbot_arm.time    -> SimTime           (sleep 동안 물리 진행)
    detect_bridge.read_dets / enrich -> SimVision (실물 H·CAM 으로 만든 완벽한 검출 상자)
    sort_l2.log        -> sim/logs/ 에 기록  (vlm_control_v3/logs 는 건드리지 않음)
"""
import argparse
import csv
import datetime
import json
import os
import subprocess
import sys
import types
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
CTRL = os.path.join(REPO, "vlm_control_v3")   # --ctrl 로 바꿀 수 있음
LOGS = os.path.join(HERE, "logs")
# sim 팔 터치 테스트 (2026-11-26, x 180~290 / y -80~80 / z 15~90 의 36점): 앞뒤 평균 -2.9, 높이 평균 -7.3 mm
SIM_CORR = (3.0, 0.0, 7.0)


def run_language(command, vision, detect_bridge, sort_l2, arm):
    from planner import make_plan

    def observe():
        detections = detect_bridge.enrich(detect_bridge.detect())
        return {vision.last[tuple(obj["box"])]: obj for obj, reason in sort_l2.plan(detections)[0]
                if reason is None and tuple(obj["box"]) in vision.last}

    arm.move_pose(arm.LOOK)
    scene = observe()
    names = list(scene)
    objects = [dict(obj, id=index, reachable=True,
                    pos_hint="왼쪽" if obj["y"] > 20 else "오른쪽" if obj["y"] < -20 else "가운데")
               for index, obj in enumerate(scene.values())]
    plan, errors, _ = make_plan(command, objects, provider="local")
    print("[VLA 계획] " + json.dumps(plan, ensure_ascii=False))
    if errors or plan["status"] != "ok":
        if errors:
            print("[검증 오류] " + "; ".join(errors))
        return {}

    targets = {names[step["object_id"]]: step["box"] for step in plan["steps"]}
    slots = Counter()
    original_side_of = sort_l2.side_of
    try:
        for name, box in targets.items():
            obj = observe().get(name)
            if obj is None or not sort_l2.DROP[box]:
                print(f"[실행 중단] {name}: 대상 또는 배치 위치를 확인할 수 없음")
                break
            sort_l2.side_of = lambda _cls: box
            ok, note = sort_l2.pick_and_place(obj, slots[box])
            print(f"[VLA 실행] {name} → {box}: {note}")
            arm.move_pose(arm.LOOK)
            if not ok:
                break
            slots[box] += 1
    finally:
        sort_l2.side_of = original_side_of
    return targets

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def run_once(args):
    global CTRL
    if args.ctrl:
        CTRL = os.path.abspath(os.path.join(REPO, args.ctrl))
    print("[sim] 제어 코드: %s" % CTRL)
    sys.path.insert(0, HERE)
    import sim_core
    sys.path.insert(0, CTRL)
    import dofbot_kin
    sim_core.S1_ZERO = float(getattr(dofbot_kin, "S1_ZERO", 90.0))   # sim 팔의 정면 각도 = 그 코드가 믿는 실물 정면 각도

    with open(os.path.join(CTRL, "calib", "calib.json")) as f:
        look = json.load(f)["look_pose"][:5]
    sim = sim_core.Sim(args.scene, args.jitter, args.seed, look=look, view=args.view, speed=args.speed,
                        servo_err=args.servo_err)
    st = sim_core.SimTime(sim)

    # 1) Arm_Lib 자리에 가상 장치. dofbot_arm 이 import 될 때 이걸 가져간다
    fake = types.ModuleType("Arm_Lib")
    fake.Arm_Device = lambda: sim_core.SimArm(sim)
    sys.modules["Arm_Lib"] = fake

    import dofbot_arm as arm
    import detect_bridge
    import sort_l2
    arm.time = st
    # CORR = 터치 테스트로 구한 팔 보정값. 실물 값(15,0,8)은 실물 팔 것이므로 sim 에는 sim 팔 터치 테스트 값을 쓴다
    arm.CORR = {"zero": (0.0, 0.0, 0.0), "sim": SIM_CORR, "real": arm.CORR}[args.corr]

    # 2) 비전: 실물 보정(H, CAM)으로 만든 완벽한 검출 상자
    vis = sim_core.SimVision(sim, detect_bridge.load_H(), detect_bridge.CAM, px_noise=args.px_noise, seed=args.seed,
                             visible_only=args.visible_boxes)
    if args.bottle_fit:                       # 2026-12-03: 세운 병 위치 맞추기 켜기 (detect_bridge.BOTTLE_FIT 이 있는 버전만)
        detect_bridge.BOTTLE_FIT = True
    detect_bridge.time = st
    detect_bridge.read_dets = lambda after=0.0, timeout=3.0: vis.dets()
    detect_bridge.enrich = lambda objs, H=None: vis.enrich(objs)
    if args.topcut_foot:
        # 개선안 시험: 상자 위끝(먼 쪽)이 화면 밖에서 잘리면 상자 가운데 대신 foot_xy(아래끝 바닥 접점 + 반지름)를 위치로 쓴다
        # (sim/eval_position.py: 잘린 비타500 18~89 mm -> 5~10 mm). detect_bridge.py 는 안 바꾸고 결과만 고쳐 쓴다
        _detect = detect_bridge.detect

        def detect_topcut(*a, **k):
            objs = _detect(*a, **k)
            for o in objs:
                if o["box"][1] <= 2 and o.get("foot_xy") and o.get("x") is not None:
                    o["x"], o["y"] = o["foot_xy"]
                    o["note"] = "위끝 잘림 -> 바닥 접점"
            return objs
        detect_bridge.detect = detect_topcut

    if args.preshape is not None:
        # 개선안 시험: 내려가기 전에 그리퍼를 최대(30)로 벌리지 않고 '손가락이 닫히는 방향 물체 폭 + 여유'까지만 벌린다.
        # 그리퍼가 기울어진 채(pitch 135) 손목을 돌리면 벌린 손가락이 아래로 처져 바닥/컵 테두리에 먼저 닿기 때문
        # (sim/debug_pick.py: 지우개 손목 -37 에서 패드가 바닥에 닿아 z 20 에서 멈춤, 컵은 두 패드 높이 차 44 mm)
        grip_w = {"square": 30, "defective": 30, "AA": 14, "eraser": 22, "ball": 40, "bita500": 34, "cup": 2}
        _pp = sort_l2.pick_and_place
        _open0 = arm.GRIP_OPEN

        def pick_and_place_pre(o, slot):
            w = grip_w.get(o["cls"], 40) + args.preshape
            arm.GRIP_OPEN = int(round(sim_core.grip_width_to_servo(min(w, 2 * sim_core.FINGER_OPEN))))
            try:
                return _pp(o, slot)
            finally:
                arm.GRIP_OPEN = _open0
        sort_l2.pick_and_place = pick_and_place_pre

    if args.no_roll:
        # 개선안 시험: 길쭉한 물체도 손목을 돌리지 않는다. 그리퍼가 45도 기울어 있으면 손목을 돌릴 때 두 패드 높이가
        # (벌림 x sin45 x sin손목각) 만큼 어긋나, 낮은 물체(지우개 12 mm)는 한쪽 패드가 위로 지나감
        sort_l2.roll_of = lambda o: 0.0

    # 3) 기록은 sim/logs 로
    if not os.path.isdir(LOGS):
        os.makedirs(LOGS)

    def log(row):
        path = os.path.join(LOGS, "sim_sort_%s.csv" % datetime.date.today().strftime("%Y%m%d"))
        new = not os.path.exists(path)
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time", "cls", "score", "x", "y", "side", "result", "note", "scene", "seed"])
            w.writerow(list(row) + [args.scene, args.seed])
    sort_l2.log = log
    if hasattr(sort_l2, "DIAG_DIR"):          # 2026-12-03: 집기 진단 기록(pick_diag_*.jsonl)도 sim/logs 로
        sort_l2.DIAG_DIR = LOGS
    sort_l2.time = st
    # 놓는 자리 목록은 실물 CORR 기준으로 확인된 것 -> sim 팔이 닿지 않는 자리는 뺀다 (뺀 것은 출력)
    for side, slots in sort_l2.DROP.items():
        keep = [s for s in slots if all(arm.plan_xyz(s[0], s[1], z)[0] for z in (15, 60, 110))]
        if len(keep) < len(slots):
            print("[sim] %s 놓는 자리 중 sim 팔이 닿지 않아 뺌: %s" % (side, [s for s in slots if s not in keep]))
        sort_l2.DROP[side] = keep
    if args.roll_sign is not None:
        sort_l2.ROLL_SIGN = args.roll_sign   # 코드에도 '시험으로 확인할 것'으로 남은 값. sim(강의 모델)에서는 -1 이 맞음

    # 4) 실행: 실물과 같은 sort_l2.main (sim 이라 --execute 를 붙여도 실물 모터는 없다)
    targets = None
    if args.command:
        targets = run_language(args.command, vis, detect_bridge, sort_l2, arm)
    else:
        sys.argv = ["sort_l2.py", "--execute", "--max", str(args.max)] + (["--once"] if args.once else [])
        sort_l2.main()
    sim.step(1.0)                              # 놓은 물체가 멈출 때까지

    rows = sim_core.judge(sim, targets)
    ok = sum(r["result"] == "성공" for r in rows)
    print("\n[sim 판정] %d / %d 성공 (scene=%s, seed=%s, jitter=%s)" % (ok, len(rows), args.scene, args.seed, args.jitter))
    for r in rows:
        print("  %-10s 시작 %-11s -> 끝 %-16s %s" % (r["cls"], r["start"], r["end"], r["result"]))
    print("RESULT " + json.dumps(rows, ensure_ascii=False))

    if sim.viewer is not None:
        print("\n3D 창을 닫으면 끝납니다.")
        while sim.viewer.is_running():
            sim.viewer.sync()
            sim_core._rt.sleep(0.05)


def run_trials(args):
    by_cls = defaultdict(Counter)
    for i in range(args.trials):
        cmd = [sys.executable, os.path.abspath(__file__), "--scene", args.scene, "--seed", str(args.seed + i),
               "--jitter", str(args.jitter), "--max", str(args.max), "--corr", args.corr,
               "--px-noise", str(args.px_noise)] + (["--ctrl", args.ctrl] if args.ctrl else []) + (["--roll-sign", str(args.roll_sign)] if args.roll_sign else [])             + (["--topcut-foot"] if args.topcut_foot else [])             + (["--preshape", str(args.preshape)] if args.preshape is not None else [])             + (["--no-roll"] if args.no_roll else []) + (["--visible-boxes"] if args.visible_boxes else []) + (["--bottle-fit"] if args.bottle_fit else []) + (["--servo-err", str(args.servo_err)] if args.servo_err else [])
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        line = [l for l in p.stdout.splitlines() if l.startswith("RESULT ")]
        if not line:
            print("[trial %d] 실패:\n%s" % (i, (p.stderr or p.stdout)[-1500:]))
            continue
        rows = json.loads(line[-1][7:])
        for r in rows:
            by_cls[r["cls"]][r["result"]] += 1
        print("[trial %d] %d/%d 성공" % (i, sum(r["result"] == "성공" for r in rows), len(rows)))
    print("\n클래스별 결과 (%d회, jitter %s mm)" % (args.trials, args.jitter))
    tot_ok = tot = 0
    for cls, c in sorted(by_cls.items()):
        n = sum(c.values())
        tot_ok += c["성공"]
        tot += n
        print("  %-10s 성공 %2d/%-2d (%3.0f%%)  %s" % (cls, c["성공"], n, 100.0 * c["성공"] / n,
                                                  ", ".join("%s %d" % kv for kv in c.items() if kv[0] != "성공")))
    if tot:
        print("  전체       성공 %d/%d (%.0f%%)" % (tot_ok, tot, 100.0 * tot_ok / tot))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scene", default="l2_basic")
    ap.add_argument("--view", action="store_true", help="3D 창으로 보기")
    ap.add_argument("--command", help="로컬 VLA 계획을 가상 팔로 실행")
    ap.add_argument("--speed", type=float, default=2.0, help="3D 창 재생 배속")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--jitter", type=float, default=0.0, help="물체 위치를 이 범위(mm)에서 흔듦")
    ap.add_argument("--max", type=int, default=12)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--corr", choices=["sim", "zero", "real"], default="sim", help="dofbot_arm.CORR (실물 보정값) 사용 여부")
    ap.add_argument("--px-noise", type=float, default=0.0, help="검출 상자 픽셀 잡음 (표준편차)")
    ap.add_argument("--roll-sign", type=float, default=None, help="sort_l2.ROLL_SIGN 덮어쓰기 (sim 모델 기준 -1)")
    ap.add_argument("--topcut-foot", action="store_true", help="개선안: 위끝 잘린 상자는 foot_xy 로 위치 추정")
    ap.add_argument("--preshape", type=float, default=None, help="개선안: 미리 벌림 = 물체 폭 + 이 값(mm). 없으면 최대로 벌림")
    ap.add_argument("--no-roll", action="store_true", help="개선안: 길쭉한 물체도 손목 회전 0")
    ap.add_argument("--ctrl", default=None, help="제어 코드 폴더 (저장소 기준 경로, 기본 vlm_control_v3)")
    ap.add_argument("--trials", type=int, default=0, help="반복 횟수 (각각 새 프로세스)")
    ap.add_argument("--visible-boxes", action="store_true", help="화면 안에 보이는 부분만으로 상자 (실제 YOLO 처럼)")
    ap.add_argument("--servo-err", type=float, default=0.0, help="서보 오차: 관절마다 ±이 값(도) 안에서 고정 치우침 (실물 ±1)")
    ap.add_argument("--bottle-fit", action="store_true", help="개선안: 세운 병 위치를 병 모양 투영으로 맞춤")
    args = ap.parse_args()
    if args.command and args.trials:
        ap.error("--command는 단일 실행에서 사용할 수 있습니다.")
    if args.trials:
        run_trials(args)
    else:
        run_once(args)


if __name__ == "__main__":
    main()
