"""Draft a tabletop mapping from a saved image of the supplied landscape A4.

Python 3.6 + NumPy + OpenCV. Opens no camera, robot, or existing calibration.
Estimated sheet placement produces estimated base coordinates, never validated
robot calibration. Four fitted centers do not supply independent check points.
"""
import argparse
import hashlib
import json
import math

from printed_sheet import marker_centers


def build_draft(report, placement, observation_pose_id, pixel_convention="raw"):
    """Return a draft from an inspector report; never validate robot geometry."""
    import numpy as np
    from calibrate_plane import _errors, _fit_homography

    if not isinstance(observation_pose_id, str) or not observation_pose_id.strip():
        raise ValueError("Record the unchanged camera observation pose")
    if pixel_convention not in ("raw", "undistorted"):
        raise ValueError("Specify raw or undistorted pixel convention")
    size = report.get("image_size_px")
    if (not isinstance(size, list) or len(size) != 2 or
            any(isinstance(v, bool) or not isinstance(v, int) or v <= 0
                for v in size)):
        raise ValueError("Image dimensions must be positive integer pixels")
    if report.get("all_four_visible_with_margin") is not True:
        raise ValueError("Four complete, distinct markers with margin are required")
    markers = report.get("markers")
    if not isinstance(markers, list) or len(markers) != 4:
        raise ValueError("Duplicate or missing marker detections")
    minimum_margin = report.get("minimum_margin_px")
    if (isinstance(minimum_margin, bool) or
            not isinstance(minimum_margin, (int, float)) or
            not math.isfinite(minimum_margin) or minimum_margin <= 0):
        raise ValueError("A positive image margin is required")
    world = marker_centers(placement)
    points, ids, seen_pixels = [], set(), set()
    for marker in markers:
        marker_id = marker.get("id")
        if (isinstance(marker_id, bool) or not isinstance(marker_id, int) or
                marker_id not in world or marker_id in ids):
            raise ValueError("Each of IDs 0, 1, 2, 3 must occur exactly once")
        ids.add(marker_id)
        margin = marker.get("margin_px")
        if (isinstance(margin, bool) or not isinstance(margin, (int, float)) or
                not math.isfinite(margin) or margin < minimum_margin or
                marker.get("with_margin") is not True):
            raise ValueError("Marker is too close to the image edge")
        uv = marker.get("center_uv")
        if (not isinstance(uv, list) or len(uv) != 2 or
                any(isinstance(v, bool) or not isinstance(v, (int, float)) or
                    not math.isfinite(v) for v in uv)):
            raise ValueError("Marker centers must be finite pixel pairs")
        if not (0 <= uv[0] < size[0] and 0 <= uv[1] < size[1]):
            raise ValueError("Marker center outside image")
        if tuple(uv) in seen_pixels:
            raise ValueError("Marker centers must be distinct")
        seen_pixels.add(tuple(uv))
        points.append({"id": str(marker_id), "pixel_uv": list(uv),
                       "base_xy_mm": world[marker_id]})
    # IDs follow the sheet perimeter. Reject crossed/concave correspondences:
    # four arbitrary pairs can fit perfectly while producing a false mapping.
    by_id = {int(p["id"]): p["pixel_uv"] for p in points}
    quad = [by_id[i] for i in range(4)]
    crosses = []
    for i in range(4):
        a, b, c = quad[i], quad[(i + 1) % 4], quad[(i + 2) % 4]
        crosses.append((b[0] - a[0]) * (c[1] - b[1]) -
                       (b[1] - a[1]) * (c[0] - b[0]))
    epsilon = 1e-8 * max(size) ** 2
    if not (all(v > epsilon for v in crosses) or
            all(v < -epsilon for v in crosses)):
        raise ValueError("Marker IDs must form a convex perimeter in sheet order")
    H = _fit_homography(np.asarray([p["pixel_uv"] for p in points], dtype=float),
                        np.asarray([p["base_xy_mm"] for p in points], dtype=float), np)
    if not np.isfinite(H).all():
        raise ValueError("Non-finite homography")
    denominators = [float(H[2].dot([p[0], p[1], 1.0])) for p in quad]
    if not (all(v > 1e-12 for v in denominators) or
            all(v < -1e-12 for v in denominators)):
        raise ValueError("Mapping crosses infinity inside the marker perimeter")
    return {
        "unit": "mm", "coordinate_frame": "robot_base_estimate",
        "observation_pose_id": observation_pose_id,
        "image_size_px": size, "pixel_convention": pixel_convention,
        "H_pixel_to_estimated_base_plane_mm": H.tolist(),
        "sheet_placement": placement,
        "fit_points": points, "fit_errors_mm": _errors(H, points, np),
        "check_errors_mm": [], "plane_checks_passed": False,
        "reference_plane_z_base_mm": None,
        "camera_optical_center_base_mm": None,
        "validated": False, "planning_only": True,
        "notes": [
            "Placement and print scale require independent physical measurement.",
            "Four fitted marker centers are not independent accuracy checks.",
            "Use the same camera pose, resolution, crop and pixel convention.",
            "Tabletop mapping does not correct an elevated object anchor.",
            "TCP, height correction, reach and motion remain unverified.",
            "Do not add the sheet translation again to mapped coordinates."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Saved frame in the stated pixel convention")
    parser.add_argument("--placement", required=True, help="Sheet placement JSON")
    parser.add_argument("--pose-id", required=True, help="Recorded observation pose")
    parser.add_argument("--pixel-convention", choices=("raw", "undistorted"), default="raw")
    parser.add_argument("--margin-px", type=int, default=12)
    parser.add_argument("--output", required=True, help="New draft JSON file")
    args = parser.parse_args()
    if args.margin_px <= 0:
        parser.error("margin must be positive")
    import cv2
    from inspect_printed_markers import inspect

    with open(args.image, "rb") as source:
        image_bytes = source.read()
    # Decode exactly the bytes whose hash is recorded, not a second file read.
    import numpy as np
    image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None or not image.size:
        parser.error("cannot load saved image")
    with open(args.placement, encoding="utf-8") as source:
        placement = json.load(source)
    result = build_draft(inspect(image, args.margin_px), placement,
                         args.pose_id, args.pixel_convention)
    result["source_image"] = args.image
    result["source_image_sha256"] = hashlib.sha256(image_bytes).hexdigest()
    with open(args.output, "x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2, allow_nan=False)
        output.write("\n")
    print("Draft saved:", args.output)
    print("Estimated base XY only; independent checks and robot calibration pending.")


if __name__ == "__main__":
    main()
