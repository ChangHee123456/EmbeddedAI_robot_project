# -*- coding: utf-8 -*-
"""
시험지 채점 (노트북): best.onnx, imgsz 640
- 세트: P0(물체 P0 7장 + 빈 배경 P0 3장) / ALL(물체 38장 + 빈 배경 19장) / OBJ(물체만)
- ultralytics val → mAP@0.5, mAP@0.5:0.95, 클래스별 AP, 혼동행렬
- conf 0.45(yolo_cam_web.py 기준) 예측 → IoU 0.5 클래스 일치로 P/R 직접 계산, 빈 배경 오탐 수
사용: python tools/eval_testset.py [모델경로] [이름표]   예) runs_v2/v2/weights/best.onnx v2
"""
import json, os, sys
from ultralytics import YOLO
R = os.path.abspath("data/testset/white")
MODEL = sys.argv[1] if len(sys.argv) > 1 else "best.onnx"
# 결과 폴더: 모델 이름표(두 번째 인자)가 있으면 runs_testset/<이름표>, 없으면 1차 결과 자리(runs_testset)
OUT = os.path.abspath(os.path.join("runs_testset", sys.argv[2]) if len(sys.argv) > 2 else "runs_testset")
NAMES = ["AA", "ball", "bita500", "cup", "defective", "eraser", "square"]
OBJ = list(range(26, 41)) + list(range(46, 61)) + [66, 67, 68, 69, 70, 71, 72, 74]
BG = list(range(6, 11)) + list(range(21, 26)) + list(range(75, 84))
P0 = [26, 31, 36, 46, 51, 56, 66, 6, 21, 75]
SETS = {"P0": P0, "ALL": OBJ + BG, "OBJ": OBJ}
CONF = 0.45

def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy; u = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - i
    return i / u if u > 0 else 0

def gt(i):
    rows = []
    for l in open("%s/labels/%03d.txt" % (R, i)):
        if l.strip():
            c, x, y, w, h = l.split(); x, y, w, h = map(float, (x, y, w, h))
            rows.append((int(c), [(x-w/2)*640, (y-h/2)*480, (x+w/2)*640, (y+h/2)*480]))
    return rows

model = YOLO(MODEL, task="detect")
res = {}
for name, ids in SETS.items():
    lst = "%s/eval_%s.txt" % (R, name)
    open(lst, "w").write("".join("%s/images/%03d.jpg\n" % (R, i) for i in ids))
    yml = "%s/data_%s.yaml" % (R, name)
    open(yml, "w").write("path: %s\ntrain: %s\nval: %s\nnames: %s\n" % (R, lst, lst, NAMES))
    m = model.val(data=yml, imgsz=640, batch=1, conf=0.001, iou=0.7, plots=True,
                  project=OUT, name=name, exist_ok=True, verbose=False)
    ap50 = {NAMES[c]: round(float(m.box.ap50[k]), 3) for k, c in enumerate(m.box.ap_class_index)}
    res[name] = {"mAP50": round(float(m.box.map50), 3), "mAP50_95": round(float(m.box.map), 3), "AP50": ap50}

# conf 0.45 직접 채점
stat = {}
for name, ids in SETS.items():
    tp = fp = fn = 0; bgfp = 0; bgimg = 0; per = []
    for i in ids:
        g = gt(i)
        p = model.predict("%s/images/%03d.jpg" % (R, i), imgsz=640, conf=CONF, verbose=False)[0].boxes
        pr = [(int(c), b.tolist()) for c, b in zip(p.cls.tolist(), p.xyxy)]
        used = set(); t = 0
        for c, b in sorted(pr, key=lambda z: 0):
            best = max(((iou(b, gb), k) for k, (gc, gb) in enumerate(g) if gc == c and k not in used), default=(0, -1))
            if best[0] >= 0.5: used.add(best[1]); t += 1
        tp += t; fp += len(pr) - t; fn += len(g) - len(used)
        if i in BG:
            bgfp += len(pr); bgimg += 1 if pr else 0
        per.append({"img": i, "gt": [NAMES[c] for c, _ in g], "pred": [NAMES[c] for c, _ in pr]})
    stat[name] = {"P": round(tp / max(1, tp + fp), 3), "R": round(tp / max(1, tp + fn), 3), "TP": tp, "FP": fp, "FN": fn,
                  "bg_FP_boxes": bgfp, "bg_FP_images": bgimg, "per_image": per}
    res[name]["conf%.2f" % CONF] = {k: v for k, v in stat[name].items() if k != "per_image"}
json.dump({"model": MODEL, "result": res, "detail": stat}, open(OUT + "/summary.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(res, ensure_ascii=False, indent=1))
