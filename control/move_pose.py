import sys
import time
from Arm_Lib import Arm_Device

SERVO_MAX = [180, 180, 180, 180, 270, 180]


def main():
    if len(sys.argv) < 7:
        print("Usage: python3 move_pose.py s1 s2 s3 s4 s5 s6 [ms]")
        sys.exit(1)

    target = [int(x) for x in sys.argv[1:7]]
    ms = int(sys.argv[7]) if len(sys.argv) > 7 else 2500

    for i, (angle, hi) in enumerate(zip(target, SERVO_MAX), start=1):
        if not (0 <= angle <= hi):
            print("abort: servo {} angle {} out of range [0, {}]".format(i, angle, hi))
            sys.exit(1)

    arm = Arm_Device()
    time.sleep(0.1)
    before = [arm.Arm_serial_servo_read(i) for i in range(1, 7)]
    print("before:", before, flush=True)

    for _ in range(3):
        arm.Arm_serial_servo_write6(*target, ms)
        time.sleep(0.05)

    time.sleep(ms / 1000.0 + 0.5)
    after = [arm.Arm_serial_servo_read(i) for i in range(1, 7)]
    print("after:", after, flush=True)

    if any(n is None or abs(n - t) > 5 for n, t in zip(after, target)):
        print("WARN: target not reached", target)
        sys.exit(2)


if __name__ == "__main__":
    main()
