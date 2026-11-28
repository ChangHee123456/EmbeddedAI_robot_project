import argparse
import math
import sys
import time
import numpy as np
from Arm_Lib import Arm_Device

# DOFBOT URDF link lengths (mm)
Z_BASE = 110.0   # Desk to joint2 axis (66.05 + 41.45 + feet)
L1 = 82.85       # joint2 -> joint3
L2 = 82.85       # joint3 -> joint4
L3 = 170.0       # joint4 -> gripper center

OBS_POSE = [85, 137, 0, 0, 90, 30]


def px_to_robot(u, v, h_path="/home/nano/H.npy"):
    H = np.load(h_path)
    p = H.dot(np.array([float(u), float(v), 1.0], dtype=np.float64))
    return float(p[0] / p[2]), float(p[1] / p[2])


def solve_ik_pitch(x_mm, y_mm, z_mm, pitch_deg):
    """Analytical elbow-up IK for DOFBOT.
    pitch_deg: gripper pitch above horizontal (-90 = straight down, -45 = 45 deg down).
    Returns [s1, s2, s3, s4] or None if unreachable.
    """
    r = math.hypot(x_mm, y_mm)
    dz = z_mm - Z_BASE
    phi = math.radians(pitch_deg)

    r_w = r - L3 * math.cos(phi)
    z_w = dz - L3 * math.sin(phi)
    d = math.hypot(r_w, z_w)

    if d > (L1 + L2 - 1.0) or d < 10.0:
        return None

    alpha = math.atan2(r_w, z_w)
    cos_beta = max(-1.0, min(1.0, (L1 * L1 + d * d - L2 * L2) / (2.0 * L1 * d)))
    beta = math.acos(cos_beta)
    cos_gamma = max(-1.0, min(1.0, (L1 * L1 + L2 * L2 - d * d) / (2.0 * L1 * L2)))
    gamma = math.acos(cos_gamma)

    theta2 = alpha - beta
    theta3_rel = math.pi - gamma
    theta3 = theta2 + theta3_rel
    theta4 = (math.pi / 2.0) - phi
    theta4_rel = theta4 - theta3

    s1 = 90.0 + math.degrees(math.atan2(y_mm, x_mm))
    s2 = 90.0 - math.degrees(theta2)
    s3 = 90.0 - math.degrees(theta3_rel)
    s4 = 90.0 - math.degrees(theta4_rel)

    angles = [s1, s2, s3, s4]
    if any(not (0.0 <= a <= 180.0) for a in angles):
        return None
    return [int(round(a)) for a in angles]


def ik_xyz(x_mm, y_mm, z_mm, pitch_deg=None):
    """Find best downward pitch IK solution for (x_mm, y_mm, z_mm)."""
    if pitch_deg is not None:
        sol = solve_ik_pitch(x_mm, y_mm, z_mm, pitch_deg)
        return (sol, pitch_deg) if sol is not None else (None, None)
    # Search from steepest top-down (-85 deg) to shallower (-25 deg)
    for p in range(-85, -20, 2):
        sol = solve_ik_pitch(x_mm, y_mm, z_mm, p)
        if sol is not None:
            return sol, p
    return None, None


def send6(arm, pose, ms=1500):
    for _ in range(3):
        arm.Arm_serial_servo_write6(*pose, ms)
        time.sleep(0.03)
    time.sleep(ms / 1000.0 + 0.35)


def move_xyz(arm, x_mm, y_mm, z_mm, s5=90, s6=30, ms=1500, pitch_deg=None):
    sol, used_p = ik_xyz(x_mm, y_mm, z_mm, pitch_deg)
    if sol is None:
        raise RuntimeError(
            "Unreachable target: ({:.1f}, {:.1f}, {:.1f}) mm".format(x_mm, y_mm, z_mm)
        )
    pose = sol + [int(s5), int(s6)]
    print("move_xyz({:.1f}, {:.1f}, {:.1f}) pitch={} -> {}".format(
        x_mm, y_mm, z_mm, used_p, pose
    ), flush=True)
    send6(arm, pose, ms)
    return pose


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--px", nargs=2, type=float, help="Target pixel u v")
    parser.add_argument("--xyz", nargs=3, type=float, help="Target robot x y z in mm")
    parser.add_argument("--pick", action="store_true", help="Hover -> descend -> grip -> lift -> return")
    parser.add_argument("--grip-z", type=float, default=20.0, help="Grip height in mm")
    parser.add_argument("--hover-z", type=float, default=80.0, help="Hover height in mm")
    parser.add_argument("--grip-close", type=int, default=135, help="Closed gripper angle")
    parser.add_argument("--dry-run", action="store_true", help="Print IK only without moving")
    args = parser.parse_args()

    if args.px:
        x_mm, y_mm = px_to_robot(args.px[0], args.px[1])
        z_mm = args.grip_z
        print("px ({:.1f}, {:.1f}) -> robot ({:.1f}, {:.1f}) mm".format(
            args.px[0], args.px[1], x_mm, y_mm
        ), flush=True)
    elif args.xyz:
        x_mm, y_mm, z_mm = args.xyz
    else:
        parser.error("Provide --px u v or --xyz x y z")

    sol_hover, p_hover = ik_xyz(x_mm, y_mm, args.hover_z)
    sol_grip, p_grip = ik_xyz(x_mm, y_mm, z_mm)
    print("IK hover (z={}): sol={} pitch={}".format(args.hover_z, sol_hover, p_hover), flush=True)
    print("IK grip  (z={}): sol={} pitch={}".format(z_mm, sol_grip, p_grip), flush=True)

    if args.dry_run:
        return

    if sol_hover is None or sol_grip is None:
        print("ABORT: target out of reach")
        sys.exit(1)

    arm = Arm_Device()
    time.sleep(0.1)

    if args.pick:
        # 1. Hover above object (gripper open)
        move_xyz(arm, x_mm, y_mm, args.hover_z, s5=90, s6=30, ms=1800)
        # 2. Descend to object
        grip_pose = move_xyz(arm, x_mm, y_mm, z_mm, s5=90, s6=30, ms=1200)
        # 3. Close gripper
        grip_pose[5] = args.grip_close
        print("Closing gripper ->", grip_pose, flush=True)
        send6(arm, grip_pose, 800)
        # 4. Lift up
        move_xyz(arm, x_mm, y_mm, args.hover_z, s5=90, s6=args.grip_close, ms=1200)
        time.sleep(1.5)
        # 5. Put back down & release
        down_pose = move_xyz(arm, x_mm, y_mm, z_mm + 5.0, s5=90, s6=args.grip_close, ms=1200)
        down_pose[5] = 30
        print("Opening gripper ->", down_pose, flush=True)
        send6(arm, down_pose, 800)
        # 6. Retreat up & return to observation pose
        move_xyz(arm, x_mm, y_mm, args.hover_z, s5=90, s6=30, ms=1000)
        print("Returning to OBS_POSE ->", OBS_POSE, flush=True)
        send6(arm, OBS_POSE, 1800)
    else:
        move_xyz(arm, x_mm, y_mm, z_mm, s5=90, s6=30, ms=1800)


if __name__ == "__main__":
    main()
