"""Bounded gripper-only closing; no arm motion, lift or force-control claim."""
import argparse
import contextlib
import io
import json
import time
from move_observation_pose import read_pose, validate_pose


def close_stage(arm, expected_start, target=90, execute=False, sleep=time.sleep):
    expected_start = validate_pose(expected_start)
    if isinstance(target, bool) or not isinstance(target, int) or not 30 <= target <= 135:
        raise ValueError("Closing target must be an integer from 30 to 135")
    start = read_pose(arm)
    sleep(0.15)
    again = read_pose(arm)
    if max(abs(a-b) for a,b in zip(start, again)) > 2:
        raise RuntimeError("Arm is moving; no command sent")
    if max(abs(a-b) for a,b in zip(again, expected_start)) > 2:
        raise RuntimeError("Starting pose changed; no command sent")
    if not 28 <= again[5] <= target:
        raise ValueError("Need open or partially closed gripper below target")
    result = {"start": again, "target_gripper_deg": target, "execute": execute,
              "commands": [], "contact_verified": False}
    if not execute:
        return result
    last = again[5]
    for angle in range(int(last) + 3, target + 3, 3):
        angle = min(angle, target)
        measured = read_pose(arm)
        if max(abs(a-b) for a,b in zip(measured[:5], again[:5])) > 3:
            raise RuntimeError("Arm pose changed; stopped sending commands")
        if abs(measured[5] - last) > 6:
            result.update(status="stopped_on_gripper_readback_difference",
                          final=measured)
            return result
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            arm.Arm_serial_servo_write(6, angle, 250)
        if output.getvalue().strip():
            raise RuntimeError("Servo SDK reported: " + output.getvalue().strip())
        result["commands"].append(angle)
        last = angle
        sleep(0.4)
        if angle == target:
            break
    final = read_pose(arm)
    if max(abs(a-b) for a,b in zip(final[:5], again[:5])) > 3:
        raise RuntimeError("Arm pose changed after closure")
    result.update(status="stage_complete_check_physical_grip", final=final)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected-start", nargs=6, type=float, required=True)
    parser.add_argument("--target", type=int, default=90)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    from Arm_Lib import Arm_Device
    result = close_stage(Arm_Device(), args.expected_start, args.target, args.execute)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
