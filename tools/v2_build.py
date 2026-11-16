# -*- coding: utf-8 -*-
"""
2차 학습 데이터셋 만들기 (노트북)
- 1차 데이터(Roboflow zip): 증강본 3장 중 원본마다 1장만, 폴리곤 라벨은 박스로 변환, 전부 train
- 새 촬영(data/collect/<set>): 라벨 파일이 있는 사진만 사용(박스 못 찾은 사진 제외)
- 학습:검증:시험 = 약 8:1:1, 단 사진 단위가 아니라 "장면(순회 tag) 단위"로 나눔
  (연속 촬영이라 이웃 사진이 거의 같음 -> 사진 단위로 섞으면 시험 점수가 부풀려짐)
  · 1차 원본: 사진마다 다른 장면이라 원본 단위로 8:1:1 (seed 고정)
  · 시험(test): 흰 A4 시험지(data/testset/white, 사람 확인 정답) + 매트 시험지(data/testset/mat) + 여러 물체 m09 + 책상 d02
  · 검증(val): 물체 1개 중 3개(비타500 병B·지우개 맨것·병B 뚜껑 열림) + 여러 물체 m04
- 출력: data/v2/images|labels/{train,val,test}, data/v2/data.yaml, data/v2/counts.json(클래스별 장수, PPT 근거용)
사용: python tools/v2_build.py [zip경로] [수집폴더 ...]
"""
import os
import re
import json
import random
import shutil
import sys
import zipfile

import cv2
import numpy as np
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v2_common import NAMES  # noqa: E402

OUT = os.path.abspath("data/v2")
ZIP = sys.argv[1] if len(sys.argv) > 1 else "object detected.v1i.yolov11.zip"
SETS = sys.argv[2:] or ["data/collect/train2", "data/collect/train3b"]
VAL_TAGS = {"s103_vita_b", "s106_eraser_bare", "s109_vita_b_nocap", "m04", "x06_battery"}  # 11/16 밤: 8:1:1 맞추려 AA 묶음 추가  # 같은 클래스의 다른 물건이 train에 남는 것만
TEST_TAGS = {"m09", "d02"}
TESTSETS = ["data/testset/mat2_eval"]  # 11/16 밤: L1 Test = 매트 시험지 2차(판단불가 가림). 흰 A4는 1차 비교용 참고로 따로 채점  # 사람이 정답 확인한 시험지 -> 전부 test


def split_of(tag):
    if tag.startswith("fxv_"):  # 고정 촬영: 물건마다 5장 중 1장 검증
        return "val"
    return "test" if tag in TEST_TAGS else "val" if tag in VAL_TAGS else "train"


def cap_cut(tag, lab):
    """비타500 병(뚜껑 닫힘/열림으로 클래스가 갈리는 것)인데 박스가 화면 위·좌·우 끝에 닿으면 뚜껑이 안 보일 수 있음
    -> 사진만으로 판단 불가라 제외 (11/16 밤 사용자 원칙). 라벨 손상 병(vita_label)은 라벨로 판단 가능해 유지"""
    if tag.startswith("fx") or not re.search(r"vita_[ab]", tag):  # fx = 고정 촬영, 뚜껑 보임 사용자 확인 완료
        return False
    for l in lab.splitlines():
        if l.strip():
            _, x, y, w, h = map(float, l.split())
            if y - h / 2 < 0.01 or x - w / 2 < 0.01 or x + w / 2 > 0.99:
                return True
    return False


def fix_old(lab, img):
    """1차 데이터·흰 A4 시험지 정리 (11/16 사용자 결정): 캡슐류 사진은 제외(None), 빨강 큐브는 square->defective.
    박스 안 색(HSV)으로 판별: 캡슐=주황(채도 높음), 빨강 큐브=빨강 색상."""
    H, W = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    out = []
    for l in lab.splitlines():
        if not l.strip():
            continue
        c, x, y, w, h = l.split()
        c = int(c)
        x1, y1 = int((float(x) - float(w) / 2) * W), int((float(y) - float(h) / 2) * H)
        x2, y2 = int((float(x) + float(w) / 2) * W), int((float(y) + float(h) / 2) * H)
        roi = hsv[max(0, y1):y2, max(0, x1):x2].reshape(-1, 3)
        sat = roi[roi[:, 1] > 80]  # 색이 있는 픽셀만
        hue = float(np.median(sat[:, 0])) if len(sat) > 0.15 * len(roi) else -1
        if c == 1:  # 1차 ball = 닫힌 캡슐
            return None
        if c == 4 and 5 <= hue <= 22 and float(np.median(roi[:, 2])) > 110:  # 주황 캡슐 반쪽
            return None
        if c == 6 and (0 <= hue < 8 or hue > 165):  # 빨강 큐브 -> 얼룩 큐브 대용(불량)
            c = 4
        out.append("%d %s %s %s %s\n" % (c, x, y, w, h))
    return "".join(out)


