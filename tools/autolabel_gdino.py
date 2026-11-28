# -*- coding: utf-8 -*-
"""
시험지 자동 박스 생성 (노트북, 1차 모델과 무관)
- Grounding DINO(tiny)로 물체 박스 후보를 찾고, 클래스는 사람이/Claude가 사진을 보고 붙인다
- 출력: <out>/<name>.json  [{"box":[x1,y1,x2,y2], "score":s, "phrase":p}, ...] + 미리보기 jpg
사용: python tools/autolabel_gdino.py <이미지폴더> <출력폴더> [이미지 이름들...]
"""
import json
import os
import sys

import cv2
import torch
from PIL import Image
from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

MODEL = "IDEA-Research/grounding-dino-tiny"
PROMPT = "paper cup. bottle. battery. ball. cube. eraser. capsule."
BOX_T, TEXT_T = 0.25, 0.2


def nms(dets, iou=0.6):
    dets = sorted(dets, key=lambda d: -d["score"])
    keep = []
    for d in dets:
        ok = True
        for k in keep:
            a, b = d["box"], k["box"]
            ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
            iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
            inter = ix * iy
            ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
            if ua > 0 and inter / ua > iou:
                ok = False
                break
        if ok:
            keep.append(d)
    return keep


def main():
    src, out = sys.argv[1], sys.argv[2]
    names = sys.argv[3:] or sorted(f for f in os.listdir(src) if f.endswith(".jpg"))
    os.makedirs(out, exist_ok=True)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    proc = AutoProcessor.from_pretrained(MODEL)
    model = AutoModelForZeroShotObjectDetection.from_pretrained(MODEL).to(dev).eval()
    for n in names:
        img = Image.open(os.path.join(src, n)).convert("RGB")
        inp = proc(images=img, text=PROMPT, return_tensors="pt").to(dev)
        with torch.no_grad():
            o = model(**inp)
        r = proc.post_process_grounded_object_detection(
            o, inp.input_ids, threshold=BOX_T, text_threshold=TEXT_T, target_sizes=[img.size[::-1]])[0]
        labels = r.get("text_labels", r.get("labels"))
        dets = [{"box": [round(float(v), 1) for v in b], "score": round(float(s), 3), "phrase": str(p)}
                for b, s, p in zip(r["boxes"], r["scores"], labels)]
        # 화면 대부분을 덮는 박스(종이 전체 등) 제거
        W, H = img.size
        dets = [d for d in dets if (d["box"][2] - d["box"][0]) * (d["box"][3] - d["box"][1]) < 0.6 * W * H]
        dets = nms(dets)
        json.dump(dets, open(os.path.join(out, n[:-4] + ".json"), "w"), ensure_ascii=False, indent=1)
        im = cv2.imread(os.path.join(src, n))
        for i, d in enumerate(dets):
            x1, y1, x2, y2 = map(int, d["box"])
            cv2.rectangle(im, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(im, "%d %s %.2f" % (i, d["phrase"], d["score"]), (x1 + 2, max(14, y1 - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2)
        cv2.imwrite(os.path.join(out, n[:-4] + "_prev.jpg"), im)
        print(n, len(dets), [(d["phrase"], d["score"]) for d in dets])


if __name__ == "__main__":
    main()
