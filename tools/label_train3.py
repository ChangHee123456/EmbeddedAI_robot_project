# -*- coding: utf-8 -*-
"""
고정 촬영(P0, 11/16 밤) 사진 라벨 -> v2_build 가 읽는 형식(data/collect/train3b/images|labels/<tag>_NNN)
- 코드: meta.jsonl 의 note(code=...) , fix.txt 로 정정(촬영 착오) 또는 drop
- 박스: Grounding DINO, 물체별 프롬프트 최고점 1개. pair_ball 은 'ball.' 상위 2개 -> 클래스는 PAIR 표(Claude가 사진 보고 지정)
- 분할: 같은 물건 사진 5장 중 1장(순서 4,9,14..)은 검증(tag 'fxv_'), 나머지는 학습(tag 'fx_') — 사진마다 배치가 달라 사진 단위 분할 가능
- 확인 시트: data/collect/train3b/check/*.jpg
사용: python tools/label_train3.py            (박스 json 생성 + 라벨 + 시트)
"""
import json
import os
import shutil
import sys
from collections import defaultdict

import cv2
import numpy as np
import torch
from PIL import Image
from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v2_common import CODES, NAMES, cls7  # noqa: E402
from v2_label_single import MODEL, best_box, SMALL, MAX_AREA, MAX_AREA_SMALL  # noqa: E402

SRC, OUT = "data/collect/train3", "data/collect/train3b"
# pair_ball: 사진번호 -> (박스0 클래스, 박스1 클래스)  ('ball' / 'defective'), 박스는 x 좌표 순(왼쪽이 0)
PAIR = {}
PAIR_FILE = os.path.join(SRC, "pair.json")


def main():
    rows = [json.loads(l) for l in open(os.path.join(SRC, "meta.jsonl"), encoding="utf-8") if l.strip()]
    fix = {}
    for l in open(os.path.join(SRC, "fix.txt"), encoding="utf-8"):
        l = l.split("#")[0].split()
        if len(l) == 2:
            fix[l[0]] = l[1]
    pair = json.load(open(PAIR_FILE)) if os.path.exists(PAIR_FILE) else {}
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    for d in ("images", "labels", "check"):
        os.makedirs(os.path.join(OUT, d))
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    proc = AutoProcessor.from_pretrained(MODEL)
    model = AutoModelForZeroShotObjectDetection.from_pretrained(MODEL).to(dev).eval()
    seen, tiles, todo_pair = defaultdict(int), defaultdict(list), []
    for r in rows:
        n = r["file"][:-4]
        code = fix.get(n) or dict(kv.split("=") for kv in r["note"].split(";"))["code"]
        if code == "drop":
            continue
        img_p = os.path.join(SRC, "images", r["file"])
        img = Image.open(img_p).convert("RGB")
        W, H = img.size
        if code == "pair_ball":
            inp = proc(images=img, text="ball.", return_tensors="pt").to(dev)
            with torch.no_grad():
                o = model(**inp)
            res = proc.post_process_grounded_object_detection(
                o, inp.input_ids, threshold=0.15, text_threshold=0.15, target_sizes=[img.size[::-1]])[0]
            c = sorted([(float(s), [float(v) for v in b]) for s, b in zip(res["scores"], res["boxes"])
                        if (b[2] - b[0]) * (b[3] - b[1]) < MAX_AREA_SMALL * W * H], reverse=True)[:2]
            boxes = sorted([b for _, b in c], key=lambda b: b[0])
            cls = pair.get(n)
            if cls is None or len(cls) != len(boxes):
                todo_pair.append((n, boxes))
                continue
            labs = [(NAMES.index(k), b) for k, b in zip(cls, boxes)]
        else:
            bb = best_box(proc, model, dev, img, CODES[code][2], MAX_AREA_SMALL if code in SMALL else MAX_AREA)
            if bb is None:
                print("박스 못 찾음", n, code)
                continue
            labs = [(cls7(code), bb[1])]
        k = seen[code]
        seen[code] += 1
        tag = ("fxv_" if k % 5 == 4 else "fx_") + code
        stem = "%s_%s" % (tag, n)
        shutil.copy(img_p, os.path.join(OUT, "images", stem + ".jpg"))
        with open(os.path.join(OUT, "labels", stem + ".txt"), "w") as f:
            for c, (x1, y1, x2, y2) in labs:
                f.write("%d %.6f %.6f %.6f %.6f\n" % (c, (x1 + x2) / 2 / W, (y1 + y2) / 2 / H, (x2 - x1) / W, (y2 - y1) / H))
        im = cv2.imread(img_p)
        for c, (x1, y1, x2, y2) in labs:
            cv2.rectangle(im, (int(x1), int(y1)), (int(x2), int(y2)), (0, 0, 255) if NAMES[c] == "defective" else (0, 255, 0), 3)
            cv2.putText(im, NAMES[c], (int(x1) + 4, int(y1) + 30), 0, 1.0, (0, 0, 0), 5)
            cv2.putText(im, NAMES[c], (int(x1) + 4, int(y1) + 30), 0, 1.0, (0, 255, 255), 2)
        cv2.putText(im, n + (" VAL" if tag.startswith("fxv") else ""), (5, 470), 0, 1.1, (0, 0, 255), 3)
        tiles[code].append(cv2.resize(im, (480, 360)))
    for code, t in tiles.items():
        while len(t) % 4:
            t.append(np.zeros_like(t[0]))
        cv2.imwrite(os.path.join(OUT, "check", "fixed_%s.jpg" % code),
                    np.vstack([np.hstack(t[i:i + 4]) for i in range(0, len(t), 4)]), [cv2.IMWRITE_JPEG_QUALITY, 75])
    if todo_pair:  # 클래스 지정 대기: 번호 붙인 시트
        t = []
        for n, boxes in todo_pair:
            im = cv2.imread(os.path.join(SRC, "images", n + ".jpg"))
            for j, (x1, y1, x2, y2) in enumerate(boxes):
                cv2.rectangle(im, (int(x1), int(y1)), (int(x2), int(y2)), (0, 255, 0), 2)
                cv2.putText(im, str(j), (int(x1) + 3, int(y1) + 30), 0, 1.2, (0, 0, 255), 3)
            cv2.putText(im, n, (5, 470), 0, 1.1, (0, 0, 255), 3)
            t.append(cv2.resize(im, (480, 360)))
        while len(t) % 4:
            t.append(np.zeros_like(t[0]))
        cv2.imwrite(os.path.join(OUT, "check", "pair_todo.jpg"),
                    np.vstack([np.hstack(t[i:i + 4]) for i in range(0, len(t), 4)]), [cv2.IMWRITE_JPEG_QUALITY, 75])
        print("pair 클래스 지정 필요:", [(n, len(b)) for n, b in todo_pair])
    print("라벨:", dict(seen))


if __name__ == "__main__":
    main()
