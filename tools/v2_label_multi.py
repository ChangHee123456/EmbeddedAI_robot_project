# -*- coding: utf-8 -*-
"""
여러 물체 장면 라벨 초안 (노트북) - 임시 모델(물체 1개 사진으로 학습) + Grounding DINO
- 박스: GDINO(물체 일반 프롬프트)와 임시 모델 예측을 IoU 0.5로 맞춤
  · 둘 다 찾음 -> 임시 모델 클래스 사용 (확정)
  · 임시 모델만 찾음(conf>=0.5) -> 그대로 사용
  · GDINO만 찾음 -> 클래스 모름 '?' -> 그 사진은 보류(review.txt), 라벨 안 만듦
    (물체가 있는데 라벨이 빠지면 '배경'으로 잘못 배우므로 보류)
- 수정: fix.txt 에 "파일이름 번호=클래스" 한 줄씩 (예: m03_012 2=cup, m03_012 4=del) 적고 다시 실행
- 확인용 모아보기: <root>/check/multi_<tag>.jpg (박스 번호, 클래스, '?'는 빨강)
사용: python tools/v2_label_multi.py <수집폴더> <임시모델.pt> [items값=multi | all(시험지)]
"""
import json
import os
import sys
from collections import defaultdict

import cv2
import torch
from PIL import Image
from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor
from ultralytics import YOLO

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v2_common import NAMES  # noqa: E402

GD = "IDEA-Research/grounding-dino-tiny"
PROMPT = "paper cup. bottle. battery. ball. cube. eraser. capsule. bowl."


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0


def main():
    root, wpath = sys.argv[1], sys.argv[2]
    want = sys.argv[3] if len(sys.argv) > 3 else "multi"
    rows = [json.loads(l) for l in open(os.path.join(root, "meta.jsonl"), encoding="utf-8") if l.strip()]
    rows = [r for r in rows if "drop" not in r and (want == "all" or r.get("items") == want)]
    for r in rows:  # 시험지(/snap) 형식: tag 대신 note 의 scene
        if "tag" not in r:
            r["tag"] = dict(kv.split("=", 1) for kv in r.get("note", "").split(";") if "=" in kv).get("scene", "x")
    fixes = defaultdict(dict)
    fx = os.path.join(root, "fix.txt")
    if os.path.exists(fx):
        for l in open(fx, encoding="utf-8"):
            if l.strip():
                stem, kv = l.split()
                k, v = kv.split("=")
                fixes[stem][int(k)] = v
    os.makedirs(os.path.join(root, "labels"), exist_ok=True)
    os.makedirs(os.path.join(root, "check"), exist_ok=True)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    proc = AutoProcessor.from_pretrained(GD)
    gd = AutoModelForZeroShotObjectDetection.from_pretrained(GD).to(dev).eval()
    yolo = YOLO(wpath)
    review, tiles = [], defaultdict(list)
    for r in rows:
        stem = r["file"][:-4]
        path = os.path.join(root, "images", r["file"])
        img = Image.open(path).convert("RGB")
        W, H = img.size
        inp = proc(images=img, text=PROMPT, return_tensors="pt").to(dev)
        with torch.no_grad():
            o = gd(**inp)
        g = proc.post_process_grounded_object_detection(
            o, inp.input_ids, threshold=0.25, text_threshold=0.2, target_sizes=[img.size[::-1]])[0]
        gboxes = [[float(v) for v in b] for b in g["boxes"] if (b[2] - b[0]) * (b[3] - b[1]) < 0.5 * W * H]
        p = yolo.predict(path, imgsz=640, conf=0.25, verbose=False)[0].boxes
        preds = [(int(c), float(s), b.tolist()) for c, s, b in zip(p.cls.tolist(), p.conf.tolist(), p.xyxy)]
        boxes, used = [], set()
        for gb in gboxes:  # GDINO 박스마다 임시 모델 클래스 붙이기
            m = max(((iou(gb, pb), k) for k, (_, _, pb) in enumerate(preds) if k not in used), default=(0, -1))
            if m[0] >= 0.5:
                used.add(m[1])
                boxes.append([preds[m[1]][0], gb])
            elif not any(iou(gb, b[1]) > 0.6 for b in boxes):
                boxes.append([None, gb])
        for k, (c, s, pb) in enumerate(preds):
            if k not in used and s >= 0.5 and not any(iou(pb, b[1]) > 0.5 for b in boxes):
                boxes.append([c, pb])
        for k, v in fixes.get(stem, {}).items():  # 사람 수정 반영
            if k < len(boxes):
                boxes[k][0] = "del" if v == "del" else NAMES.index(v)
        im = cv2.imread(path)
        for k, (c, b) in enumerate(boxes):
            if c == "del":
                continue
            col = (0, 0, 255) if c is None else (0, 255, 0)
            cv2.rectangle(im, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), col, 3)
            cv2.putText(im, "%d %s" % (k, "?" if c is None else NAMES[c]), (int(b[0]) + 3, max(24, int(b[1]) - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, col, 2)
        cv2.putText(im, stem, (6, H - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 0), 2)
        tiles[r["tag"]].append(cv2.resize(im, (320, 240)))
        lab = os.path.join(root, "labels", stem + ".txt")
        if any(c is None for c, _ in boxes):
            review.append(stem)
            if os.path.exists(lab):
                os.remove(lab)
            continue
        with open(lab, "w") as f:
            for c, b in boxes:
                if c != "del":
                    f.write("%d %.6f %.6f %.6f %.6f\n" % (c, (b[0] + b[2]) / 2 / W, (b[1] + b[3]) / 2 / H,
                                                          (b[2] - b[0]) / W, (b[3] - b[1]) / H))
    for tag, t in tiles.items():
        while len(t) % 4:
            t.append(t[0] * 0)
        cv2.imwrite(os.path.join(root, "check", "multi_%s.jpg" % tag),
                    cv2.vconcat([cv2.hconcat(t[i:i + 4]) for i in range(0, len(t), 4)]), [cv2.IMWRITE_JPEG_QUALITY, 80])
    open(os.path.join(root, "review.txt"), "w").write("".join(s + "\n" for s in review))
    print("완료 %d장, 보류('?' 있음) %d장 -> review.txt, 확인용 %s/check/" % (len(rows), len(review), root))


if __name__ == "__main__":
    main()
