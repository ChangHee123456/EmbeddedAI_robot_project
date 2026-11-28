# -*- coding: utf-8 -*-
"""
물체 1개 사진 자동 라벨 (노트북)
- meta.jsonl 의 items 가 물체 코드 1개인 사진만 처리 (multi/빈 배경은 건너뜀, 빈 배경은 빈 라벨 생성)
- 박스: Grounding DINO(tiny), 물체별 프롬프트로 점수 가장 높은 박스 1개
- 클래스: 촬영 기록(코드)에서 결정 -> 사람이 이름을 붙이지 않음
- 박스를 못 찾은 사진은 라벨을 만들지 않고 missing.txt 에 기록 (학습에서 제외)
- 작은 물체는 화면 15% 넘는 박스 거부 / 사람이 drop.txt 에 적은 사진은 제외 (다시 실행하면 전부 새로 만듦)
- 확인용 모아보기: <root>/check/single_<tag>.jpg (사진 위에 박스와 클래스)
사용: python tools/v2_label_single.py data/collect/train2
"""
import json
import os
import sys
from collections import defaultdict

import cv2
import torch
from PIL import Image
from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v2_common import CODES, NAMES, cls7  # noqa: E402

MODEL = "IDEA-Research/grounding-dino-tiny"
MAX_AREA = 0.45  # 큰 물체(병·컵): 이보다 큰 박스는 매트/종이로 보고 제외
SMALL = {"battery", "pingpong", "pingpong_dented", "eraser_sleeve", "eraser_bare", "cube_yellow", "cube_red"}
MAX_AREA_SMALL = 0.15  # 작은 물체: 물체가 화면에 없을 때 흰 칸 전체 등을 잘못 고르는 것 방지


def best_box(proc, model, dev, img, prompt, max_area):
    for th in (0.25, 0.15):
        inp = proc(images=img, text=prompt, return_tensors="pt").to(dev)
        with torch.no_grad():
            o = model(**inp)
        r = proc.post_process_grounded_object_detection(
            o, inp.input_ids, threshold=th, text_threshold=th, target_sizes=[img.size[::-1]])[0]
        W, H = img.size
        c = [(float(s), [float(v) for v in b]) for s, b in zip(r["scores"], r["boxes"])
             if (b[2] - b[0]) * (b[3] - b[1]) < max_area * W * H]
        if c:
            return max(c)
    return None


def main():
    root = sys.argv[1]
    rows = [json.loads(l) for l in open(os.path.join(root, "meta.jsonl"), encoding="utf-8") if l.strip()]
    os.makedirs(os.path.join(root, "labels"), exist_ok=True)
    os.makedirs(os.path.join(root, "check"), exist_ok=True)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    proc = AutoProcessor.from_pretrained(MODEL)
    model = AutoModelForZeroShotObjectDetection.from_pretrained(MODEL).to(dev).eval()
    missing, tiles = [], defaultdict(list)
    dp = os.path.join(root, "drop.txt")  # 사람이 확인 후 뺄 사진 이름(확장자 없이) 한 줄씩
    drop = {l.strip() for l in open(dp)} if os.path.exists(dp) else set()
    for r in rows:
        code, stem = r.get("items", ""), r["file"][:-4]
        lab = os.path.join(root, "labels", stem + ".txt")
        if code == "":  # 빈 배경
            open(lab, "w").close()
            continue
        if code not in CODES:
            continue
        img = Image.open(os.path.join(root, "images", r["file"])).convert("RGB")
        W, H = img.size
        bb = None if stem in drop else best_box(proc, model, dev, img, CODES[code][2],
                                                   MAX_AREA_SMALL if code in SMALL else MAX_AREA)
        im = cv2.imread(os.path.join(root, "images", r["file"]))
        if bb is None:
            missing.append(r["file"])
            if os.path.exists(lab):
                os.remove(lab)
            cv2.putText(im, "MISSING", (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 3)
        else:
            s, (x1, y1, x2, y2) = bb
            c = cls7(code)
            with open(lab, "w") as f:
                f.write("%d %.6f %.6f %.6f %.6f\n" % (c, (x1 + x2) / 2 / W, (y1 + y2) / 2 / H, (x2 - x1) / W, (y2 - y1) / H))
            cv2.rectangle(im, (int(x1), int(y1)), (int(x2), int(y2)), (0, 255, 0), 3)
            cv2.putText(im, "%s %.2f" % (NAMES[c], s), (int(x1) + 3, max(24, int(y1) - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
        cv2.putText(im, stem, (6, H - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 0), 2)
        tiles[r["tag"]].append(cv2.resize(im, (240, 180)))
    for tag, t in tiles.items():
        while len(t) % 6:
            t.append(t[0] * 0)
        cv2.imwrite(os.path.join(root, "check", "single_%s.jpg" % tag),
                    cv2.vconcat([cv2.hconcat(t[i:i + 6]) for i in range(0, len(t), 6)]), [cv2.IMWRITE_JPEG_QUALITY, 80])
    with open(os.path.join(root, "missing.txt"), "w") as f:
        f.write("".join(m + "\n" for m in missing))
    print("완료. 박스 못 찾음 %d장 -> missing.txt, 확인용 %s/check/" % (len(missing), root))


if __name__ == "__main__":
    main()
