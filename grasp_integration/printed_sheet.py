# -*- coding: utf-8 -*-
"""Robot-base XY of marker centers in the original landscape A4 PDF.

Pure geometry only: no camera, robot, NumPy, or filesystem access. The origin
of the sheet frame is the center of its near edge. Its +X points away from
that edge into the sheet; +Y points left when viewed from the robot. Positive
yaw is the standard counterclockwise rotation in robot-base XY.

The PDF dimensions assume actual-size (100 percent) printing. Calculating
coordinates does not verify that scale, the measured placement, or a grasp.
"""
import math


# Local marker centers (mm), keyed by the IDs printed in calib_sheet_A4.pdf.
MARKER_LOCAL_XY_MM = {
    0: (27.0, 86.5),
    1: (183.0, 86.5),
    2: (183.0, -86.5),
    3: (27.0, -86.5),
}


def _finite_number(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(field + " must be a finite number, not a boolean")
    try:
        result = float(value)
    except (OverflowError, ValueError):
        raise ValueError(field + " must be finite")
    if not math.isfinite(result):
        raise ValueError(field + " must be finite")
    return result


def marker_centers(placement):
    """Return {int marker_id: [base_x_mm, base_y_mm]} without mutating input.

    Required fields: unit='mm', near_edge_x_mm, near_edge_center_y_mm, yaw_deg.
    near_edge_x_mm is the non-negative X of the near-edge center measured from
    the base rotation-axis origin, not from the front of the robot housing.
    Verification flags, when supplied, must be booleans; they are never changed
    or inferred by this function. It does not apply an assumed 100 mm offset
    to an existing camera calibration or authorize robot motion.
    """
    if not isinstance(placement, dict):
        raise ValueError("placement must be a dictionary")
    if placement.get("unit") != "mm":
        raise ValueError("placement unit must be mm")
    near_x = _finite_number(placement.get("near_edge_x_mm"), "near_edge_x_mm")
    near_y = _finite_number(placement.get("near_edge_center_y_mm"),
                            "near_edge_center_y_mm")
    yaw = _finite_number(placement.get("yaw_deg"), "yaw_deg")
    if near_x < 0:
        raise ValueError("near_edge_x_mm must not be negative")
    for field in ("placement_verified", "print_scale_verified"):
        if field in placement and not isinstance(placement[field], bool):
            raise ValueError(field + " must be a boolean")
    angle = math.radians(math.fmod(yaw, 360.0))
    cosine, sine = math.cos(angle), math.sin(angle)
    centers = {}
    for marker_id, (local_x, local_y) in MARKER_LOCAL_XY_MM.items():
        centers[marker_id] = [near_x + cosine * local_x - sine * local_y,
                              near_y + sine * local_x + cosine * local_y]
    return centers
