# -*- coding: utf-8 -*-
"""
3차 학습 데이터 = data/v2 (2차 그대로) + 팀 Roboflow v2 내보내기(data/roboflow_v2i)의 새 사진
- 20261111_* (흰 A4 폰 사진)은 1차 데이터와 같은 사진 -> 이미 v2에 있음(캡슐 제외·빨강 큐브 defective 처리됨) -> 건너뜀
- 새 사진(11/21 탁구공, 0000xx 책상 병·건전지)만 추가, Roboflow 증강본(3배)은 원본 1장만 사용
- 클래스: Roboflow 6개 [AA, ball, bita500, cup, defective, square] -> 우리 7개 (square 5 -> 6)
- 뚜껑 잘린 bita500(박스가 위·좌·우 끝에 닿음)은 사진만으로 판단 불가 -> 사진 제외
- test는 v2와 동일(매트 시험지, 사람 확인 정답) -> v2c와 공정 비교. 새 사진의 Roboflow valid/test는
  같은 연속 촬영 프레임이 train에도 있어 test로 쓰면 누수 -> val로만 사용
출력: data/v3/ (data.yaml, counts.json)
"""
import glob
import json
import os
import re
import shutil
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v2_common import NAMES  # noqa: E402

SRC = os.path.abspath("data/roboflow_v2i")
V2 = os.path.abspath("data/v2")
OUT = os.path.abspath("data/v3")
MAP = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 6}
SPLIT = {"train": "train", "valid": "val", "test": "val"}


def to_box(line):
    v = line.split()
    c, xy = int(v[0]), [float(t) for t in v[1:]]
    if len(xy) > 4:  # 폴리곤 -> 외접 박스
        xs, ys = xy[0::2], xy[1::2]
        xy = [(min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys)]
    return MAP[c], xy


def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    shutil.copytree(V2, OUT)
    cnt = {s: Counter() for s in ("train", "val", "test")}
    for s in cnt:  # v2 몫 집계
        for f in glob.glob(os.path.join(OUT, "labels", s, "*.txt")):
            for c in {int(l.split()[0]) for l in open(f) if l.strip()} or {-1}:
                cnt[s][c] += 1
    seen, skip_old, capcut, added = set(), 0, 0, Counter()
    for rs, split in SPLIT.items():
        for f in sorted(glob.glob(os.path.join(SRC, rs, "labels", "*.txt"))):
            stem = os.path.basename(f)[:-4]
            orig = re.sub(r"_(jpg|png|jpeg)\.rf\..*", "", stem)
            if orig in seen:
                continue
            seen.add(orig)
            if orig.startswith("20261111"):
                skip_old += 1
                continue
            boxes = [to_box(l) for l in open(f).read().splitlines() if l.strip()]
            if any(c == 2 and (y - h / 2 < 0.01 or x - w / 2 < 0.01 or x + w / 2 > 0.99) for c, (x, y, w, h) in boxes):
                capcut += 1
                continue
            name = "rf2_%s" % re.sub(r"\W", "_", orig)
            shutil.copy(os.path.join(SRC, rs, "images", stem + ".jpg"), os.path.join(OUT, "images", split, name + ".jpg"))
            open(os.path.join(OUT, "labels", split, name + ".txt"), "w").write(
                "".join("%d %.6f %.6f %.6f %.6f\n" % (c, *xy) for c, xy in boxes))
            added[split] += 1
            for c in {c for c, _ in boxes} or {-1}:
                cnt[split][c] += 1
    open(os.path.join(OUT, "data.yaml"), "w").write(
        "path: %s\ntrain: images/train\nval: images/val\ntest: images/test\nnames: %s\n" % (OUT.replace("\\", "/"), NAMES))
    tot = {s: len(os.listdir(os.path.join(OUT, "images", s))) for s in cnt}
    alln = sum(tot.values())
    out = {"images": tot, "ratio": {s: round(n / alln, 3) for s, n in tot.items()}, "added_from_roboflow": dict(added),
           "per_class": {s: {(NAMES[c] if c >= 0 else "빈배경"): n for c, n in sorted(cnt[s].items())} for s in cnt}}
    json.dump(out, open(os.path.join(OUT, "counts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("Roboflow 원본", len(seen), "장 | 1차와 중복(11/11) 건너뜀", skip_old, "| 뚜껑 잘린 bita500 제외", capcut, "| 추가", dict(added))
    print("사진 수", tot, "비율", out["ratio"])
    for s in cnt:
        print(" ", s, out["per_class"][s])


if __name__ == "__main__":
    main()
