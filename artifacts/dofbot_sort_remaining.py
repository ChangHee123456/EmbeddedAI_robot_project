"""Resume a main sorting session without reusing occupied destination slots.

This launcher preserves deployed main source, calibration and servo limits.
Sorting uses main transport with operator-requested cup grip and Vita XY offsets.
Default is a dry run; --execute explicitly enables the existing main loop.
--fresh-scene excludes old failed locations after objects have been repositioned.
--single permits one detected object and at most one grasp attempt per invocation.
--reset-side resets a side's slot count on explicit operator request.
Front order uses observed X before the Vita offset; empty grasps get one retry.
"""
import argparse
import csv
import datetime
import hashlib
import json
import math
import os
import subprocess
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--control-dir", default="/home/nano/work/vla/ctrl")
parser.add_argument("--execute", action="store_true")
parser.add_argument("--fresh-scene", action="store_true")
parser.add_argument("--single", action="store_true")
parser.add_argument("--only", nargs="+", choices=["AA", "square", "eraser", "bita500", "ball", "cup", "defective"])
parser.add_argument("--reset-side", choices=["left", "right"], action="append", default=[])
parser.add_argument("--forward-mm", type=float, default=None)
parser.add_argument("--max", type=int, default=12)
args = parser.parse_args()
assert 1 <= args.max <= 12
assert args.forward_mm is None or (math.isfinite(args.forward_mm) and args.forward_mm >= 0)
os.chdir(args.control_dir)
sys.path.insert(0, args.control_dir)

expected = {
    "sort_l2.py": "785bdf008ff39cae9064659c7b2e5918ea788b4e",
    "calib/calib.json": "3819ac4ddc67d2973055fefc73b2e2be55424634",
    "calib/H.npy": "04db094b8cfbdbe0a743925db6c498830efa6e4e",
}
for path, sha in expected.items():
    raw = open(path, "rb").read()
    actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    assert actual == sha, "Deployed main file changed: " + path

running = subprocess.run(
    ["pgrep", "-af", "[s]ort_l2|[p]ick_place|[t]ouch_test|[c]alib_by_cube|[c]lick_move|[d]ofbot_sort_remaining"],
    stdout=subprocess.PIPE, universal_newlines=True)
conflicts = [line for line in running.stdout.splitlines()
             if line.split(None, 1)[0] != str(os.getpid())]
assert not conflicts, "Another arm controller is running: " + "\n".join(conflicts)

import sort_l2 as sorter

# Operator requests (2026-11-24): tighter cup wall grip and Vita farther from base.
# cup_grasp() uses CUP_GRIP; its body-grasp fallback and grasp heights stay in main.
sorter.CUP_GRIP = 175
BITA_FORWARD_MM = 30.0
sorter.GRASP["bita500"] = (65.0, sorter.GRASP["bita500"][1])
print("cup_wall_grip", sorter.CUP_GRIP, flush=True)
print("bita_forward_mm", BITA_FORWARD_MM, flush=True)
print("bita_grasp_height_mm", sorter.GRASP["bita500"][0], flush=True)

assert sorter.arm._arm is not None, "Arm hardware unavailable"
assert sorter.arm.LOOK == [86, 126, 0, 1, 90], "Unexpected observation pose"
angles = sorter.arm.read_servos()
print("current_servos", angles, flush=True)
assert all(v is not None for v in angles), "Joint feedback unavailable"
assert max(abs(a - b) for a, b in zip(angles[:5], sorter.arm.LOOK)) <= 3, "Arm is not at calibrated observation pose"
assert angles[5] <= 45, "Inspect gripper before starting; it is not open"

ledger = os.path.join("logs", "sort_%s.csv" % datetime.date.today().strftime("%Y%m%d"))
rows = []
if os.path.exists(ledger):
    with open(ledger, newline="") as stream:
        rows = list(csv.DictReader(stream))
occupied = {"left": 0, "right": 0}
for row in rows:
    if row["result"] == "ok":
        assert row["side"] in occupied
        occupied[row["side"]] += 1
    elif row["result"] == "fail" and not args.fresh_scene:
        failed = (row["cls"], float(row["x"]), float(row["y"]))
        sorter.FAILED.extend([failed, failed])

# Keep historical attempt logs; slot offsets change only after an explicit operator restart.
slot_state_path = ledger.replace(".csv", "_slots.json")
slot_state = {"ledger": os.path.basename(ledger), "offsets": {"left": 0, "right": 0},
              "clear_events": []}
if os.path.exists(slot_state_path):
    with open(slot_state_path) as stream:
        slot_state = json.load(stream)
assert slot_state["ledger"] == os.path.basename(ledger), "Slot ledger mismatch"
for side in ("left", "right"):
    offset = slot_state["offsets"][side]
    assert isinstance(offset, int) and 0 <= offset <= occupied[side], "Inspect slot ledger before resuming"
for side in set(args.reset_side):
    slot_state["offsets"][side] = occupied[side]
    slot_state["clear_events"].append({
        "time": datetime.datetime.now().isoformat(), "side": side,
        "success_count": occupied[side], "basis": "operator-requested slot reset"})
if args.reset_side and args.execute:
    with open(slot_state_path + ".tmp", "w") as stream:
        json.dump(slot_state, stream, indent=2)
    os.replace(slot_state_path + ".tmp", slot_state_path)
for side in occupied:
    occupied[side] -= slot_state["offsets"][side]
    sorter.DROP[side] = sorter.DROP[side][occupied[side]:]
