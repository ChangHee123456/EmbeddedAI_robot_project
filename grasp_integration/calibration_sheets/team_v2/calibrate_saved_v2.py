"""Fit a new candidate from raw frames. No motor, camera-open or active-file writes.

Requires the PDF-derived layout and inspect_printed_markers.py. All six centers
are fitted; marker sides and leave-one-marker-out predictions are checks.
Passing image checks does not verify the printed scale or robot accuracy.
"""
import argparse
import datetime
import hashlib
import json
import os
import sys


def project(H, points, np):
    values = np.c_[points, np.ones(len(points))].dot(H.T)
    if np.any(abs(values[:, 2]) < 1e-9):
        raise ValueError('Projection at infinity')
    return values[:, :2] / values[:, 2:3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('images', nargs='+')
    parser.add_argument('--layout', required=True)
    parser.add_argument('--pose', nargs=6, type=int, required=True)
    parser.add_argument('--inspector-dir', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    import cv2
    import numpy as np
    if len(args.images) < 5:
        raise ValueError('Need at least five independent raw frames')
    if os.path.lexists(args.out):
        raise ValueError('Output must be a new directory')
    if not all(0 <= v <= [180, 180, 180, 180, 270, 180][i]
               for i, v in enumerate(args.pose)):
        raise ValueError('Invalid measured pose')
    with open(args.layout) as f:
        layout = json.load(f)
    sys.path.insert(0, args.inspector_dir)
    import inspect_printed_markers as detector
    detector.TEMPLATES = {int(k): v for k, v in layout['marker_bit_templates'].items()}
    ids = sorted(int(i) for i in layout['marker_world_centers_mm'])
    if ids != list(range(4, 10)):
        raise ValueError('Expected IDs 4 through 9')
    frames, reports, hashes, sizes = [], [], [], []
    for path in args.images:
        with open(path, 'rb') as f:
            hashes.append(hashlib.sha256(f.read()).hexdigest())
        image = cv2.imread(path)
        if image is None:
            raise ValueError('Unreadable raw frame: ' + path)
        report = detector.inspect(image, max_bit_errors=0)
        markers = report['markers']
        if any(sum(m['id'] == i for m in markers) != 1 for i in ids):
            raise ValueError('Need exactly one of each of the six markers')
        by_id = {m['id']: m for m in markers}
        if not all(by_id[i]['with_margin'] for i in ids):
            raise ValueError('A marker is clipped or too near the image edge')
        frames.append([by_id[i]['center_uv'] for i in ids])
        reports.append(by_id)
        sizes.append(report['image_size_px'])
    if len(set(hashes)) != len(hashes) or any(s != sizes[0] for s in sizes):
        raise ValueError('Frames must be distinct and use the same resolution')
    frames = np.float64(frames)
    pixels = np.median(frames, axis=0)
    jitter = float(np.linalg.norm(frames-pixels, axis=2).max())
    if jitter > 2.0:
        raise ValueError('Frame/marker motion exceeds 2 pixels: %.3f' % jitter)
    world = np.float64([layout['marker_world_centers_mm'][str(i)] for i in ids])
    H, _ = cv2.findHomography(pixels, world, 0)
    if H is None or not np.isfinite(H).all() or np.linalg.matrix_rank(H) != 3:
        raise ValueError('Invalid homography')
    denominators = np.c_[pixels, np.ones(len(pixels))].dot(H[2])
    if not (np.all(denominators > 1e-9) or np.all(denominators < -1e-9)):
        raise ValueError('Mapping crosses infinity in the marker region')
    residuals = np.linalg.norm(project(H, pixels, np)-world, axis=1)
    holdout = []
    for j in range(len(ids)):
        keep = [k for k in range(len(ids)) if k != j]
        other, _ = cv2.findHomography(pixels[keep], world[keep], 0)
        if other is None:
            raise ValueError('Leave-one-marker-out fit failed')
        holdout.append(float(np.linalg.norm(project(other, pixels[j:j+1], np)[0]-world[j])))
    sides = {}
    for i in ids:
        lengths = []
        for report in reports:
            p = project(H, np.float64(report[i]['corners_uv']), np)
            lengths.extend(np.linalg.norm(p-np.roll(p, -1, axis=0), axis=1).tolist())
        sides[str(i)] = lengths
    side_error = max(abs(v-layout['marker_black_side_mm'])
                     for lengths in sides.values() for v in lengths)
    rms = float(np.sqrt(np.mean(residuals**2)))
    if rms > 1.5 or float(residuals.max()) > 3 or max(holdout) > 4 or side_error > 3:
        raise ValueError('Image checks failed: rms=%.3f max=%.3f holdout=%.3f side=%.3f mm' %
                         (rms, residuals.max(), max(holdout), side_error))
    info = dict(time=datetime.datetime.now().isoformat(),
                method='team v2 ID4..9 six projective centers; median of raw frames',
                look_pose=args.pose, H=H.tolist(), world_mm=layout['marker_world_centers_mm'],
                pixel={str(i): pixels[j].tolist() for j, i in enumerate(ids)},
                image_size=sizes[0], source_images=args.images, source_sha256=hashes,
                layout=layout, residual_mm=residuals.tolist(), rms_mm=rms,
                leave_one_marker_out_mm=holdout, marker_side_mm=sides,
                max_side_error_mm=side_error, max_center_jitter_px=jitter,
                image_checks_passed=True, physical_print_scale_verified=False,
                physical_centering_and_rotation_verified=False,
                independent_robot_xy_checks_passed=False, validated=False,
                active_calibration_replaced=False)
    os.makedirs(args.out)
    np.save(os.path.join(args.out, 'H.npy'), H)
    with open(os.path.join(args.out, 'calib.json'), 'w') as f:
        json.dump(info, f, indent=2, allow_nan=False)
    annotated = cv2.imread(args.images[-1])
    for j, i in enumerate(ids):
        center = tuple(int(round(v)) for v in pixels[j])
        cv2.polylines(annotated, [np.int32(reports[-1][i]['corners_uv'])], True, (0, 200, 0), 2)
        cv2.putText(annotated, 'ID%d (%g,%g)' % (i, world[j, 0], world[j, 1]),
                    center, cv2.FONT_HERSHEY_SIMPLEX, .4, (0, 0, 255), 1)
    if not cv2.imwrite(os.path.join(args.out, 'calib_annot.jpg'), annotated):
        raise IOError('Cannot write annotation')
    print(json.dumps({'candidate': args.out, 'pose': args.pose, 'rms_mm': rms,
                      'max_residual_mm': float(residuals.max()),
                      'max_holdout_mm': max(holdout), 'max_side_error_mm': side_error,
                      'max_center_jitter_px': jitter, 'image_checks_passed': True}), flush=True)


if __name__ == '__main__':
    main()