def to_box(line):
    v = line.split()
    c, xy = v[0], [float(t) for t in v[1:]]
    if len(xy) > 4:
        xs, ys = xy[0::2], xy[1::2]
        xy = [(min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys)]
    return "%s %.6f %.6f %.6f %.6f\n" % (c, *xy)


def put(split, name, img_bytes_or_path, label_text, cnt):
    dst = os.path.join(OUT, "images", split, name)
    if isinstance(img_bytes_or_path, bytes):
        open(dst, "wb").write(img_bytes_or_path)
    else:
        shutil.copy(img_bytes_or_path, dst)
    open(os.path.join(OUT, "labels", split, name.rsplit(".", 1)[0] + ".txt"), "w").write(label_text)
    for c in {int(l.split()[0]) for l in label_text.splitlines() if l.strip()} or {-1}:
        cnt[split][c] += 1


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    for s in ("train", "val", "test"):
        os.makedirs(os.path.join(OUT, "images", s))
        os.makedirs(os.path.join(OUT, "labels", s))
    cnt = {s: Counter() for s in ("train", "val", "test")}
    rnd = random.Random(0)

    # 1차 데이터: 원본마다 1장
    z = zipfile.ZipFile(ZIP)
    seen = set()
    dropped = 0
    for n in sorted(z.namelist()):
        if not (n.startswith("train/labels/") and n.endswith(".txt")):
            continue
        stem = os.path.basename(n)[:-4]
        orig = re.sub(r"\.rf\..*", "", stem)
        if orig in seen:
            continue
        seen.add(orig)
        lab = "".join(to_box(l) for l in z.read(n).decode().splitlines() if l.strip())
        ib = z.read("train/images/%s.jpg" % stem)
        lab = fix_old(lab, cv2.imdecode(np.frombuffer(ib, np.uint8), 1))
        x = rnd.random()
        if lab is None:
            dropped += 1
            continue
        put("test" if x < 0.1 else "val" if x < 0.2 else "train", "v1_%s.jpg" % re.sub(r"\W", "_", orig), ib, lab, cnt)
    print("1차 원본", len(seen), "장 중 캡슐 사진", dropped, "장 제외 -> 8:1:1")

    # 시험지 (흰 A4: 채점에 쓰는 번호만, 매트: 라벨 있는 것 전부)
    for root in TESTSETS:
        lst = os.path.join(root, "eval_ALL.txt")
        if os.path.exists(lst):
            names = [os.path.basename(l.strip()) for l in open(lst) if l.strip()]
        elif os.path.isdir(os.path.join(root, "labels")):
            names = [f[:-4] + ".jpg" for f in os.listdir(os.path.join(root, "labels"))]
        else:
            print("없음(건너뜀):", root)
            continue
        sname = "ts_" + os.path.basename(root)
        kept = 0
        for n in names:
            ip = os.path.join(root, "images", n)
            lab = open(os.path.join(root, "labels", n[:-4] + ".txt")).read()
            if "white" in root:  # 1차 시절 시험지만 캡슐 정리 (매트 시험지 2차는 정답 그대로)
                lab = fix_old(lab, cv2.imread(ip))
            if lab is None:
                continue
            put("test", "%s_%s" % (sname, n), ip, lab, cnt)
            kept += 1
        print(root, len(names), "장 중", kept, "장 -> test (캡슐 장면 제외)")

    # 새 촬영
    capcut = Counter()
    for root in SETS:
        sname = os.path.basename(os.path.normpath(root))
        if not os.path.isdir(os.path.join(root, "labels")):
            print("없음(건너뜀):", root)
            continue
        for f in sorted(os.listdir(os.path.join(root, "labels"))):
            img = os.path.join(root, "images", f[:-4] + ".jpg")
            if not os.path.exists(img):
                continue
            tag = f.rsplit("_", 1)[0]
            split = split_of(tag)
            lab = open(os.path.join(root, "labels", f)).read()
            if cap_cut(tag, lab):
                capcut[tag] += 1
                continue
            put(split, "%s_%s.jpg" % (sname, f[:-4]), img, lab, cnt)
    print("뚜껑 잘린 병 사진 제외(사진만으로 정상/뚜껑열림 판단 불가):", dict(capcut))

    open(os.path.join(OUT, "data.yaml"), "w").write(
        "path: %s\ntrain: images/train\nval: images/val\ntest: images/test\nnames: %s\n" % (OUT.replace("\\", "/"), NAMES))
    tot = {s: len(os.listdir(os.path.join(OUT, "images", s))) for s in cnt}
    alln = sum(tot.values())
    out = {"images": tot, "ratio": {s: round(n / alln, 3) for s, n in tot.items()},
           "per_class": {s: {(NAMES[c] if c >= 0 else "빈배경"): n for c, n in sorted(cnt[s].items())} for s in cnt}}
    json.dump(out, open(os.path.join(OUT, "counts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("사진 수", tot, "비율", out["ratio"])
    print("클래스별 사진 수 (사진에 그 클래스가 1개 이상)")
    for s in cnt:
        print(" ", s, out["per_class"][s])


if __name__ == "__main__":
    main()
