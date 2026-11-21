import argparse
import json
import os
import sys
import urllib.request
import cv2
import numpy as np

# Base marker centers (mm) when sheet front edge is at x = 100 mm, centered at y = 0
BASE_MARKERS_MM = {
    0: (127.0, 86.5),
    1: (283.0, 86.5),
    2: (283.0, -86.5),
    3: (127.0, -86.5),
}


def grab_frame(url="http://127.0.0.1:5000/video_feed"):
    req = urllib.request.urlopen(url, timeout=5)
    data = b""
    for _ in range(300):
        chunk = req.read(4096)
        if not chunk:
            break
        data += chunk
        a = data.find(b"\xff\xd8")
        b = data.find(b"\xff\xd9", a + 2) if a != -1 else -1
        if a != -1 and b != -1:
            jpg = data[a : b + 2]
            img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                req.close()
                return img
    req.close()
    raise RuntimeError("Failed to capture frame from " + url)


def order_quad(pts):
    pts = np.array(pts, dtype=np.float32).reshape(4, 2)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    return np.array(
        [
            pts[np.argmin(s)],  # top-left
            pts[np.argmin(d)],  # top-right
            pts[np.argmax(s)],  # bottom-right
            pts[np.argmax(d)],  # bottom-left
        ],
        dtype=np.float32,
    )


