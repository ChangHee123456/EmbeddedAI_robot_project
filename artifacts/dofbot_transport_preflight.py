"""No-motion route check using Jetson's actual main IK and current detections."""
import json
import sys

sys.path.insert(0, "/home/nano/work/vla/ctrl")
import sort_l2 as s
import dofbot_transport_profile as profile

objects = s.detect_bridge.enrich(s.detect_bridge.detect())
initial = s.arm.read_servos()
assert all(v is not None for v in initial), initial
assert max(abs(a-b) for a,b in zip(initial[:5], s.arm.LOOK)) <= 3, initial
profile.apply(s)
commands = []

def record(angles, t_ms=None):
    assert all(lo <= v <= hi for v,lo,hi in zip(angles,s.arm.K.SERVO_MIN,s.arm.K.SERVO_MAX))
    s.arm._last = list(angles)
    commands.append(list(angles))

# Replace the single hardware command sink before checking any movement.
s.arm._send = record
s.arm.read_servos = lambda: list(s.arm._last[:5]) + [s.arm._last[5]-5]
s.time.sleep = lambda duration: None
results = []
for obj in objects:
    if obj.get("x") is None or obj.get("skip") or obj["score"] < s.MIN_SCORE or obj["x"] > s.MAX_X:
        continue
    s.arm._last = list(initial)
    commands[:] = []
    side = s.side_of(obj["cls"])
    slot = 3 if side == "right" else 0
    ok, note = s.pick_and_place(obj, slot)
    if ok:
        s.arm.move_pose(s.arm.LOOK)
    results.append(dict(cls=obj["cls"], x=obj["x"], y=obj["y"], score=obj["score"],
                        ok=ok, note=note, simulated_commands=len(commands)))
print("TRANSPORT_PREFLIGHT " + json.dumps(dict(initial=initial, results=results)))
