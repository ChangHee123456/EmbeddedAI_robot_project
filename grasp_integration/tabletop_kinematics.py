"""Planning only, using tabletop Z=0 and the reported joint/contact geometry.

No camera, hardware imports, servo writes, or force-control claims. Sampling
checks link endpoints and contact-center height, not complete body collision.
"""
import math

from move_observation_pose import plan_steps, validate_pose


def number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(name + " must be a finite number")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(name + " must be finite")
    return value


def geometry_from_profiles(profiles):
    if profiles.get("unit") != "mm":
        raise ValueError("Use mm profiles")
    values = profiles.get("vertical_geometry", {})
    height = number(values.get("joint2_axis_height_from_surface_mm"), "joint2 height")
    contact = number(values.get("joint4_axis_to_jaw_contact_center_mm"), "contact length")
    if height <= 0 or contact <= 0:
        raise ValueError("Measured geometry must be positive")
    return {"joint2_height_mm": height, "contact_length_mm": contact,
            "upper_arm_mm": 82.85, "forearm_mm": 82.85,
            "link_length_source": "provided dofbot_kin.py nominal link lengths"}


def forward(pose, geometry):
    pose = validate_pose(pose)
    azimuth = math.radians(pose[0] - 90)
    angles = [math.radians(90 - pose[i]) for i in (1, 2, 3)]
    theta, radius = 0.0, 0.0
    z = geometry["joint2_height_mm"]
    joints = [[0.0, 0.0, z]]
    lengths = [geometry["upper_arm_mm"], geometry["forearm_mm"],
               geometry["contact_length_mm"]]
    for angle, length in zip(angles, lengths):
        theta += angle
        radius += length * math.sin(theta)
        z += length * math.cos(theta)
        joints.append([radius * math.cos(azimuth), radius * math.sin(azimuth), z])
    return {"tcp_tabletop_xyz_mm": joints[-1], "joint_endpoints_mm": joints,
            "pitch_deg": 90 - math.degrees(theta)}


def check_target(xyz):
    if len(xyz) != 3:
        raise ValueError("Need tabletop XYZ")
    x, y, z = [number(v, "target") for v in xyz]
    if not (0 <= x <= 300 and -260 <= y <= 260 and 5 <= z <= 300):
        raise ValueError("Outside existing configured workspace; no clamping")
    return [x, y, z]


def inverse(xyz, pitch_deg, geometry):
    x, y, z = check_target(xyz)
    pitch_deg = number(pitch_deg, "pitch")
    if not -85 <= pitch_deg <= -20:
        raise ValueError("Use a downward approach pitch")
    phi = math.radians(pitch_deg)
    upper, fore = geometry["upper_arm_mm"], geometry["forearm_mm"]
    wrist_r = math.hypot(x, y) - geometry["contact_length_mm"] * math.cos(phi)
    wrist_z = z - geometry["joint2_height_mm"] - geometry["contact_length_mm"] * math.sin(phi)
    distance = math.hypot(wrist_r, wrist_z)
    if not (10 <= distance <= upper + fore - 1):
        return None
    beta = math.acos(max(-1.0, min(1.0, (upper**2 + distance**2 - fore**2) /
                                             (2 * upper * distance))))
    gamma = math.acos(max(-1.0, min(1.0, (upper**2 + fore**2 - distance**2) /
                                              (2 * upper * fore))))
    theta2 = math.atan2(wrist_r, wrist_z) - beta
    theta3 = math.pi - gamma
    theta4 = math.pi / 2 - phi - theta2 - theta3
    pose = [90 + math.degrees(math.atan2(y, x)), 90 - math.degrees(theta2),
            90 - math.degrees(theta3), 90 - math.degrees(theta4)]
    # Preserve the original Cartesian IK's three-degree joint margin.
    if any(not 3 <= a <= 177 for a in pose):
        return None
    rounded = [int(round(a)) for a in pose]
    # Integer servo commands cannot preserve independently rounded angles.
    # Search the nearby grid and derive wrist angle to retain tool pitch.
    best_error, best = float("inf"), None
    for delta2 in range(-2, 3):
        for delta3 in range(-2, 3):
            s2, s3 = rounded[1] + delta2, rounded[2] + delta3
            s4 = int(round(180 + pitch_deg - s2 - s3))
            candidate = [rounded[0], s2, s3, s4, 90, 30]
            if any(not 3 <= a <= 177 for a in candidate[:4]):
                continue
            predicted = forward(candidate, geometry)["tcp_tabletop_xyz_mm"]
            error = math.sqrt(sum((a - b)**2 for a, b in zip(predicted, xyz)))
            if error < best_error:
                best_error, best = error, candidate
    return best if best_error <= 2 else None


def plan_hover(start_pose, xy, profiles, hover_z_mm=80):
    """Prepare an open-gripper hover and one constant-pitch descent, no execution.

    XY must come from a tabletop anchor, not a raised YOLO box center. This
    does not establish physical XY/TCP accuracy or authorize a grasp command.
    """
    start = validate_pose(start_pose)
    if abs(start[4] - 90) > 2 or abs(start[5] - 30) > 2:
        raise ValueError("Need the recorded neutral wrist and open gripper")
    if len(xy) != 2:
        raise ValueError("Need base XY on the worktable")
    cube = profiles["objects"]["square"]
    height = number(cube.get("measured_height_mm"), "object height")
    grasp = number(cube.get("grasp_height_from_surface_mm"), "grasp height")
    width = number(cube.get("width_at_grasp_height_mm"), "object width")
    hover = number(hover_z_mm, "hover height")
    if not (0 < grasp < height and width > 0 and hover >= height + 30):
        raise ValueError("Need measured size, valid grasp height and hover clearance")
    geometry = geometry_from_profiles(profiles)
    check_target(list(xy) + [hover])
    check_target(list(xy) + [grasp])
    levels = [hover]
    while levels[-1] > grasp:
        levels.append(max(grasp, levels[-1] - 5))
    for pitch in range(-75, -24, 2):
        poses = [inverse(list(xy) + [z], pitch, geometry) for z in levels]
        if any(pose is None for pose in poses):
            continue
        steps = plan_steps(start, poses[0][:5])
        modeled = [forward(pose, geometry) for pose in [start] + steps]
        if any(min(point[2] for point in fk["joint_endpoints_mm"]) < 20
               for fk in modeled):
            continue
        if any(fk["tcp_tabletop_xyz_mm"][2] < height + 30 for fk in modeled):
            continue
        return {"coordinate_frame": "base_xy_tabletop_z", "unit": "mm",
                "geometry": geometry, "start_pose_deg": start,
                "hover_target_xyz_mm": list(xy) + [hover],
                "grasp_target_xyz_mm": list(xy) + [grasp],
                "hover_pose_deg": poses[0], "descent_poses_deg": poses[1:],
                "pitch_deg": pitch, "approach_steps_deg": steps,
                "planning_only": True, "physical_accuracy_verified": False,
                "collision_check_scope": "sampled link endpoints and contact center above flat table only"}
    raise ValueError("No constant-pitch solution with modeled approach clearance")
