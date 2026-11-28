# -*- coding: utf-8 -*-
"""Explicit slow observation move; defaults to reading/planning without motion.

Matches the supplied dofbot_arm.py direct servo bounds, not its Cartesian IK
interface. These bounds do not prove mechanical or collision clearance.
No camera capture, grasp, place, torque-disable, or automatic recovery motion.
"""
import argparse
import contextlib
import io
import json
import math
import time

LOOK = [90, 120, 0, 0, 90]
SERVO_MAX = [180, 180, 180, 180, 270, 180]


def validate_pose(pose):
    if len(pose) != 6:
        raise ValueError("Need six measured servo angles")
    for i, value in enumerate(pose):
        if (isinstance(value, bool) or not isinstance(value, (int, float)) or
                not math.isfinite(value) or not 0 <= value <= SERVO_MAX[i]):
            raise ValueError("Invalid/missing angle for servo " + str(i + 1))
    return list(pose)


def read_pose(arm):
    return validate_pose([arm.Arm_serial_servo_read(i) for i in range(1, 7)])


def plan_steps(start, target5=None):
    start = validate_pose(start)
    target5 = LOOK if target5 is None else list(target5)
    target = validate_pose(target5 + [start[5]])
    # At most 2 degrees per 300ms command, with a 150ms settle/read interval.
    count = int(math.ceil(max(abs(a-b) for a, b in zip(start, target)) / 2.0))
    return [[int(round(a + (b-a) * step / count)) for a, b in zip(start, target)]
            for step in range(1, count + 1)]


def move_to_pose(arm, target5, execute=False, sleep=time.sleep,
                 expected_start=None, max_change_deg=None):
    start = read_pose(arm)
    sleep(0.15)
    again = read_pose(arm)
    if max(abs(a-b) for a, b in zip(start, again)) > 2:
        raise RuntimeError("Arm is moving; no command sent")
    target = validate_pose(list(target5) + [again[5]])
    if expected_start is not None:
        expected_start = validate_pose(expected_start)
        if max(abs(a-b) for a, b in zip(again, expected_start)) > 2:
            raise RuntimeError("Starting pose changed; no command sent")
    if max_change_deg is not None:
        if (not math.isfinite(max_change_deg) or max_change_deg <= 0 or
                max(abs(a-b) for a, b in zip(again, target)) > max_change_deg):
            raise ValueError("Requested change exceeds the selected adjustment limit")
    steps = plan_steps(again, target5)
    print(json.dumps({"start": again, "target": target,
                      "steps": len(steps), "execute": execute}), flush=True)
    if not execute:
        return again
    expected = again
    for index, step in enumerate(steps):
        measured = read_pose(arm)
        if max(abs(a-b) for a, b in zip(measured, expected)) > 5:
            raise RuntimeError("Feedback differs from last command; stopped sending commands")
        # The installed SDK prints and swallows I2C errors; surface them.
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            arm.Arm_serial_servo_write6(*(step + [300]))
        if output.getvalue().strip():
            raise RuntimeError("Servo SDK reported: " + output.getvalue().strip())
        sleep(0.45)
        expected = step
        if index % 5 == 0 or index == len(steps) - 1:
            print("STEP", index + 1, "/", len(steps), step, flush=True)
    final = read_pose(arm)
    if max(abs(a-b) for a, b in zip(final, target)) > 3:
        raise RuntimeError("Final feedback did not reach target: " + str(final))
    print("VERIFIED_FINAL=" + json.dumps(final), flush=True)
    return final


def move_to_look(arm, execute=False, sleep=time.sleep):
    return move_to_pose(arm, LOOK, execute=execute, sleep=sleep)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Actually send servo commands")
    parser.add_argument("--target", nargs=5, type=float, default=LOOK,
                        help="Explicit five-servo observation target")
    parser.add_argument("--expected-start", nargs=6, type=float,
                        help="Abort if actual start differs by more than two degrees")
    parser.add_argument("--max-change", type=float,
                        help="Limit each joint's change for one adjustment")
    args = parser.parse_args()
    from Arm_Lib import Arm_Device
    try:
        move_to_pose(Arm_Device(), args.target, execute=args.execute,
                     expected_start=args.expected_start, max_change_deg=args.max_change)
    except KeyboardInterrupt:
        raise SystemExit("Interrupted; no further commands will be sent")


if __name__ == "__main__":
    main()