print("already_occupied_slots", occupied, flush=True)
print("remaining_slots", sorter.DROP, flush=True)

added = {"left": 0, "right": 0}
results = []
front_state = {"pending": [], "active": None}
original_plan, original_log = sorter.plan, sorter.log

def front_first_object(objects, only=None):
    """Smallest observed robot-forward X, before class-specific grasp offsets."""
    candidates = [o for o in objects if o.get("x") is not None
                  and o.get("y") is not None and (not only or o["cls"] in only)]
    if not candidates:
        return None
    return min(candidates, key=lambda o: (
        o.get("_observed_xy", (o["x"], o["y"]))[0], -o["score"]))


def remembered_front(objects, state, only=None):
    """Keep unpicked front targets even if a later camera frame misses them."""
    candidates = [o for o in objects if o.get("x") is not None
                  and o.get("y") is not None and (not only or o["cls"] in only)]
    candidates.sort(key=lambda o: o.get("_observed_xy", (o["x"], o["y"]))[0])
    matched = {}
    for obj in candidates:
        xy = obj.get("_observed_xy", (obj["x"], obj["y"]))
        near = [p for p in state["pending"]
                if math.hypot(p["xy"][0] - xy[0], p["xy"][1] - xy[1]) <= 20]
        if near:
            anchor = min(near, key=lambda p: math.hypot(p["xy"][0]-xy[0], p["xy"][1]-xy[1]))
        else:
            anchor = {"xy": list(xy)}
            state["pending"].append(anchor)
        if id(anchor) not in matched:
            anchor["xy"] = list(xy)
            matched[id(anchor)] = obj
    if not state["pending"]:
        state["active"] = None
        return None
    anchor = min(state["pending"], key=lambda p: p["xy"][0])
    state["active"] = anchor if id(anchor) in matched else None
    return matched.get(id(anchor))


def finish_front(state, success):
    if success and state["active"] is not None:
        state["pending"] = [p for p in state["pending"] if p is not state["active"]]
    elif state["active"] is not None:
        anchor = state["active"]
        anchor["failures"] = anchor.get("failures", 0) + 1
    state["active"] = None


def guarded_plan(objects):
    import time
    sorter.detect_bridge.read_dets(after=time.time() - 2.0, timeout=3.0)
    front = remembered_front(objects, front_state, args.only)
    if front_state["active"] is not None and front_state["active"].get("failures", 0) >= 2:
        for obj in objects:
            obj["skip"] = "Front grasp failed twice; stop before moving to rear objects"
        return original_plan(objects)
    if front is None and front_state["pending"]:
        print("front_missing_wait", front_state["pending"], flush=True)
        for obj in objects:
            obj["skip"] = "Known front object missing; stop before moving to rear objects"
        return original_plan(objects)
    if front is not None:
        observed = front.get("_observed_xy", [front["x"], front["y"]])
        print("front_first", front["cls"], "observed_xy", observed, flush=True)
    for obj in objects:
        if front is not None and obj is not front:
            obj["skip"] = "Wait for the front object"
        if args.only and obj["cls"] not in args.only:
            obj["skip"] = "Outside requested target classes"
        # Apply once to the height-corrected XY, before main checks reach/limits.
        # Radial offset preserves the direction from the base to this bottle.
        offset = args.forward_mm if args.forward_mm is not None else (BITA_FORWARD_MM if obj["cls"] == "bita500" else 0.0)
        if (offset and obj.get("x") is not None
                and obj.get("y") is not None and "_observed_xy" not in obj):
            x, y = obj["x"], obj["y"]
            radius = math.hypot(x, y)
            if radius > 0:
                obj["_observed_xy"] = [x, y]
                obj["x"] = x + offset * x / radius
                obj["y"] = y + offset * y / radius
                if obj.get("cup") and obj["cup"].get("rim_center"):
                    cx, cy = obj["cup"]["rim_center"]
                    obj["cup"]["rim_center"] = [cx + obj["x"] - x, cy + obj["y"] - y]
                print("grasp_xy_offset", [x, y], "->", [obj["x"], obj["y"]], flush=True)
        if args.single and len(objects) != 1:
            obj["skip"] = "Single-object mode requires exactly one detection"
        side = sorter.side_of(obj["cls"])
        if added[side] >= len(sorter.DROP[side]):
            obj["skip"] = "Destination slots full"
    return original_plan(objects)

def record_result(row):
    original_log(row)
    finish_front(front_state, row[6] == "ok")
    results.append(dict(zip(
        ["time", "cls", "score", "x", "y", "side", "result", "note"], row)))
    if row[6] == "ok":
        added[row[5]] += 1
    else:
        # Main records one failure after logging, allowing its normal second try.
        if "빈손" not in row[7]:
            raise RuntimeError("Stopped after motion/place failure; inspect gripper: " + row[7])

sorter.plan, sorter.log = guarded_plan, record_result
sys.argv = ["sorter", "--max", str(1 if args.single else args.max)]
if args.execute:
    sys.argv.append("--execute")
try:
    sorter.main()
finally:
    print("RESUME_SUMMARY " + json.dumps({
        "previous_successes": occupied,
        "new_successes": added,
        "attempts": results,
        "execute": args.execute,
        "fresh_scene": args.fresh_scene,
        "single": args.single,
        "only_classes": args.only,
        "reset_sides": args.reset_side,
        "slot_offsets": slot_state["offsets"],
        "pending_front_targets": front_state["pending"],
        "forward_mm_override": args.forward_mm
    }, ensure_ascii=False), flush=True)