def detect_markers_fallback(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    # Adaptive threshold finds dark marker squares cleanly under uneven lighting
    th = cv2.adaptiveThreshold(
        blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 10
    )
    res = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = res[0] if len(res) == 2 else res[1]

    candidates = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < 1200 or area > 25000:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.04 * peri, True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue

        quad = order_quad(approx)
        # Refine corners to subpixel accuracy
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.01)
        quad = cv2.cornerSubPix(gray, quad, (5, 5), (-1, -1), criteria)

        # Warp to 60x60 (6x6 cells of 10x10 px) and verify 1-cell black border + white inner bits
        dst = np.array([[0, 0], [60, 0], [60, 60], [0, 60]], dtype=np.float32)
        M = cv2.getPerspectiveTransform(quad, dst)
        warp = cv2.warpPerspective(gray, M, (60, 60))
        _, bw = cv2.threshold(warp, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        grid = np.zeros((6, 6), dtype=np.uint8)
        for r in range(6):
            for c in range(6):
                cell = bw[r * 10 + 2 : r * 10 + 8, c * 10 + 2 : c * 10 + 8]
                grid[r, c] = 1 if np.mean(cell) > 127 else 0

        border_sum = (
            grid[0, :].sum()
            + grid[5, :].sum()
            + grid[1:5, 0].sum()
            + grid[1:5, 5].sum()
        )
        inner_sum = grid[1:5, 1:5].sum()
        if border_sum <= 1 and 3 <= inner_sum <= 12:
            # Intersection of diagonals = true projective center of the square!
            p0, p1, p2, p3 = quad
            a1 = p2[1] - p0[1]
            b1 = p0[0] - p2[0]
            c1 = a1 * p0[0] + b1 * p0[1]
            a2 = p3[1] - p1[1]
            b2 = p1[0] - p3[0]
            c2 = a2 * p1[0] + b2 * p1[1]
            det = a1 * b2 - a2 * b1
            if abs(det) < 1e-6:
                center = quad.mean(axis=0)
            else:
                center = np.array(
                    [(b2 * c1 - b1 * c2) / det, (a1 * c2 - a2 * c1) / det],
                    dtype=np.float32,
                )
            candidates.append((center, quad, area))

    if len(candidates) != 4:
        raise RuntimeError(
            "Expected 4 ArUco markers, found {}".format(len(candidates))
        )

    # Sort by y (top 2 vs bottom 2), then by x (left vs right)
    # In DOFBOT view (top = +x, left = +y):
    # top-left = id 1, top-right = id 2, bottom-left = id 0, bottom-right = id 3
    candidates.sort(key=lambda item: item[0][1])
    top2 = sorted(candidates[:2], key=lambda item: item[0][0])
    bot2 = sorted(candidates[2:], key=lambda item: item[0][0])

    return {
        1: (top2[0][0], top2[0][1]),
        2: (top2[1][0], top2[1][1]),
        0: (bot2[0][0], bot2[0][1]),
        3: (bot2[1][0], bot2[1][1]),
    }


def px_to_robot(H, u, v):
    pt = np.array([u, v, 1.0], dtype=np.float64)
    res = H.dot(pt)
    return float(res[0] / res[2]), float(res[1] / res[2])


def robot_to_px(H_inv, x, y):
    pt = np.array([x, y, 1.0], dtype=np.float64)
    res = H_inv.dot(pt)
    return float(res[0] / res[2]), float(res[1] / res[2])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sheet-x", type=float, default=250.0, help="Sheet front edge distance from base in mm")
    parser.add_argument("--obs-pose", default="85,137,0,0,90,30", help="Observation servo pose")
    args = parser.parse_args()

    offset_x = args.sheet_x - 100.0
    img = grab_frame()

    markers = detect_markers_fallback(img)

    src_pts = []
    dst_pts = []
    marker_info = {}
    for mid in (0, 1, 2, 3):
        center, quad = markers[mid]
        wx = BASE_MARKERS_MM[mid][0] + offset_x
        wy = BASE_MARKERS_MM[mid][1]
        src_pts.append([float(center[0]), float(center[1])])
        dst_pts.append([wx, wy])
        marker_info[str(mid)] = {
            "px": [round(float(center[0]), 2), round(float(center[1]), 2)],
            "robot_mm": [wx, wy],
        }
        print("ID {}: px=({:.2f}, {:.2f}) -> robot=({:.1f}, {:.1f}) mm".format(
            mid, center[0], center[1], wx, wy
        ))

    src_arr = np.array(src_pts, dtype=np.float64)
    dst_arr = np.array(dst_pts, dtype=np.float64)
    H, _ = cv2.findHomography(src_arr, dst_arr)
    H_inv = np.linalg.inv(H)

    # Save H.npy and calib.json
    np.save("/home/nano/H.npy", H)
    np.save("/home/nano/work/H.npy", H)

    calib = {
        "sheet_x_mm": args.sheet_x,
        "offset_x_mm": offset_x,
        "obs_pose": [int(x) for x in args.obs_pose.split(",")],
        "markers": marker_info,
        "H": H.tolist(),
    }
    with open("/home/nano/work/calib.json", "w") as f:
        json.dump(calib, f, indent=2)

    # Draw visual verification overlay (markers + 50mm robot grid)
    vis = img.copy()
    for mid in (0, 1, 2, 3):
        center, quad = markers[mid]
        pts = quad.astype(np.int32).reshape((-1, 1, 2))
        cv2.polylines(vis, [pts], True, (0, 255, 0), 2)
        cx, cy = int(round(center[0])), int(round(center[1]))
        cv2.circle(vis, (cx, cy), 5, (0, 0, 255), -1)
        wx, wy = marker_info[str(mid)]["robot_mm"]
        cv2.putText(
            vis,
            "ID{} ({:.0f},{:.0f})".format(mid, wx, wy),
            (max(5, cx - 55), max(20, cy - 12)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (255, 0, 0),
            2,
        )

    # Draw front edge line x = sheet_x (should sit right on the sheet front border!)
    p_left = robot_to_px(H_inv, args.sheet_x, 120.0)
    p_right = robot_to_px(H_inv, args.sheet_x, -120.0)
    cv2.line(vis, (int(p_left[0]), int(p_left[1])), (int(p_right[0]), int(p_right[1])), (255, 0, 255), 2)
    cv2.putText(vis, "x={:.0f}mm".format(args.sheet_x), (int(p_left[0]) + 10, int(p_left[1]) - 6),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 255), 2)

    # Draw centerline y = 0
    p_near = robot_to_px(H_inv, args.sheet_x - 50.0, 0.0)
    p_far = robot_to_px(H_inv, args.sheet_x + 200.0, 0.0)
    cv2.line(vis, (int(p_near[0]), int(p_near[1])), (int(p_far[0]), int(p_far[1])), (0, 200, 255), 2)

    # Draw reachable boundary x = 250mm and x = 200mm
    for gx in (200.0, 250.0, 300.0, 350.0, 400.0):
        px1 = robot_to_px(H_inv, gx, 100.0)
        px2 = robot_to_px(H_inv, gx, -100.0)
        cv2.line(vis, (int(px1[0]), int(px1[1])), (int(px2[0]), int(px2[1])), (200, 200, 0), 1)

    cv2.imwrite("/home/nano/work/calib_verify.jpg", vis)

    cx_mm, cy_mm = px_to_robot(H, 320, 240)
    bx_mm, by_mm = px_to_robot(H, 320, 440)
    print("Image center (320, 240) -> robot ({:.1f}, {:.1f}) mm".format(cx_mm, cy_mm))
    print("Bottom center (320, 440) -> robot ({:.1f}, {:.1f}) mm".format(bx_mm, by_mm))
    print("SAVED: /home/nano/H.npy, /home/nano/work/H.npy, /home/nano/work/calib.json, /home/nano/work/calib_verify.jpg")


if __name__ == "__main__":
    main()
