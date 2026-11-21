"""Guarded 100mm model-based lift with one 3000ms synchronized servo command."""
import argparse
import contextlib
import io
import json
import math
import time
from move_observation_pose import read_pose, validate_pose
from tabletop_kinematics import forward, inverse, check_target


def plan_lift(start, geometry):
    start = validate_pose(start)
    if not 125 <= start[5] <= 132:
        raise ValueError("Need the recorded closed cube gripper")
    initial = forward(start, geometry)
    x, y, z = initial["tcp_tabletop_xyz_mm"]
    target_xyz = check_target([x, y, z + 100])
    for pitch in range(int(math.floor(initial["pitch_deg"])), -19):
        if abs(pitch - initial["pitch_deg"]) > 20:
            continue
        target = inverse(target_xyz, pitch, geometry)
        if target is None:
            continue
        target[4:] = start[4:]
        path = [forward([a + (b-a)*i/60.0 for a,b in zip(start,target)], geometry)
                for i in range(61)]
        for fk in path:
            check_target(fk["tcp_tabletop_xyz_mm"])
        if any(min(point[2] for point in fk["joint_endpoints_mm"]) < 20 for fk in path):
            continue
        if any(b["tcp_tabletop_xyz_mm"][2] < a["tcp_tabletop_xyz_mm"][2] - 0.01
               for a,b in zip(path,path[1:])):
            continue
        deviation = max(math.hypot(fk["tcp_tabletop_xyz_mm"][0]-x,
                                   fk["tcp_tabletop_xyz_mm"][1]-y) for fk in path)
        if deviation > 10:
            continue
        return {"start": start, "target": target, "duration_ms": 3000,
                "geometry": geometry, "initial_model": initial,
                "target_xyz_mm": target_xyz, "planned_final_model": path[-1],
                "max_modeled_horizontal_deviation_mm": deviation,
                "collision_check_scope": "sampled link endpoints and TCP above flat table; not full body or obstacle clearance",
                "physical_distance_verified": False}
    raise ValueError("No monotonic lift solution within selected bounds")


def execute_lift(arm, expected_start, geometry, execute=False, sleep=time.sleep):
    expected = validate_pose(expected_start)
    start = read_pose(arm)
    sleep(0.15)
    again = read_pose(arm)
    if max(abs(a-b) for a,b in zip(start,again)) > 2:
        raise RuntimeError("Arm is moving; no command sent")
    if max(abs(a-b) for a,b in zip(again,expected)) > 2:
        raise RuntimeError("Starting pose changed; no command sent")
    plan = plan_lift(again, geometry)
    print("PLAN=" + json.dumps(plan), flush=True)
    if not execute:
        return plan
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        arm.Arm_serial_servo_write6(*(plan["target"] + [3000]))
    if output.getvalue().strip():
        raise RuntimeError("Servo SDK reported: " + output.getvalue().strip())
    sleep(3.2)
    final = read_pose(arm)
    result = {"motion_command_sent": True, "commanded_duration_ms": 3000,
              "final_read": final, "final_model": forward(final,geometry),
              "final_angles_within_3deg": max(abs(a-b) for a,b in zip(final,plan["target"])) <= 3,
              "physical_distance_verified": False, "object_lift_verified": False}
    print("RESULT=" + json.dumps(result), flush=True)
    if not result["final_angles_within_3deg"]:
        raise RuntimeError("Final feedback differs; no further commands sent")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected-start", nargs=6, type=float, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    with open("cube-hover-plan-20261121_154915.json") as f:
        geometry = json.load(f)["geometry"]
    from Arm_Lib import Arm_Device
    execute_lift(Arm_Device(), args.expected_start, geometry, args.execute)


if __name__ == "__main__":
    main()
