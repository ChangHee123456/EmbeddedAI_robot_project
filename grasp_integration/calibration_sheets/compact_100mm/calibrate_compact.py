"""Fit a NEW candidate from a saved raw frame of the compact A4 sheet.

Python 3.6+. No motor commands, camera opening, or active-calibration replacement.
The six --pose values must describe the unchanged pose of this saved image.
"""
import argparse
import datetime
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def fit(image, layout, inspect, cv2, np, margin=12):
    report = inspect(image, margin)
    if not report["all_four_visible_with_margin"]:
        raise ValueError("Need exactly one complete ID0, ID1, ID2, ID3 with image margin; found %s" %
                         report["visible_ids_with_margin"])
    by_id = {m["id"]: m for m in report["markers"]}
    px = np.float64([by_id[i]["center_uv"] for i in range(4)])
    world = np.float64([layout["marker_world_centers_mm"][str(i)] for i in range(4)])
    area = [float(np.cross(px[(i+1) % 4]-px[i], px[(i+2) % 4]-px[(i+1) % 4]))
            for i in range(4)]
    if not (all(v > 1 for v in area) or all(v < -1 for v in area)):
        raise ValueError("Marker IDs must form a convex perimeter in order 0,1,2,3")
    H, _ = cv2.findHomography(px, world)
    if H is None or not np.isfinite(H).all() or np.linalg.matrix_rank(H) != 3:
        raise ValueError("Invalid homography")
    denominators = np.c_[px, np.ones(4)].dot(H[2])
    if not (all(denominators > 1e-9) or all(denominators < -1e-9)):
        raise ValueError("Mapping crosses infinity inside the marker perimeter")
    sides = {}
    for i in range(4):
        corners = np.float64(by_id[i]["corners_uv"])
        mapped = np.c_[corners, np.ones(4)].dot(H.T)
        if np.any(abs(mapped[:, 2]) < 1e-9):
            raise ValueError("Invalid mapped marker corner")
        mapped = mapped[:, :2]/mapped[:, 2:3]
        sides[str(i)] = [float(np.linalg.norm(mapped[k]-mapped[(k+1) % 4])) for k in range(4)]
    worst = max(abs(s-layout["marker_black_side_mm"]) for group in sides.values() for s in group)
    if worst > 3.0:
        raise ValueError("Marker side/layout mismatch: maximum %.2f mm deviation. Check that the COMPACT sheet is used." % worst)
    return H, report, sides


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Saved raw image, captured while arm was stationary")
    parser.add_argument("--pose", nargs=6, type=float, required=True,
                        help="Measured servo 1..6 at image capture; records only, does not move")
    parser.add_argument("--out", required=True, help="NEW candidate directory (must not exist)")
    parser.add_argument("--marker-lib", default=os.path.dirname(os.path.dirname(HERE)))
    args = parser.parse_args()
    import cv2
    import numpy as np
    if not all(np.isfinite(v) and 0 <= v <= [180,180,180,180,270,180][i]
               for i, v in enumerate(args.pose)):
        parser.error("Invalid measured servo angles")
    if os.path.lexists(args.out):
        parser.error("Output already exists; choose a NEW candidate directory")
    sys.path.insert(0, os.path.expanduser(args.marker_lib))
    from inspect_printed_markers import inspect
    with open(os.path.join(HERE, "layout.json"), encoding="utf-8") as source:
        layout = json.load(source)
    with open(args.image, "rb") as source:
        image_bytes = source.read()
    image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        parser.error("Cannot read image")
    try:
        H, report, sides = fit(image, layout, inspect, cv2, np)
    except ValueError as error:
        parser.error(str(error))
    info = dict(time=datetime.datetime.now().isoformat(), method="compact A4: four marker centers",
                layout=layout["name"], image=os.path.abspath(args.image),
                source_image_sha256=hashlib.sha256(image_bytes).hexdigest(),
                image_size=report["image_size_px"], look_pose=args.pose,
                world_mm=layout["marker_world_centers_mm"],
                pixel={str(m["id"]): m["center_uv"] for m in report["markers"]},
                marker_side_mm=sides, H=H.tolist(), validated=False,
                print_scale_physically_verified=False, sheet_placement_physically_verified=False,
                independent_robot_xy_checks_passed=False, active_calibration_replaced=False)
    os.makedirs(args.out)
    np.save(os.path.join(args.out, "H.npy"), H)
    with open(os.path.join(args.out, "calib.json"), "w", encoding="utf-8") as output:
        json.dump(info, output, ensure_ascii=False, indent=2, allow_nan=False)
    for marker in report["markers"]:
        corners = np.int32(marker["corners_uv"])
        cv2.polylines(image, [corners], True, (0,200,0), 2)
        center = tuple(int(round(v)) for v in marker["center_uv"])
        cv2.putText(image, "ID%d" % marker["id"], center, cv2.FONT_HERSHEY_SIMPLEX, .6, (0,0,255), 2)
    if not cv2.imwrite(os.path.join(args.out, "calib_annot.jpg"), image):
        raise IOError("Cannot save annotation")
    print("CANDIDATE_SAVED="+os.path.abspath(args.out))
    print("Print scale, physical placement and independent robot XY checks are still required.")


if __name__ == "__main__":
    main()
