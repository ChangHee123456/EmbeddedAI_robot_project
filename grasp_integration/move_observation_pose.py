# -*- coding: utf-8 -*-
"""Explicit, slow LOOK move only; defaults to reading/planning without motion.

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


def plan_steps(start):
    start = validate_pose(start)
    target = LOOK + [start[5]]
    # At most 2 degrees per 300ms command, with a 150ms settle/read interval.
    count = int(math.ceil(max(abs(a-b) for a, b in zip(start, target)) / 2.0))
    return [[int(round(a + (b-a) * step / count)) for a, b in zip(start, target)]
            for step in range(1, count + 1)]


def move_to_look(arm, execute=False, sleep=time.sleep):
    start = read_pose(arm)
    sleep(0.15)
    again = read_pose(arm)
    if max(abs(a-b) for a, b in zip(start, again)) > 2:
        raise RuntimeError("Arm is moving; no command sent")
    steps = plan_steps(again)
    print(json.dumps({"start": again, "target": LOOK + [again[5]],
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
    if max(abs(a-b) for a, b in zip(final, LOOK + [again[5]])) > 3:
        raise RuntimeError("Final feedback did not reach target: " + str(final))
    print("VERIFIED_FINAL=" + json.dumps(final), flush=True)
    return final


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Actually send servo commands")
    args = parser.parse_args()
    from Arm_Lib import Arm_Device
    try:
        move_to_look(Arm_Device(), execute=args.execute)
    except KeyboardInterrupt:
        raise SystemExit("Interrupted; no further commands will be sent")


if __name__ == "__main__":
    main()
