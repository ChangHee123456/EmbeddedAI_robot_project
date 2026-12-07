# -*- coding: utf-8 -*-
"""(12/7) 계획 뒤 물체 옮김 시험: 물체 5개 한 번 관측 -> 하나를 35mm 넘게 무작위 빈자리로 옮김 -> 원래 계획(번호·종류·위치)으로 집기 요청 -> 맞는 물체를 골랐는지(select)·옮겼는지(outcome)·웹 목록 유령(ghost)·좌표 오차(err_mm) 출력.
사용: python sim/id_reloc_check.py <제어 코드 폴더> <seed>   (seed 0~29 로 돌려 비교, docs/20261207_id_handover.md)"""
import sys, os, json, math, types, threading, urllib.request
REPO = r"C:/Users/js033/EmbeddedAI_robot_project"; SIMD = os.path.join(REPO, "sim"); ctrl = sys.argv[1]
sys.path.insert(0, SIMD)
import sim_core, scenes, run_agent_sim as RA
sys.path.insert(0, ctrl)
import dofbot_kin
sim_core.S1_ZERO = float(getattr(dofbot_kin, "S1_ZERO", 90.0))
look = json.load(open(os.path.join(ctrl, "calib", "calib.json")))["look_pose"][:5]
SC = "reloc"
import random
SEED = int(sys.argv[2])
RNG = random.Random(SEED)
scenes.SCENES[SC] = [("bita500", 255, -40, 0), ("bita_nocap", 265, 40, 0), ("square", 195, -60, 10), ("square", 205, 10, 0), ("AA", 190, 65, 20)]
sim = sim_core.Sim(SC, 5.0, SEED, look=look, servo_err=1.0); st = sim_core.SimTime(sim)
fake = types.ModuleType("Arm_Lib"); fake.Arm_Device = lambda: sim_core.SimArm(sim); sys.modules["Arm_Lib"] = fake
import dofbot_arm as arm, detect_bridge, sort_l2
arm.time = st; arm.CORR = RA.SIM_CORR; sort_l2.ROLL_SIGN = -1.0
if hasattr(sort_l2, "DIAG_DIR"): sort_l2.DIAG_DIR = RA.LOGS
vis = sim_core.SimVision(sim, detect_bridge.load_H(), detect_bridge.CAM, seed=0, visible_only=True)
GHOST = {"on": False, "n": 0}
def read_dets(after=0.0, timeout=3.0):
    raw = vis.dets(); high = sim.read_servo(4) > look[3] + 10; dets = []
    for b in raw["dets"]:
        box, cls = b[:4], b[5]; name = vis.last.get(tuple(box)); pos = sim.body_pos(name) if name else (0, 0, 0)
        for c, s in RA.v43_quirk(cls, box, high, pos[0], False): dets.append(list(box) + [s, c])
    if GHOST["on"] and not high:
        GHOST["n"] += 1
        if GHOST["n"] % 3 == 2:      # 관측 3프레임 중 가운데 1프레임에만 허공 '불량품'
            dets.append([300, 380, 360, 440, 0.7, "defective"])
    return {"t": raw["t"], "h": raw["h"], "dets": dets}
detect_bridge.time = st; detect_bridge.read_dets = read_dets
detect_bridge.enrich = lambda objs, H=None: vis.enrich(objs)
detect_bridge.request_frame = lambda timeout=1.5: (None, None)
import jetson_agent as ja
ja.time = st; ja.AgentHandler.log_message = lambda *a, **k: None
srv = ja.ThreadingHTTPServer(("127.0.0.1", 0), ja.AgentHandler); threading.Thread(target=srv.serve_forever, daemon=True).start()
url = "http://127.0.0.1:%d" % srv.server_address[1]
names = ["obj%d_%s" % (i, c[0]) for i, c in enumerate(scenes.SCENES[SC])]
def who(o):
    if o.get("x") is None: return "?"
    d = [(math.hypot(sim.body_pos(n)[0] - o["x"], sim.body_pos(n)[1] - o["y"]), n) for n in names]
    m = min(d); return m[1] if m[0] < 40 else "허공"
