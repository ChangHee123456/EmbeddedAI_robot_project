# -*- coding: utf-8 -*-
"""데모 경로(laptop_cmd -> jetson_agent HTTP -> 팔)를 MuJoCo sim 에서 끝까지 돌린다 (2026-12-04).

run_sim.py 는 L2 정렬(sort_l2) 경로만 돈다. 최종 데모는 jetson_agent 의 /observe(뚜껑 재확인 포함)
-> 계획 -> /execute_step(재관측 후 다시 찾기) 경로라서, 그 경로를 바꾸기 전후를 비교하려고 만들었다.

- jetson_agent HTTP 서버를 같은 프로세스 안 스레드로 띄우고, laptop_cmd.run_once(execute=True, provider='local')
  로 명령 하나를 실행한다. 제어 코드(vlm_control_v3)는 고치지 않고 Arm_Lib·카메라 결과만 sim 으로 바꿔 끼운다.
- 비전 = SimVision(완벽한 상자) + v4.3 버릇 흉내 (docs/vision_4th_model.md 7장 12/3 실물 확인 결과):
    정상 병        관측 bita500 / 손목 올림 bita500 (+ --overlap 이면 같은 자리 defective 0.67 겹침 상자)
    뚜껑 없는 병   관측 bita500(위가 잘려 입구 안 보임) / 손목 올림 defective
    라벨 손상 병   관측 defective / 손목 올림: 뒷줄은 defective, 앞줄(x < FRONT_X)은 라벨이 화면 밖이라 bita500
  한계: 손목을 올려도 sim 카메라는 관측 자세 그대로 계산한다(상자 위치 같음). 실제 YOLO 오검출은 없다.

예:
    python sim/run_agent_sim.py --scene bottles3 --cmd "불량품은 왼쪽 박스에, 정상품은 오른쪽 박스에 넣어"
    python sim/run_agent_sim.py --scene bottles3 --cmd "..." --move obj1_bita_nocap:230,60    # R6-1: 관측 뒤 병 옮김
    python sim/run_agent_sim.py --trials 4 --scene bottles3 --cmd "..." --ctrl <다른 제어 폴더>  # 전후 비교
"""
import argparse
import json
import math
import os
import subprocess
import sys
import threading
import types
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
LOGS = os.path.join(HERE, "logs")
SIM_CORR = (3.0, 0.0, 7.0)          # run_sim.py 와 같음 (sim 팔 터치 테스트 값)
FRONT_X = 220.0                     # 라벨 손상 병이 이보다 앞(로봇 쪽)이면 손목 올림 화면에서 라벨이 안 보임
BOTTLE_LIKE = ("bita500", "bita_nocap", "bita_label")
DEFECT_LIKE = ("defective", "bita_nocap", "bita_label")

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def v43_quirk(scene_cls, box, high, x_mm, overlap):
    """sim 물체 종류 + 화면(관측/손목 올림) -> 제어가 받는 YOLO 결과 목록 [(cls, score)]."""
    top_clipped = box[1] <= 15
    if scene_cls == "bita500":
        out = [("bita500", 0.885 if high else 0.88)]
        if high and overlap:
            out.append(("defective", 0.674))
        return out
    if scene_cls == "bita_nocap":
        if high or not top_clipped:
            return [("defective", 0.94)]
        return [("bita500", 0.91)]
    if scene_cls == "bita_label":
        if high and x_mm < FRONT_X:
            return [("bita500", 0.85)]
        return [("defective", 0.913 if high else 0.88)]
    return [(scene_cls, 0.9)]


