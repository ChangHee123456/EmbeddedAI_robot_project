"""Language-planner scene input. Python 3.6+, standard library, no hardware."""
import hashlib
import json
import math

CLASSES = ("AA", "ball", "bita500", "cup", "defective", "eraser", "square")
BOXES = ("left", "center", "right")


def finite_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def normalize_scene(data):
    """Accept a planning scene or the current main camera's yolo_dets.json."""
    if not isinstance(data, dict):
        raise ValueError("Scene must be a JSON object")
    if "dets" in data:
        w, h, stamp = data.get("w"), data.get("h"), data.get("t")
        if (not all(finite_number(v) for v in (w, h, stamp)) or
                w <= 0 or h <= 0 or not isinstance(data["dets"], list)):
            raise ValueError("Invalid YOLO frame metadata")
        objects = []
        for index, detection in enumerate(data["dets"]):
            if not isinstance(detection, list) or len(detection) != 6:
                raise ValueError("Expected YOLO [x1,y1,x2,y2,score,class]")
            x1, y1, x2, y2, score, name = detection
            if (name not in CLASSES or not all(finite_number(v) for v in detection[:5]) or
                    not 0 <= x1 < x2 <= w or not 0 <= y1 < y2 <= h or not 0 <= score <= 1):
                raise ValueError("Invalid YOLO detection")
            if score >= .5:
                objects.append(dict(id=index, name=name, score=score,
                                    bbox_px=[x1,y1,x2,y2]))
        source, captured_at = "yolo_snapshot", stamp
    else:
        objects = data.get("objects")
        source, captured_at = data.get("source", "provided_scene"), data.get("captured_at")
    if not isinstance(objects, list) or len(objects) > 64:
        raise ValueError("Scene objects must be a list of at most 64 items")
    cleaned, ids = [], set()
    for obj in objects:
        if not isinstance(obj, dict):
            raise ValueError("Each object must be a JSON object")
        oid, name, score = obj.get("id"), obj.get("name"), obj.get("score", 1.0)
        if type(oid) is not int or oid < 0 or oid in ids:
            raise ValueError("Object IDs must be unique nonnegative integers")
        if name not in CLASSES or not finite_number(score) or not .5 <= score <= 1:
            raise ValueError("Unknown class or low/invalid confidence")
        ids.add(oid)
        item = dict(id=oid, name=name, score=score)
        if "bbox_px" in obj:
            box = obj["bbox_px"]
            if (not isinstance(box, list) or len(box) != 4 or
                    not all(finite_number(v) and v >= 0 for v in box) or
                    box[0] >= box[2] or box[1] >= box[3]):
                raise ValueError("Invalid pixel box")
            item["bbox_px"] = box
        # Deliberately do not infer robot XY from pixels while H is pending.
        cleaned.append(item)
    boxes = data.get("available_boxes", ["left", "right"])
    if (not isinstance(boxes, list) or not boxes or
            any(not isinstance(v, str) or v not in BOXES for v in boxes) or
            len(set(boxes)) != len(boxes)):
        raise ValueError("Invalid available boxes")
    canonical = dict(source=source, captured_at=captured_at, objects=cleaned,
                     available_boxes=boxes)
    encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False,
                         allow_nan=False).encode("utf-8")
    canonical["scene_id"] = hashlib.sha256(encoded).hexdigest()[:20]
    canonical["id_scope"] = "this_snapshot_only"
    return canonical
