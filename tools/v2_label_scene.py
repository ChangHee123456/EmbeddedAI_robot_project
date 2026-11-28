# -*- coding: utf-8 -*-
"""
여러 물체 장면 라벨 (노트북) - 장면별 물건 목록으로 범위를 좁힌 자동 라벨
- 한 장면(순회)에서는 팔만 움직이고 물건은 그대로 -> 장면마다 "물체 종류 -> 클래스" 표(SCENES)를 사람이/Claude가 사진 보고 작성
- 박스: 물체 종류별로 Grounding DINO 를 따로 실행 (물체 1개 라벨과 같은 방식, 종류별 크기 제한)
- 클래스: 표에서 결정
  · 종류가 클래스 하나에만 대응 -> 그 클래스
  · 큐브 -> 박스 안 색(빨강=defective 얼룩 큐브 대용, 그 외=square)
  · 클래스 후보가 둘 이상(예: 뚜껑 닫힌 병+열린 병) -> 임시 모델을 그 후보로만 제한해 고름, 못 고르면 '?' -> 사진 보류
- 수정: fix.txt "사진이름 번호=클래스|del", 빼기: drop.txt
- 확인용: <root>/check/scene_<tag>.jpg
사용: python tools/v2_label_scene.py <수집폴더> <임시모델.pt> [scene표 이름: train|test]
"""
import json
import os
import sys
from collections import defaultdict

import cv2
import numpy as np
import torch
from PIL import Image
from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor
from ultralytics import YOLO

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v2_common import NAMES  # noqa: E402

GD = "IDEA-Research/grounding-dino-tiny"
KIND = {  # 물체 종류: (GDINO 프롬프트, 최대 면적 비율, 점수 기준)
    "battery": ("battery.", 0.12, 0.30),
    "eraser": ("eraser.", 0.12, 0.30),
    "ball": ("ping pong ball.", 0.15, 0.30),
    "cup": ("paper cup.", 0.6, 0.30),
    "bottle": ("bottle.", 0.6, 0.30),
    "cube": ("cube.", 0.10, 0.35),  # 마지막: 건전지 등을 큐브로 먼저 가져가는 것 방지, 매트 아이콘 칸(큼) 제외
}
ORDER = list(KIND)  # 위 순서대로 찾음 (먼저 찾은 박스와 겹치면 나중 것은 버림)
CAP = "cap"  # 병: 주황 뚜껑 보이면 bita500, 병 윗부분이 보이는데 주황 없으면 defective, 윗부분 잘리면 '?'

D, B, C, A, S, E, BL = "defective", "bita500", "cup", "AA", "square", "eraser", "ball"
COLOR = "color"  # 큐브: 색으로 판별
# 장면 표 (11/16 Claude가 장면별 6장 보고 작성, 사용자 검토 대상)
SCENES = {
    "train": {
        "m00": {"eraser": E, "cup": C, "cube": COLOR, "bottle": D},
        "m01": {"bottle": D, "ball": BL, "battery": A, "eraser": E},
        "m02": {"bottle": D, "battery": A, "cube": COLOR},
        "m03": {"bottle": CAP, "cube": COLOR, "battery": A, "ball": BL},
        "m04": {"cup": [C, D], "cube": COLOR, "ball": BL, "eraser": E},
        "m05": {"cup": [C, D], "cube": COLOR, "ball": [BL, D], "battery": A},
        "m06": {"cup": [C, D], "eraser": E, "cube": COLOR, "bottle": CAP},
        "m07": {"cup": C, "cube": COLOR, "bottle": B, "ball": [BL, D]},
        "m08": {"bottle": D, "eraser": E, "cup": C, "ball": [BL, D]},
        "m09": {"bottle": CAP, "ball": BL, "battery": A, "cup": [C, D], "cube": COLOR},
        "m10": {"bottle": B, "cube": COLOR, "ball": BL, "battery": A},
        "m11": {"bottle": D, "ball": [BL, D], "battery": A},
        "d00": {"cup": C, "cube": COLOR, "battery": A},
        "d01": {"bottle": B, "battery": A, "cube": COLOR, "ball": BL},
        "d02": {"bottle": [None], "eraser": E, "ball": BL},
    },
    "test": {  # 매트 시험지 (정답 -> 초안 후 사진별로 사람이 꼭 확인)
        "t00": {"cup": [C, D], "battery": A, "bottle": CAP, "cube": COLOR, "ball": [BL, D]},
        "t01": {"bottle": CAP, "cube": COLOR, "cup": [C, D]},
        "t02": {"eraser": E, "ball": [BL, D], "cube": COLOR, "cup": [C, D], "battery": A},
        "t03": {"cube": COLOR, "ball": [BL, D], "cup": [C, D], "battery": A, "eraser": E},
        "t04": {"cup": [C, D], "eraser": E, "battery": A, "bottle": CAP, "ball": [BL, D], "cube": COLOR},
    },
}


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0


def is_red(bgr, b):
    x1, y1, x2, y2 = [int(v) for v in b]
    hsv = cv2.cvtColor(bgr[max(0, y1):y2, max(0, x1):x2], cv2.COLOR_BGR2HSV).reshape(-1, 3)
    if len(hsv) == 0:
        return False
    red = ((hsv[:, 0] < 8) | (hsv[:, 0] > 165)) & (hsv[:, 1] > 100) & (hsv[:, 2] > 60)
    return float(red.mean()) > 0.15