def run_once(args):
    ctrl = os.path.abspath(os.path.join(REPO, args.ctrl)) if args.ctrl else os.path.join(REPO, "vlm_control_v3")
    print("[sim] 제어 코드: %s" % ctrl)
    sys.path.insert(0, HERE)
    import sim_core
    import scenes
    sys.path.insert(0, ctrl)
    import dofbot_kin
    sim_core.S1_ZERO = float(getattr(dofbot_kin, "S1_ZERO", 90.0))
    with open(os.path.join(ctrl, "calib", "calib.json")) as f:
        look = json.load(f)["look_pose"][:5]
    if "@" in args.scene:     # 장면 직접 적기: "bita_label@200,0;bita500@260,-35"
        scenes.SCENES[args.scene] = [(c, float(xy.split(",")[0]), float(xy.split(",")[1]), 0)
                                     for c, xy in (it.split("@") for it in args.scene.split(";"))]
    sim = sim_core.Sim(args.scene, args.jitter, args.seed, look=look, servo_err=args.servo_err,
                       view=getattr(args, "view", False), speed=getattr(args, "speed", 1.0))
    st = sim_core.SimTime(sim)

    fake = types.ModuleType("Arm_Lib")
    fake.Arm_Device = lambda: sim_core.SimArm(sim)
    sys.modules["Arm_Lib"] = fake
    import dofbot_arm as arm
    import detect_bridge
    import sort_l2
    arm.time = st
    arm.CORR = SIM_CORR
    if hasattr(sort_l2, "DIAG_DIR"):
        sort_l2.DIAG_DIR = LOGS
    if args.roll_sign is not None:
        sort_l2.ROLL_SIGN = args.roll_sign

    vis = sim_core.SimVision(sim, detect_bridge.load_H(), detect_bridge.CAM, seed=args.seed, visible_only=True)
    miss = set(args.high_miss.split(",")) if args.high_miss else set()

    def read_dets(after=0.0, timeout=3.0):
        raw = vis.dets()
        high = sim.read_servo(4) > look[3] + 10          # 손목(4번)을 올린 화면인지
        dets = []
        for b in raw["dets"]:
            box, cls = b[:4], b[5]
            name = vis.last.get(tuple(box))
            pos = sim.body_pos(name) if name else (0.0, 0.0, 0.0)
            if high and cls in miss:
                continue
            for c, s in v43_quirk(cls, box, high, pos[0], args.overlap):
                dets.append(list(box) + [s, c])
        return {"t": raw["t"], "h": raw["h"], "dets": dets}

    detect_bridge.time = st
    detect_bridge.read_dets = read_dets
    detect_bridge.enrich = lambda objs, H=None: vis.enrich(objs)
    detect_bridge.request_frame = lambda timeout=1.5: (None, None)

    import jetson_agent
    jetson_agent.time = st
    srv = jetson_agent.ThreadingHTTPServer(("127.0.0.1", 0), jetson_agent.AgentHandler)
    jetson_agent.AgentHandler.log_message = lambda *a, **k: None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d" % srv.server_address[1]

    import laptop_cmd
    steps = []
    moved = {"done": False}
    _http = laptop_cmd._http_json

    def http_json(u, method="GET", payload=None, timeout=60):
        if "/execute_step" in u and args.move and not moved["done"]:
            # R6-1 흉내: 계획이 끝난 뒤(첫 실행 직전) 심판이 물체를 다른 칸으로 옮김
            for spec in args.move.split(";"):
                nm, xy = spec.split(":")
                mx, my = [float(v) for v in xy.split(",")]
                sim_core_move(sim, nm, mx, my)
                print("[sim] %s 를 (%.0f, %.0f) 로 옮김 (R6-1 흉내)" % (nm, mx, my))
            moved["done"] = True
        res = _http(u, method=method, payload=payload, timeout=max(timeout, 600))
        if "/execute_step" in u:
            steps.append(dict(req_cls=payload.get("cls"), req_real=payload.get("real_cls"), box=payload.get("box"),
                              ok=res.get("ok"), note=res.get("note") or res.get("error"),
                              matched=res.get("matched_cls")))
        return res
    laptop_cmd._http_json = http_json

    arm.move_pose(arm.LOOK)
    status = laptop_cmd.run_once(args.cmd, url, execute=True, provider="local", retries=args.retries)
    srv.shutdown()

    expect = parse_expect(args.expect, sim.items)
    rows = judge(sim, expect, sort_l2)
    print("[sim 판정] 계획 결과=%s" % status)
    for r in rows:
        print("  %-16s 기대 %-5s 시작 (%.0f, %.0f) -> 끝 (%.0f, %.0f)  %s%s"
              % (r["name"], r["want"] or "제자리", r["start"][0], r["start"][1], r["end"][0], r["end"][1],
                 r["result"], ("  (놓는 점과 %.0f mm)" % r["slot_err"]) if r.get("slot_err") is not None else ""))
    for i, s in enumerate(steps):
        print("  [실행 %d] 요청 %s(%s) -> %s : %s %s" % (i + 1, s["req_cls"], s["req_real"], s["box"],
                                                    "성공" if s["ok"] else "실패", s["note"]))
    print("RESULT " + json.dumps(dict(status=status, rows=rows, steps=steps), ensure_ascii=False))
    if sim.viewer is not None:                     # --view: 창을 닫을 때까지 마지막 장면 유지
        print("[보기] 끝났습니다. 창을 닫으면 종료")
        import time as _t
        while sim.viewer.is_running():
            sim.viewer.sync()
            _t.sleep(0.05)


def sim_core_move(sim, name, x, y):
    import mujoco
    j = sim.m.body(name).jntadr[0]
    a = sim.m.jnt_qposadr[j]
    sim.d.qpos[a] = x / 1000.0
    sim.d.qpos[a + 1] = y / 1000.0
    sim.d.qvel[sim.m.jnt_dofadr[j]:sim.m.jnt_dofadr[j] + 6] = 0
    mujoco.mj_forward(sim.m, sim.d)
    sim.step(0.5)


