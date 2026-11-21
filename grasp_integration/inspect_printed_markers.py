"""Inspect a saved frame for the four markers in the supplied landscape PDF.

Read-only camera/hardware operation: opens an image file only. OpenCV + NumPy,
including OpenCV 4.1 without cv2.aruco and Python 3.6, are sufficient. These
templates were extracted from calib_sheet_A4.pdf, not calib_mat.png.
"""
import argparse
import json

import cv2
import numpy as np


# 0 = black, 1 = white. Includes the one-cell black frame (6 x 6 total).
TEMPLATES = {
    0: ["000000", "010110", "001010", "000110", "000100", "000000"],
    1: ["000000", "000000", "011110", "010010", "010100", "000000"],
    2: ["000000", "000110", "000110", "000100", "011010", "000000"],
    3: ["000000", "010010", "010010", "001000", "001100", "000000"],
}


def ordered_corners(points):
    points = np.asarray(points, dtype=np.float32).reshape(4, 2)
    center = points.mean(axis=0)
    angle = np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0])
    points = points[np.argsort(angle)]
    return np.roll(points, -int(np.argmin(points.sum(axis=1))), axis=0)


def inspect(image, margin_px=12, max_bit_errors=1):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape
    reference = {i: np.array([[int(c) for c in row] for row in rows],
                              dtype=np.uint8)
                 for i, rows in TEMPLATES.items()}
    thresholds = [cv2.threshold(gray, 0, 255,
                               cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1],
                  cv2.adaptiveThreshold(gray, 255,
                                        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                        cv2.THRESH_BINARY_INV, 31, 7)]
    candidates = []
    for binary in thresholds:
        contours = cv2.findContours(binary, cv2.RETR_LIST,
                                    cv2.CHAIN_APPROX_SIMPLE)[-2]
        for contour in contours:
            area = abs(float(cv2.contourArea(contour)))
            if area < 250 or area > width * height * 0.4:
                continue
            perimeter = cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, 0.03 * perimeter, True)
            if len(approx) != 4 or not cv2.isContourConvex(approx):
                continue
            corners = ordered_corners(approx)
            edges = np.linalg.norm(corners - np.roll(corners, 1, axis=0), axis=1)
            if float(edges.min()) < 14 or float(edges.max() / edges.min()) > 8:
                continue
            destination = np.float32([[0, 0], [119, 0], [119, 119], [0, 119]])
            transform = cv2.getPerspectiveTransform(corners, destination)
            patch = cv2.warpPerspective(gray, transform, (120, 120))
            cell_image = cv2.threshold(patch, 0, 255,
                                       cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
            bits = np.array([[int(np.mean(cell_image[r*20+5:r*20+15,
                                                     c*20+5:c*20+15]) > 127)
                              for c in range(6)] for r in range(6)],
                            dtype=np.uint8)
            border_white = int(bits[0].sum() + bits[-1].sum() +
                               bits[1:-1, 0].sum() + bits[1:-1, -1].sum())
            if border_white:
                continue
            scores = sorted((int(np.count_nonzero(bits != np.rot90(template, k))),
                             marker_id, k)
                            for marker_id, template in reference.items()
                            for k in range(4))
            best = scores[0]
            next_other = min(score[0] for score in scores if score[1] != best[1])
            if best[0] > max_bit_errors or next_other - best[0] < 2:
                continue
            distance = float(min(corners[:, 0].min(), corners[:, 1].min(),
                                 width - 1 - corners[:, 0].max(),
                                 height - 1 - corners[:, 1].max()))
            # Projective center: averaging the four image corners is biased
            # under perspective. This projects the marker-plane center instead.
            projected = np.linalg.inv(transform).dot([59.5, 59.5, 1.0])
            center = projected[:2] / projected[2]
            item = {"id": int(best[1]), "bit_errors": int(best[0]),
                    "margin_px": distance, "with_margin": distance >= margin_px,
                    "center_uv": [float(v) for v in center],
                    "corners_uv": corners.tolist(), "area_px": area}
            # Otsu/adaptive thresholds commonly find the same outer square.
            duplicate = next((p for p in candidates
                              if p["id"] == item["id"] and
                              np.linalg.norm(np.array(p["center_uv"]) - center) < 12),
                             None)
            if duplicate is None:
                candidates.append(item)
            elif (item["bit_errors"], -area) < (duplicate["bit_errors"],
                                               -duplicate["area_px"]):
                candidates.remove(duplicate)
                candidates.append(item)
    candidates.sort(key=lambda p: p["id"])
    visible = sorted(set(p["id"] for p in candidates if p["with_margin"]))
    counts = {i: sum(p["id"] == i for p in candidates) for i in range(4)}
    unambiguous = all(counts[i] == 1 for i in range(4))
    return {"image_size_px": [width, height], "minimum_margin_px": margin_px,
            "visible_ids_with_margin": visible,
            "all_four_visible_with_margin": visible == [0, 1, 2, 3] and unambiguous,
            "markers": candidates,
            "note": "Visibility only; does not validate robot XY, print scale, or motion."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Saved original camera image")
    parser.add_argument("--margin-px", type=int, default=12)
    parser.add_argument("--annotated", help="Optional output image with marker outlines")
    args = parser.parse_args()
    if args.margin_px < 1:
        parser.error("margin must be positive")
    image = cv2.imread(args.image)
    if image is None:
        parser.error("cannot load image")
    result = inspect(image, args.margin_px)
    if args.annotated:
        for point in result["markers"]:
            corners = np.array(point["corners_uv"], dtype=np.int32)
            color = (0, 200, 0) if point["with_margin"] else (0, 0, 255)
            cv2.polylines(image, [corners], True, color, 2)
            center = tuple(int(round(v)) for v in point["center_uv"])
            cv2.putText(image, "id%d" % point["id"], center,
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
        if not cv2.imwrite(args.annotated, image):
            raise IOError("cannot save annotated image")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