def cap_class(bgr, b):
    x1, y1, x2, y2 = [int(v) for v in b]
    if y1 <= 4:  # 병 윗부분이 화면 위로 잘림 -> 판단 불가
        return None
    top = cv2.cvtColor(bgr[y1:y1 + max(4, (y2 - y1) // 5), max(0, x1):x2], cv2.COLOR_BGR2HSV).reshape(-1, 3)
    orange = ((top[:, 0] >= 5) & (top[:, 0] <= 22) & (top[:, 1] > 120) & (top[:, 2] > 120))
    return NAMES.index(B) if float(orange.mean()) > 0.12 else NAMES.index(D)


def main():
    root, wpath = sys.argv[1], sys.argv[2]
    table = SCENES[sys.argv[3] if len(sys.argv) > 3 else "train"]
    rows = [json.loads(l) for l in open(os.path.join(root, "meta.jsonl"), encoding="utf-8") if l.strip()]
    for r in rows:
        if "tag" not in r and "note" in r:
            r["tag"] = dict(kv.split("=", 1) for kv in r["note"].split(";") if "=" in kv).get("scene", "x")
    rows = [r for r in rows if r.get("tag") in table]
    fixes = defaultdict(dict)
    if os.path.exists(os.path.join(root, "fix.txt")):
        for l in open(os.path.join(root, "fix.txt"), encoding="utf-8"):
            if l.strip():
                stem, kv = l.split()
                k, v = kv.split("=")
                fixes[stem][int(k)] = v
    dp = os.path.join(root, "drop.txt")
    drop = {l.strip() for l in open(dp)} if os.path.exists(dp) else set()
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
        lab = os.path.join(root, "labels", stem + ".txt")
        spec = table[r["tag"]]
        img = Image.open(path).convert("RGB")
        W, H = img.size
        bgr = cv2.imread(path)
        boxes = []  # [cls(int|None), box, kind]
        for kind in [k for k in ORDER if k in spec]:
            target = spec[kind]
            prompt, amax, th = KIND[kind]
            inp = proc(images=img, text=prompt, return_tensors="pt").to(dev)
            with torch.no_grad():
                o = gd(**inp)
            g = proc.post_process_grounded_object_detection(
                o, inp.input_ids, threshold=th, text_threshold=th, target_sizes=[img.size[::-1]])[0]
            cand = sorted([(float(s), [float(v) for v in b]) for s, b in zip(g["scores"], g["boxes"])
                           if (b[2] - b[0]) * (b[3] - b[1]) < amax * W * H], key=lambda z: -z[0])
            for s, b in cand:
                if any(iou(b, x[1]) > 0.5 for x in boxes):
                    continue
                if target == CAP:
                    c = cap_class(bgr, b)
                elif target == COLOR:
                    c = NAMES.index(D) if is_red(bgr, b) else NAMES.index(S)
                elif isinstance(target, str):
                    c = NAMES.index(target)
                elif target == [None]:  # 사람이 직접 지정해야 하는 경우
                    c = None
                else:  # 후보 여러 개: 임시 모델을 후보로만 제한
                    ids = [NAMES.index(t) for t in target]
                    p = yolo.predict(path, imgsz=640, conf=0.05, classes=ids, verbose=False)[0].boxes
                    best = max(((iou(b, pb.tolist()), int(pc)) for pc, pb in zip(p.cls.tolist(), p.xyxy)), default=(0, None))
                    c = best[1] if best[0] >= 0.4 else None
                boxes.append([c, b, kind])
        for k, v in fixes.get(stem, {}).items():
            if k < len(boxes):
                boxes[k][0] = "del" if v == "del" else NAMES.index(v)
        im = bgr.copy()
        for k, (c, b, kind) in enumerate(boxes):
            if c == "del":
                continue
            col = (0, 0, 255) if c is None else (0, 255, 0)
            cv2.rectangle(im, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), col, 3)
            cv2.putText(im, "%d %s" % (k, "?" if c is None else NAMES[c]), (int(b[0]) + 3, max(24, int(b[1]) - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, col, 2)
        cv2.putText(im, stem, (6, H - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 0, 0), 2)
        tiles[r["tag"]].append(cv2.resize(im, (320, 240)))
        if stem in drop or any(c is None for c, _, _ in boxes):
            if stem not in drop:
                review.append(stem)
            if os.path.exists(lab):
                os.remove(lab)
            continue
        with open(lab, "w") as f:
            for c, b, _ in boxes:
                if c != "del":
                    f.write("%d %.6f %.6f %.6f %.6f\n" % (c, (b[0] + b[2]) / 2 / W, (b[1] + b[3]) / 2 / H,
                                                          (b[2] - b[0]) / W, (b[3] - b[1]) / H))
    for tag, t in tiles.items():
        while len(t) % 4:
            t.append(t[0] * 0)
        cv2.imwrite(os.path.join(root, "check", "scene_%s.jpg" % tag),
                    cv2.vconcat([cv2.hconcat(t[i:i + 4]) for i in range(0, len(t), 4)]), [cv2.IMWRITE_JPEG_QUALITY, 80])
    open(os.path.join(root, "review.txt"), "w").write("".join(s + "\n" for s in review))
    print("완료 %d장, 보류('?') %d장 -> review.txt, 확인용 %s/check/scene_*.jpg" % (len(rows), len(review), root))


if __name__ == "__main__":
    main()
