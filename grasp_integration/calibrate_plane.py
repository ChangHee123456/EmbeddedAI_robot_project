# -*- coding: utf-8 -*-
"""Fit a measured tabletop plane without A4/ArUco, camera capture, or motors.

Python 3.6 + NumPy. Correspondences may come from separate still images ONLY
when camera/arm pose, resolution, crop, and distortion convention are unchanged.
The result is a draft plane calibration, never a robot motion authorization.
"""
import argparse
import json
import math


def _finite(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(name + " must be a finite number")
    if not math.isfinite(value):
        raise ValueError(name + " must be finite")
    return float(value)


def _pair(value, name):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(name + " must contain two measured numbers")
    return [_finite(v, name) for v in value]


def _normalize(points, np):
    center = points.mean(axis=0)
    spread = np.linalg.norm(points - center, axis=1).mean()
    if spread <= 1e-9:
        raise ValueError("Reference points must be distinct and spread over the workspace")
    scale = math.sqrt(2.0) / spread
    transform = np.array([[scale, 0, -scale * center[0]],
                          [0, scale, -scale * center[1]], [0, 0, 1]])
    return (points - center) * scale, transform


def _fit_homography(pixels, world, np):
    px, tp = _normalize(pixels, np)
    xy, tw = _normalize(world, np)
    for values in (px, xy):
        if np.linalg.matrix_rank(np.column_stack((values, np.ones(len(values))))) < 3:
            raise ValueError("Reference points must not lie on one straight line")
    rows = []
    for (u, v), (x, y) in zip(px, xy):
        rows.extend(([-u, -v, -1, 0, 0, 0, x*u, x*v, x],
                     [0, 0, 0, -u, -v, -1, y*u, y*v, y]))
    matrix = np.array(rows, dtype=float)
    if np.linalg.matrix_rank(matrix) < 8:
        raise ValueError("Point arrangement cannot determine a homography")
    _, _, vt = np.linalg.svd(matrix, full_matrices=True)
    H = np.linalg.inv(tw).dot(vt[-1].reshape(3, 3)).dot(tp)
    scale = np.max(np.abs(H))
    if not math.isfinite(float(scale)) or scale <= 0:
        raise ValueError("Invalid homography")
    H = H / scale
    if np.linalg.matrix_rank(H) < 3:
        raise ValueError("Singular homography")
    return H


def _errors(H, points, np):
    errors = []
    for point in points:
        u, v = point["pixel_uv"]
        prediction = H.dot([u, v, 1.0])
        if abs(prediction[2]) <= 1e-12:
            raise ValueError("A point projects to infinity")
        xy = prediction[:2] / prediction[2]
        error = float(np.linalg.norm(xy - point["base_xy_mm"]))
        if not math.isfinite(error):
            raise ValueError("Invalid projection error")
        errors.append({"id": point["id"], "error_mm": error})
    return errors


def calibrate(spec):
    """Return JSON-serializable draft H and independent check-point errors."""
    import numpy as np

    if spec.get("unit") != "mm" or spec.get("coordinate_frame") != "robot_base":
        raise ValueError("Use measured robot_base coordinates in mm")
    pose = spec.get("observation_pose_id")
    if not isinstance(pose, str) or not pose.strip():
        raise ValueError("Record the unchanged camera/arm observation pose")
    if spec.get("camera_fixed_during_samples") is not True:
        raise ValueError("Confirm camera was fixed for every sample")
    convention = spec.get("pixel_convention")
    if convention not in ("raw", "undistorted"):
        raise ValueError("Specify raw or undistorted pixel convention")
    size = _pair(spec.get("image_size_px"), "image_size_px")
    if any(v <= 0 or v != int(v) for v in size):
        raise ValueError("Image width and height must be positive integers")
    plane = _finite(spec.get("reference_plane_z_base_mm"), "reference_plane_z_base_mm")
    tolerance = _finite(spec.get("max_check_error_mm"), "max_check_error_mm")
    if tolerance <= 0:
        raise ValueError("Choose a positive check error tolerance for this setup")
    points = spec.get("points")
    if not isinstance(points, list):
        raise ValueError("Measured point pairs are required")
    groups = {"fit": [], "check": []}
    ids, pixels, worlds = set(), set(), set()
    for item in points:
        point = dict(item)
        name = point.get("id")
        if not isinstance(name, str) or not name.strip() or name in ids:
            raise ValueError("Each point needs a unique non-empty id")
        ids.add(name)
        role = point.get("role")
        if role not in groups:
            raise ValueError("Point role must be fit or check")
        point["pixel_uv"] = _pair(point.get("pixel_uv"), name + " pixel_uv")
        point["base_xy_mm"] = _pair(point.get("base_xy_mm"), name + " base_xy_mm")
        u, v = point["pixel_uv"]
        if not (0 <= u < size[0] and 0 <= v < size[1]):
            raise ValueError("Pixel outside recorded image dimensions")
        uv, xy = tuple(point["pixel_uv"]), tuple(point["base_xy_mm"])
        if uv in pixels or xy in worlds:
            raise ValueError("Use distinct locations, including independent check points")
        pixels.add(uv)
        worlds.add(xy)
        groups[role].append(point)
    if len(groups["fit"]) < 4:
        raise ValueError("At least four non-collinear fit points are required")
    H = _fit_homography(np.array([p["pixel_uv"] for p in groups["fit"]]),
                        np.array([p["base_xy_mm"] for p in groups["fit"]]), np)
    fit = _errors(H, groups["fit"], np)
    checks = _errors(H, groups["check"], np)
    fit_passed = max(p["error_mm"] for p in fit) <= tolerance
    check_passed = (len(checks) >= 2 and
                    max(p["error_mm"] for p in checks) <= tolerance)
    return {"unit": "mm", "coordinate_frame": "robot_base",
            "observation_pose_id": pose, "image_size_px": [int(v) for v in size],
            "pixel_convention": convention, "reference_plane_z_base_mm": plane,
            "H_pixel_to_plane_mm": H.tolist(), "fit_errors_mm": fit,
            "check_errors_mm": checks, "max_check_error_mm": tolerance,
            "plane_checks_passed": bool(fit_passed and check_passed),
            "validated": False, "planning_only": True,
            "camera_optical_center_base_mm": None,
            "notes": ["Plane checks do not validate TCP, height correction, reach, or motion.",
                      "Use only the recorded camera pose and image convention.",
                      "Do not use a detector box center as a known 3D anchor."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("points", help="JSON containing measured pixel/base pairs")
    parser.add_argument("--output", required=True, help="New draft calibration JSON")
    args = parser.parse_args()
    with open(args.points, encoding="utf-8") as source:
        result = calibrate(json.load(source))
    # Never overwrite a previous calibration silently.
    with open(args.output, "x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2, allow_nan=False)
        output.write("\n")
    print("Draft saved. Plane checks passed:", result["plane_checks_passed"])
    print("Robot calibration validated: False; no camera or motors were opened.")


if __name__ == "__main__":
    main()
