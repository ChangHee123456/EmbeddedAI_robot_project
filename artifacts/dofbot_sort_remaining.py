"""Resume a main sorting session without reusing occupied destination slots.

This launcher changes session state only. It does not change calibration,
grasp settings, servo limits, or any deployed main source file.
Default is a dry run; --execute explicitly enables the existing main loop.
"""
import argparse
import csv
import datetime
import hashlib
import json
import os
import subprocess
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--control-dir", default="/home/nano/work/vla/ctrl")
parser.add_argument("--execute", action="store_true")
parser.add_argument("--max", type=int, default=12)
args = parser.parse_args()
assert 1 <= args.max <= 12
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
    ["pgrep", "-af", "[s]ort_l2|[p]ick_place|[t]ouch_test|[c]alib_by_cube|[c]lick_move"],
    stdout=subprocess.PIPE, universal_newlines=True)
assert not running.stdout.strip(), "Another arm controller is running: " + running.stdout

import sort_l2 as sorter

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
    elif row["result"] == "fail":
        failed = (row["cls"], float(row["x"]), float(row["y"]))
        sorter.FAILED.extend([failed, failed])

for side in occupied:
    sorter.DROP[side] = sorter.DROP[side][occupied[side]:]
print("already_occupied_slots", occupied, flush=True)
print("remaining_slots", sorter.DROP, flush=True)

added = {"left": 0, "right": 0}
results = []
original_plan, original_log = sorter.plan, sorter.log

def guarded_plan(objects):
    import time
    sorter.detect_bridge.read_dets(after=time.time() - 2.0, timeout=3.0)
    for obj in objects:
        side = sorter.side_of(obj["cls"])
        if added[side] >= len(sorter.DROP[side]):
            obj["skip"] = "Destination slots full"
    return original_plan(objects)

def record_result(row):
    original_log(row)
    results.append(dict(zip(
        ["time", "cls", "score", "x", "y", "side", "result", "note"], row)))
    if row[6] == "ok":
        added[row[5]] += 1
    else:
        # main adds the other entry after logging: two entries suppress this
        # same location immediately under main's existing failure rule.
        sorter.FAILED.append((row[1], row[3], row[4]))
        if "빈손" not in row[7]:
            raise RuntimeError("Stopped after motion/place failure; inspect gripper: " + row[7])

sorter.plan, sorter.log = guarded_plan, record_result
sys.argv = ["sorter", "--max", str(args.max)]
if args.execute:
    sys.argv.append("--execute")
try:
    sorter.main()
finally:
    print("RESUME_SUMMARY " + json.dumps({
        "previous_successes": occupied,
        "new_successes": added,
        "attempts": results,
        "execute": args.execute
    }, ensure_ascii=False), flush=True)
