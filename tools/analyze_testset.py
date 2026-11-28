# -*- coding: utf-8 -*-
"""시험지 채점 결과 상세 분석 (conf 0.45, IoU 0.5): 실패 유형, 자세별, 잘림 여부별, 학습 대비 물체 크기"""
import json, zipfile, collections
from ultralytics import YOLO
R = "data/testset/white"; NAMES = ["AA", "ball", "bita500", "cup", "defective", "eraser", "square"]
OBJ = list(range(26, 41)) + list(range(46, 61)) + [66, 67, 68, 69, 70, 71, 72, 74]
POSE = {}
for l in open(R + "/meta.jsonl"):
    d = json.loads(l)
    if "note" in d and "pose=" in d["note"]: POSE[d["idx"]] = d["note"].split("pose=")[1].split(";")[0]
def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy; u = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - i
    return i / u if u else 0
def gt(i):
    o = []
    for l in open("%s/labels/%03d.txt" % (R, i)):
        if l.strip():
            c, x, y, w, h = l.split(); x, y, w, h = map(float, (x, y, w, h))
            o.append((int(c), [(x-w/2)*640, (y-h/2)*480, (x+w/2)*640, (y+h/2)*480], w*h))
    return o
m = YOLO("best.onnx", task="detect")
kind = collections.Counter(); conf = collections.Counter(); pose = collections.defaultdict(lambda: [0, 0])
trunc = collections.defaultdict(lambda: [0, 0]); cls = collections.defaultdict(lambda: collections.Counter())
fpkind = collections.Counter(); areas = collections.defaultdict(list)
for i in OBJ:
    g = gt(i); p = m.predict("%s/images/%03d.jpg" % (R, i), imgsz=640, conf=0.45, verbose=False)[0].boxes
    pr = [(int(c), b.tolist()) for c, b in zip(p.cls.tolist(), p.xyxy)]
    usedp = set()
    for gc, gb, ga in g:
        areas[NAMES[gc]].append(ga)
        cut = gb[0] < 3 or gb[1] < 3 or gb[2] > 637 or gb[3] > 477
        best = max(((iou(pb, gb), k, pc) for k, (pc, pb) in enumerate(pr) if k not in usedp), default=(0, -1, -1))
        if best[0] >= 0.5 and best[2] == gc: r = "정답"; usedp.add(best[1])
        elif best[0] >= 0.5: r = "이름 틀림"; usedp.add(best[1]); conf[(NAMES[gc], NAMES[best[2]])] += 1
        elif best[0] >= 0.1: r = "박스 어긋남"; usedp.add(best[1])
        else: r = "못 찾음"
        kind[r] += 1; cls[NAMES[gc]][r] += 1
        pose[POSE[i]][0] += r == "정답"; pose[POSE[i]][1] += 1
        trunc["잘림" if cut else "온전"][0] += r == "정답"; trunc["잘림" if cut else "온전"][1] += 1
    for k, (pc, pb) in enumerate(pr):
        if k not in usedp: fpkind[NAMES[pc]] += 1
z = zipfile.ZipFile("object detected.v1i.yolov11.zip"); tr = collections.defaultdict(list)
for n in z.namelist():
    if n.endswith(".txt") and "/labels/" in n:
        for l in z.read(n).decode().splitlines():
            v = l.split()
            if len(v) == 5: tr[NAMES[int(v[0])]].append(float(v[3]) * float(v[4]))
            elif len(v) > 5:  # 다각형 라벨 → 외접 박스
                xs, ys = list(map(float, v[1::2])), list(map(float, v[2::2]))
                tr[NAMES[int(v[0])]].append((max(xs) - min(xs)) * (max(ys) - min(ys)))
med = lambda v: sorted(v)[len(v)//2] if v else 0
out = {"실패유형": dict(kind), "클래스별": {k: dict(v) for k, v in cls.items()},
       "이름 틀림(정답→예측)": {"%s→%s" % k: v for k, v in conf.items()}, "남는 오탐(예측 클래스)": dict(fpkind),
       "자세별 정답률": {k: "%d/%d" % tuple(v) for k, v in sorted(pose.items())},
       "잘림 여부별 정답률": {k: "%d/%d" % tuple(v) for k, v in trunc.items()},
       "물체 크기 중앙값(화면 대비 %)": {k: {"학습": round(100*med(tr[k]), 1), "시험": round(100*med(areas[k]), 1)} for k in NAMES}}
json.dump(out, open("runs_testset/analysis.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1))
