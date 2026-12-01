"""Release a table-supported object using only gripper servo 6."""
import argparse
import contextlib
import io
import json
import time
from move_observation_pose import read_pose, validate_pose


def release(arm, expected_start, table_contact_confirmed=False, execute=False, sleep=time.sleep):
    expected = validate_pose(expected_start)
    if execute and table_contact_confirmed is not True:
        raise ValueError("Need actual table contact confirmed before release")
    start = read_pose(arm)
    sleep(0.15)
    again = read_pose(arm)
    if max(abs(a-b) for a,b in zip(start,again)) > 2:
        raise RuntimeError("Arm is moving; no command sent")
    if max(abs(a-b) for a,b in zip(again,expected)) > 2:
        raise RuntimeError("Starting pose changed; no command sent")
    if not 30 <= again[5] <= 135:
        raise ValueError("Unexpected gripper angle")
    result = {"start": again, "target_gripper_deg":30, "duration_ms":1500,
              "execute":execute, "table_contact_confirmed":table_contact_confirmed}
    if not execute:
        return result
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        arm.Arm_serial_servo_write(6,30,1500)
    if output.getvalue().strip():
        raise RuntimeError("Servo SDK reported: "+output.getvalue().strip())
    sleep(1.7)
    final = read_pose(arm)
    result["final"] = final
    print(json.dumps(result), flush=True)
    if max(abs(a-b) for a,b in zip(final[:5],again[:5])) > 3 or abs(final[5]-30)>3:
        raise RuntimeError("Release feedback differs; no further commands sent")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected-start",nargs=6,type=float,required=True)
    parser.add_argument("--table-contact-confirmed",action="store_true")
    parser.add_argument("--execute",action="store_true")
    args = parser.parse_args()
    from Arm_Lib import Arm_Device
    result = release(Arm_Device(),args.expected_start,args.table_contact_confirmed,args.execute)
    if not args.execute:
        print(json.dumps(result),flush=True)


if __name__ == "__main__":
    main()
