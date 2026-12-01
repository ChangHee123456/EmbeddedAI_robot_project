"""Read-only, provisional bottle-base diagnostic from saved image pairs.

Uses a same-pose empty-table image to find a dark lower contour. The lowest
visible contour is only a candidate for a tabletop contact point: glass,
shadows and the bottle's curved base can bias it. Radius correction also
uses an estimated camera XY. This output never authorizes robot motion.
"""
import argparse
import hashlib
import json
import os
import sys


def single_object_box(choices):
    """Allow competing labels on one box; reject spatially distinct objects."""
    if not choices:
        raise ValueError('No user-identified tall bottle detection')
    best = max(choices, key=lambda box: box[4])
    for box in choices:
        intersection = max(0, min(best[2], box[2])-max(best[0], box[0])) * max(
            0, min(best[3], box[3])-max(best[1], box[1]))
        union = ((best[2]-best[0])*(best[3]-best[1]) +
                 (box[2]-box[0])*(box[3]-box[1]) - intersection)
        if union <= 0 or intersection/float(union) < .65:
            raise ValueError('Multiple spatially distinct bottle candidates')
    return best


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture_dir')
    parser.add_argument('--layout', required=True)
    parser.add_argument('--inspector-dir', required=True)
    parser.add_argument('--camera-xy', nargs=2, type=float, required=True)
    args = parser.parse_args()
    import cv2
    import numpy as np
    folder = args.capture_dir
    with open(folder+'/capture.json') as f:
        capture = json.load(f)
    with open(capture['calib_file']) as f:
        calib = json.load(f)
    with open(args.layout) as f:
        layout = json.load(f)
    H = np.load(os.path.join(os.path.dirname(capture['calib_file']), 'H.npy'))
    if not np.isfinite(H).all() or not np.allclose(H, calib['H']):
        raise ValueError('H and calibration metadata differ')
    expected_pose = calib['look_pose_measured']
    if any(p != expected_pose for p in capture['poses']+capture['poses_after']):
        raise ValueError('Capture pose differs from the calibration pose')
    background = cv2.imread(capture['background'])
    if background is None:
        raise ValueError('Missing empty-table reference')
    bg = cv2.cvtColor(background, cv2.COLOR_BGR2GRAY).astype(np.int16)
    camera = np.float64(args.camera_xy)
    if not np.isfinite(camera).all():
        raise ValueError('Invalid camera XY')
    sys.path.insert(0, args.inspector_dir)
    import inspect_printed_markers as detector
    detector.TEMPLATES = {int(k): v for k, v in layout['marker_bit_templates'].items()}

    def floor(uv):
        p = H.dot([uv[0], uv[1], 1.0])
        if abs(p[2]) < 1e-9:
            raise ValueError('Projection at infinity')
        return p[:2]/p[2]

    frames = []
    for index, path in enumerate(capture['frames']):
        image = cv2.imread(path)
        if image is None or image.shape != background.shape:
            raise ValueError('Frame/reference shape mismatch')
        with open(folder+'/dets_%02d.json' % index) as f:
            detections = json.load(f)
        height, width = image.shape[:2]
        if calib['image_size'] != [width, height]:
            raise ValueError('Image size differs from calibration')
        # The user identifies this single tall object as Vita500. The detector's
        # quality/class label is recorded, not accepted as physical identity.
        choices = [b for b in detections['dets'] if b[4] >= .5 and
                   b[5] in ('bita500', 'defective') and b[3]-b[1] > 150 and
                   (b[2]-b[0])*(b[3]-b[1]) > 15000]
        box = single_object_box(choices)
        x1, y1, x2, y2 = [int(v) for v in box[:4]]
        if x1 <= 2 or x2 >= width-3 or y2 >= height-16:
            raise ValueError('Bottle side/base is clipped or lacks lower margin')
        markers = detector.inspect(image, max_bit_errors=0)['markers']
        counts = {i: sum(m['id'] == i for m in markers) for i in range(4, 10)}
        usable = [m for m in markers if m['with_margin'] and counts[m['id']] == 1]
        if len(usable) < 2:
            raise ValueError('Insufficient visible reference markers')
        marker_errors = [float(np.linalg.norm(floor(m['center_uv'])-
                         layout['marker_world_centers_mm'][str(m['id'])])) for m in usable]
        if max(marker_errors) > 2:
            raise ValueError('Reference markers moved relative to H')
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.int16)
        u0, u1 = int(x1+.3*(x2-x1)), int(x1+.7*(x2-x1))
        v0, v1 = max(0, y2-40), min(height, y2+16)
        anchors = []
        for threshold in (60, 80, 100):
            mask = ((gray < threshold) & (bg-gray > 25)).astype(np.uint8)
            roi = mask[v0:v1, u0:u1]
            rows = np.flatnonzero(roi.sum(axis=1) >= max(8, int((u1-u0)*.12)))
            if not len(rows) or rows[-1] >= roi.shape[0]-2:
                raise ValueError('No isolated lower contour in the search region')
            v = v0+int(rows[-1])
            yy, xx = np.nonzero(mask[max(v0, v-2):v+1, u0:u1])
            anchors.append([float(u0+np.median(xx)), float(v)])
        if max(np.linalg.norm(np.float64(uv)-anchors[1]) for uv in anchors) > 4:
            raise ValueError('Lower contour changes too much with threshold')
        anchor = anchors[1]
        contact = floor(anchor)
        away = contact-camera
        distance = float(np.linalg.norm(away))
        if distance <= 21:
            raise ValueError('Invalid radius correction direction')
        center = contact+away/distance*21.0
        frames.append(dict(image=path, detection=box, overlapping_detections=choices,
                           contact_candidate_uv=anchor,
                           threshold_anchors_uv=anchors, contact_candidate_xy_mm=contact.tolist(),
                           estimated_center_xy_mm=center.tolist(),
                           visible_marker_ids=[m['id'] for m in usable],
                           marker_errors_mm=marker_errors))
        annotated = image.copy()
        cv2.drawMarker(annotated, tuple(int(round(v)) for v in anchor),
                       (0, 255, 255), cv2.MARKER_CROSS, 20, 2)
        q = np.linalg.inv(H).dot([center[0], center[1], 1.0])
        center_uv = tuple(int(round(v)) for v in q[:2]/q[2])
        cv2.drawMarker(annotated, center_uv, (255, 255, 0), cv2.MARKER_CROSS, 20, 2)
        cv2.putText(annotated, 'YELLOW: contact candidate; CYAN: floor-center estimate',
                    (5, height-12), cv2.FONT_HERSHEY_SIMPLEX, .40, (0, 0, 255), 1)
    positions = np.float64([f['estimated_center_xy_mm'] for f in frames])
    center = np.median(positions, axis=0)
    spread = float(np.linalg.norm(positions-center, axis=1).max())
    if spread > 2:
        raise ValueError('Position changes by more than 2mm between frames')
    with open(os.path.join(os.path.dirname(capture['calib_file']), 'H.npy'), 'rb') as f:
        h_hash = hashlib.sha256(f.read()).hexdigest()
    report = dict(status='provisional_needs_contact_anchor_confirmation', planning_only=True,
                  motion_authorized_by_this_report=False, physical_identity='user_identified_bita500',
                  quality=None, object_height_mm=138, diameter_mm=42, radius_mm=21,
                  grasp_height_from_tabletop_mm=65, base_z_not_computed=True,
                  measured_capture_pose=expected_pose, H_sha256=h_hash,
                  camera_xy_mm=camera.tolist(), camera_xy_source='FK estimate; not measured optical center',
                  estimated_center_xy_mm=center.tolist(), max_frame_spread_mm=spread,
                  limits=['Contact silhouette may differ from the true tabletop contact',
                          'Camera XY and 21mm radial correction require physical validation',
                          'No quality decision or main controller changes'], frames=frames)
    with open(folder+'/vita_xy_report.json', 'w') as f:
        json.dump(report, f, indent=2, allow_nan=False)
    if not cv2.imwrite(folder+'/vita_xy_annotation.jpg', annotated):
        raise IOError('Unable to save annotation')
    print(json.dumps({k: report[k] for k in ['status', 'estimated_center_xy_mm',
                                             'max_frame_spread_mm']}), flush=True)


if __name__ == '__main__':
    main()
