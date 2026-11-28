# -*- coding: utf-8 -*-
"""Geometry only: compute upright-object jaw-contact targets in mm.

Python 3.6 compatible. No camera, Arm_Lib, hardware initialization, or motor commands.
An image anchor's physical height must be supplied separately from grasp height.
"""
import math


def _number(value, name):
    if isinstance(value, bool) or value is None:
        raise ValueError(name + " must be a measured finite number in mm")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(name + " must be a finite number")
    if not math.isfinite(result):
        raise ValueError(name + " must be finite")
    return result


def midpoint_height(object_height_mm, surface_z_mm):
    """Return the object's halfway height in the robot's base coordinate system."""
    height = _number(object_height_mm, "object_height_mm")
    surface = _number(surface_z_mm, "surface_z_mm")
    if height <= 0:
        raise ValueError("object_height_mm must be positive")
    return surface + height / 2.0


def explicit_grasp_height(grasp_height_from_surface_mm, surface_z_mm):
    """Convert a user's desired grasp height to base Z; do not halve it again."""
    height = _number(grasp_height_from_surface_mm, "grasp_height_from_surface_mm")
    surface = _number(surface_z_mm, "surface_z_mm")
    if height <= 0:
        raise ValueError("grasp_height_from_surface_mm must be positive")
    return surface + height


def profile_grasp_z(profiles, class_name, pose):
    """Resolve a configured contact Z for a detected class; never infer XY.

    Supports all configured objects, independent of upright_target's narrower
    bottle/cup projection model. Pose must be verified by the caller.
    """
    aliases = {"vita500": "bita500", "paper_cup": "cup"}
    class_name = aliases.get(class_name, class_name)
    if profiles.get("unit") != "mm":
        raise ValueError("Profile units must be mm")
    profile = profiles.get("objects", {}).get(class_name)
    if profile is None:
        raise ValueError("No grasp profile for class " + str(class_name))
    if pose != "upright" or profile.get("pose") != pose:
        raise ValueError("The configured height requires verified upright pose")
    if profile.get("target_policy") != "explicit_grasp_height":
        raise ValueError("An explicit grasp-height policy is required")
    return explicit_grasp_height(profile.get("grasp_height_from_surface_mm"),
                                 profiles.get("surface_z_base_mm"))


def anchor_xy_at_height(H, anchor_uv, camera_center_mm, anchor_z_mm, plane_z_mm):
    """Intersect a pixel ray with a horizontal plane at anchor_z_mm.

    H maps pixels to robot-base XY on plane_z_mm. Camera position and H must
    describe the SAME camera pose, image size, crop, and distortion convention.
    This does not make a generic YOLO box center a known 3D object point.
    """
    if H is None or len(H) != 3 or any(len(row) != 3 for row in H):
        raise ValueError("A calibrated 3x3 pixel-to-plane H is required")
    matrix = [[_number(v, "H") for v in row] for row in H]
    scale = max(abs(v) for row in matrix for v in row)
    if scale == 0:
        raise ValueError("H is singular")
    matrix = [[v / scale for v in row] for row in matrix]
    a, b, c = matrix
    determinant = (a[0] * (b[1] * c[2] - b[2] * c[1])
                   - a[1] * (b[0] * c[2] - b[2] * c[0])
                   + a[2] * (b[0] * c[1] - b[1] * c[0]))
    if abs(determinant) <= 1e-15:
        raise ValueError("H is singular or numerically unusable")
    if anchor_uv is None or len(anchor_uv) != 2:
        raise ValueError("An explicit image anchor [u, v] is required")
    u, v = [_number(value, "anchor_uv") for value in anchor_uv]
    point = [row[0] * u + row[1] * v + row[2] for row in matrix]
    if abs(point[2]) <= 1e-12:
        raise ValueError("Pixel maps to infinity")
    x, y = point[0] / point[2], point[1] / point[2]
    anchor_z = _number(anchor_z_mm, "anchor_z_mm")
    plane_z = _number(plane_z_mm, "plane_z_mm")
    if camera_center_mm is None or len(camera_center_mm) != 3:
        raise ValueError("Measured camera optical center in base mm is required")
    cx, cy, cz = [_number(value, "camera_center_mm") for value in camera_center_mm]
    if cz <= plane_z or anchor_z < plane_z or anchor_z >= cz:
        raise ValueError("Expected an overhead camera and an anchor between plane and camera")
    ratio = (cz - anchor_z) / (cz - plane_z)
    result = (cx + (x - cx) * ratio, cy + (y - cy) * ratio)
    if not all(math.isfinite(value) for value in result):
        raise ValueError("Invalid projection result")
    return result


def upright_target(class_name, measured_height_mm, surface_z_mm, H, anchor_uv,
                   anchor_height_from_surface_mm, camera_center_mm, plane_z_mm,
                   clearance_mm=30.0, grasp_height_from_surface_mm=None):
    """Return a geometric target, never a motion plan or servo command.

    Limited to standing, rotationally symmetric bottle/cup objects. For a verified
    top-center anchor use the measured full height, not half height, in projection.
    The commanded TCP must later be calibrated to the jaw contact center.
    """
    aliases = {"vita500": "bita500", "paper_cup": "cup"}
    class_name = aliases.get(class_name, class_name)
    if class_name not in ("bita500", "cup"):
        raise ValueError("This initial planner only supports upright bita500 and cup")
    height = _number(measured_height_mm, "measured_height_mm")
    surface = _number(surface_z_mm, "surface_z_mm")
    if grasp_height_from_surface_mm is None:
        z_grasp = midpoint_height(height, surface)
    else:
        z_grasp = explicit_grasp_height(grasp_height_from_surface_mm, surface)
        if z_grasp >= surface + height:
            raise ValueError("Grasp height must be below the measured object top")
    anchor_h = _number(anchor_height_from_surface_mm, "anchor_height_from_surface_mm")
    if not 0 <= anchor_h <= height:
        raise ValueError("The anchor height must be within the measured object")
    clearance = _number(clearance_mm, "clearance_mm")
    if clearance <= 0:
        raise ValueError("clearance_mm must be positive")
    x, y = anchor_xy_at_height(H, anchor_uv, camera_center_mm, surface + anchor_h, plane_z_mm)
    return {
        "class_name": class_name,
        "unit": "mm",
        "point_definition": "jaw_contact_center",
        "grasp_center_base_mm": [x, y, z_grasp],
        "approach_center_base_mm": [x, y, surface + height + clearance],
        "object_top_z_mm": surface + height,
        "planning_only": True,
    }