def parse_expect(spec, items):
    """'sort' = 불량(defective/뚜껑 없음/라벨 손상) 왼쪽, 나머지 오른쪽. 'cls=box,cls=box' = 그것만 옮기고 나머지 제자리."""
    out = {}
    if spec == "sort":
        for name, cls, *_ in items:
            out[name] = "left" if cls in DEFECT_LIKE else "right"
        return out
    want = dict(kv.split("=") for kv in spec.split(","))
    for name, cls, *_ in items:
        out[name] = want.get(cls) or want.get(name)
    return out


def judge(sim, expect, sort_l2):
    rows = []
    for name, cls, x0, y0, _ in sim.items:
        p = sim.body_pos(name)
        want = expect.get(name)
        moved = math.hypot(p[0] - x0, p[1] - y0) > 30
        side = "left" if p[1] > 0 else "right"
        zone = -30 < p[0] < 160 and 110 < abs(p[1]) < 250
        slot_err = None
        if zone:
            slot_err = min(math.hypot(p[0] - sx, p[1] - sy) for sx, sy in sort_l2.DROP[side])
        if math.hypot(p[0], p[1]) > 600:
            res = "날아감(sim 오류)"
        elif want is None:
            res = "성공" if not moved else ("다른 상자에 넣음" if zone else "밀림")
        elif zone and side == want:
            res = "성공"
        elif zone:
            res = "반대쪽"
        elif moved:
            res = "밀림/떨어뜨림"
        else:
            res = "안 옮겨짐"
        rows.append(dict(name=name, cls=cls, want=want, start=(round(x0), round(y0)),
                         end=(round(p[0]), round(p[1])), result=res,
                         slot_err=None if slot_err is None else round(slot_err)))
    return rows


def run_trials(args):
    by_cls = defaultdict(Counter)
    notes = Counter()
    for i in range(args.trials):
        cmd = [sys.executable, os.path.abspath(__file__), "--scene", args.scene, "--cmd", args.cmd,
               "--seed", str(args.seed + i), "--jitter", str(args.jitter), "--expect", args.expect,
               "--retries", str(args.retries), "--servo-err", str(args.servo_err)]
        for k in ("ctrl", "move", "high_miss", "roll_sign"):
            v = getattr(args, k)
            if v is not None and v != "":
                cmd += ["--" + k.replace("_", "-"), str(v)]
        if args.overlap:
            cmd.append("--overlap")
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        line = [l for l in p.stdout.splitlines() if l.startswith("RESULT ")]
        if not line:
            print("[trial %d] 실행 오류\n%s" % (i, (p.stdout + p.stderr)[-1500:]))
            by_cls["(오류)"]["오류"] += 1
            continue
        r = json.loads(line[-1][7:])
        ok = sum(1 for row in r["rows"] if row["result"] == "성공")
        print("[trial %d] %d/%d 성공, 계획=%s" % (i, ok, len(r["rows"]), r["status"]))
        for row in r["rows"]:
            by_cls[row["cls"]][row["result"]] += 1
        for s in r["steps"]:
            if not s["ok"]:
                notes[(s["note"] or "")[:60]] += 1
    print("\n물체별 결과 (%d회)" % args.trials)
    tot = Counter()
    for cls in sorted(by_cls):
        c = by_cls[cls]
        n = sum(c.values())
        tot["ok"] += c["성공"]
        tot["n"] += n
        rest = ", ".join("%s %d" % (k, v) for k, v in c.most_common() if k != "성공")
        print("  %-11s 성공 %d/%d  %s" % (cls, c["성공"], n, rest))
    print("  전체        성공 %d/%d" % (tot["ok"], tot["n"]))
    if notes:
        print("실패한 실행 단계 이유:")
        for k, v in notes.most_common():
            print("  %d회  %s" % (v, k))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene", default="bottles3")
    ap.add_argument("--cmd", default="불량품은 왼쪽 박스에, 정상품은 오른쪽 박스에 넣어")
    ap.add_argument("--expect", default="sort", help="'sort' 또는 'bita_nocap=left,...' (안 적은 물체는 제자리)")
    ap.add_argument("--ctrl", default=None, help="제어 코드 폴더 (기본 vlm_control_v3)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--jitter", type=float, default=5.0)
    ap.add_argument("--servo-err", type=float, default=1.0)
    ap.add_argument("--roll-sign", type=float, default=-1.0)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--overlap", action="store_true", help="손목 올림 화면에서 정상 병에 defective 0.67 상자가 겹침")
    ap.add_argument("--high-miss", default="", help="손목 올림 화면에서 검출 안 되는 물체 종류 (예: bita_label)")
    ap.add_argument("--move", default="", help="첫 실행 직전 물체 옮김 'obj1_bita_nocap:230,60' (R6-1 흉내)")
    ap.add_argument("--trials", type=int, default=0)
    ap.add_argument("--view", action="store_true", help="3D 창으로 보기 (--trials 없이)")
    ap.add_argument("--speed", type=float, default=1.0, help="--view 재생 속도 배율")
    args = ap.parse_args()
    if args.trials:
        run_trials(args)
    else:
        run_once(args)


if __name__ == "__main__":
    main()