def obs(tag):
    r = json.load(urllib.request.urlopen(url + "/observe?look=1&image=0&crops=0", timeout=120))
    m = {who(o): o["id"] for o in r["objects"]}
    print("%-22s %s" % (tag, ", ".join("%s=#%s" % (k.split("_", 1)[1] if "_" in k else k, v) for k, v in sorted(m.items()))))
    return r["objects"], m

sys.path.insert(0, SIMD)
from run_agent_sim import sim_core_move
def post(path, d):
    return json.load(urllib.request.urlopen(urllib.request.Request(url + path, data=json.dumps(d).encode(), headers={"Content-Type": "application/json"}), timeout=600))
r = json.load(urllib.request.urlopen(url + "/observe?look=1&image=0&crops=0", timeout=300))
objs = r["objects"]
tname = RNG.choice(names)
mine = [o for o in objs if who(o) == tname]
res = {"seed": SEED, "target": tname.split("_", 1)[1]}
if not mine:
    res["outcome"] = "관측에서 못 봄"
    print("RESULT " + json.dumps(res, ensure_ascii=False)); sys.exit(0)
t = mine[0]
p0 = sim.body_pos(tname)
others = [sim.body_pos(n) for n in names if n != tname]
for _ in range(500):
    nx, ny = RNG.uniform(175, 265), RNG.uniform(-85, 85)
    if math.hypot(nx - p0[0], ny - p0[1]) >= 35 and all(math.hypot(nx - q[0], ny - q[1]) >= 55 for q in others):
        break
sim_core_move(sim, tname, nx, ny)
before = {n: sim.body_pos(n) for n in names}
t0 = st.time()
_orig_pick = ja.pick_and_place_to_box
PICKED = {}
def _spy(o, box, **kw):
    PICKED["xy"] = (o["x"], o["y"]); PICKED["view"] = o.get("view_deg", 0); PICKED["cls"] = o.get("cls"); PICKED["yaw"] = o.get("axis_deg")
    return _orig_pick(o, box, **kw)
ja.pick_and_place_to_box = _spy
rr = post("/execute_step", {"cls": t["cls"], "real_cls": t.get("real_cls") or t.get("shape"), "id": t["id"], "x": t["x"], "y": t["y"], "box": "left"})
dt = st.time() - t0
moved = [n for n in names if math.hypot(sim.body_pos(n)[0] - before[n][0], sim.body_pos(n)[1] - before[n][1]) > 30]
remain = [sim.body_pos(n) for n in names if n not in moved]
sc = json.load(urllib.request.urlopen(url + "/scene_state?after=0&wait=0", timeout=10))["objects"]
ghost = sum(1 for o in sc if o.get("x") is not None and not any(math.hypot(o["x"] - q[0], o["y"] - q[1]) <= 40 for q in remain))
if moved == [tname]: oc = "맞는 물체"
elif not moved: oc = "아무것도 못 옮김"
elif tname in moved: oc = "맞는 물체+다른 것"
else: oc = "다른 물체"
sel = "없음"
if "xy" in PICKED:
    d_t = math.hypot(PICKED["xy"][0] - nx, PICKED["xy"][1] - ny)
    near_n = min(names, key=lambda n: math.hypot(before[n][0] - PICKED["xy"][0], before[n][1] - PICKED["xy"][1]))
    sel = "맞음" if near_n == tname else "틀림(%s)" % near_n.split("_", 1)[1]
res["select"] = sel
tp = sim.body_pos(tname) if "xy" not in PICKED else before[tname]
res["new"] = [round(nx), round(ny)]
if "xy" in PICKED:
    res["err_mm"] = round(math.hypot(PICKED["xy"][0] - before[tname][0], PICKED["xy"][1] - before[tname][1]), 1)
    res["view"] = PICKED["view"]
    res["near_mm"] = round(min(math.hypot(before[n][0] - nx, before[n][1] - ny) for n in names if n != tname))
res.update({"req": "%s#%s" % (t["cls"], t["id"]), "dist": round(math.hypot(nx - p0[0], ny - p0[1])), "ok": rr.get("ok"),
            "outcome": oc, "moved": [m.split("_", 1)[1] for m in moved], "ghost": ghost, "sec": round(dt, 1), "note": rr.get("note")})
print("RESULT " + json.dumps(res, ensure_ascii=False))
