"""4.3차 데이터 만들기 (12/3): data/v4_2 복사 + 라벨 오류 수정 + 여러 물체 장면 70장.

- tools/v4_3_train2_fix.json : train2(11/16 순회 촬영) 88장. 물체가 화면을 벗어난 프레임에 남은 박스
    del  = 물체 없는 곳(매트 아이콘, 빨간 카드, 키보드, 빈 매트) -> 박스 삭제
    mask = 실제 물체 조각이나 판단 불가 -> 박스 자리를 회색(114)으로 칠하고 박스 삭제
- tools/v4_3_extra_fix.json : 라벨 없는 물체 조각 9곳 회색 처리, test rf4_000017 빈 라벨에 병 2개 추가
- 뚜껑 잘린 정상 병 39장 다시 넣음 (tools/v4_3_capcut_readd.json)
- 여러 물체: 바탕화면 비전_4.3_여러물체_최종 (사용자 라벨 + 12/3 수정). m00~m09 train, m10~m11 val
- 12/3 관측 자세 새 촬영: 바탕화면 비전_4.3_새촬영_최종 (사용자 라벨 + 3건 수정, 163장)
    A 손상 병 / B 노란 정상 병 / C 둘 섞기 / D 여러 물체 / F 새 종이컵 / Z 12/2 ZERO 관측 자세
    파트마다 10장 중 1장(번호순 5,15,..번째) val, 나머지 train. TEST_ 17장은 test_look (학습 안 씀)
- data/v4_2 는 건드리지 않음. test 89장은 rf4_000017 라벨만 바뀜

사용: py tools/v4_3_build.py "<여러물체_최종 폴더>" "<새촬영_최종 폴더>"
"""
import json, shutil, sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC, DST = ROOT / "data/v4_2", ROOT / "data/v4_3"
MULTI = Path(sys.argv[1])
NEWSHOT = Path(sys.argv[2])
GRAY = (114, 114, 114)


def imread(p):
    return cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)


def imwrite(p, im):
    cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tofile(str(p))


def fill(im, b, pad=4):
    H, W = im.shape[:2]
    x, y, w, h = b
    im[max(0, int((y - h / 2) * H) - pad):min(H, int((y + h / 2) * H) + pad),
       max(0, int((x - w / 2) * W) - pad):min(W, int((x + w / 2) * W) + pad)] = GRAY


def find_img(split, stem):
    return next((DST / "images" / split).glob(stem + ".*"))


if DST.exists():
    sys.exit(f"{DST} 이미 있음. 지우고 다시 실행")
shutil.copytree(SRC / "images", DST / "images")
shutil.copytree(SRC / "labels", DST / "labels")
log = Counter()

# 1) train2 박스 오류
for key, v in json.loads((ROOT / "tools/v4_3_train2_fix.json").read_text()).items():
    split, stem = key.split("/")
    lf = DST / "labels" / split / (stem + ".txt")
    rows = [l.split() for l in lf.read_text().splitlines() if l.strip()]
    keep = []
    if v["act"] == "mask":
        ip = find_img(split, stem); im = imread(ip)
    for i, r in enumerate(rows, 1):
        if i in v["lines"]:
            if v["act"] == "mask":
                fill(im, list(map(float, r[1:])))
            log["train2_" + v["act"]] += 1
        else:
            keep.append(" ".join(r))
    if v["act"] == "mask":
        imwrite(ip.with_suffix(".jpg"), im)
        if ip.suffix.lower() != ".jpg":
            ip.unlink()
    lf.write_text("\n".join(keep) + ("\n" if keep else ""))

# 2) 라벨 없는 조각 가리기, rf4_000017 라벨 추가
extra = json.loads((ROOT / "tools/v4_3_extra_fix.json").read_text())
for e in extra["mask_unlabeled"]:
    split, stem = e["img"].split("/")
    ip = find_img(split, stem); im = imread(ip); fill(im, e["box"]); imwrite(ip, im)
    log["unlabeled_mask"] += 1
rf = DST / "labels/test/rf4_000017_jpg.rf.4134c83cce95433d1954090235171cf5.txt"
rf.write_text("".join(f"{a['cls']} " + " ".join(f"{v:.6f}" for v in a["box"]) + "\n" for a in extra["rf4_000017_add"]))
log["rf4_000017_add"] += 2

# 3) 여러 물체 장면
for lf in sorted((MULTI / "labels").glob("m*.txt")):
    split = "val" if lf.stem[:3] in ("m10", "m11") else "train"
    ip = next((MULTI / "images").glob(lf.stem + ".*"))
    shutil.copy2(ip, DST / "images" / split / ("multi_" + ip.name))
    shutil.copy2(lf, DST / "labels" / split / ("multi_" + lf.name))
    log["multi_" + split] += 1

# 4) 뚜껑이 잘려 예전에 뺀 정상 병 39장 (라벨 멀쩡 -> bita500, 새 규칙). 조각 5장은 회색 처리
cc = json.loads((ROOT / "tools/v4_3_capcut_readd.json").read_text())
T2 = ROOT / "data/collect/train2"
for stem in cc["add"] + cc["add_masked"]:
    ip = next((T2 / "images").glob(stem + ".*"))
    rows = [l for l in (T2 / "labels" / (stem + ".txt")).read_text().splitlines() if l.strip()]
    assert all(r.split()[0] == "2" for r in rows), stem
    out = DST / "images/train" / ("train2_" + stem + ".jpg")
    if stem in cc["add_masked"]:
        im = imread(ip)
        for r in rows:
            fill(im, list(map(float, r.split()[1:])))
        imwrite(out, im); rows = []
    else:
        shutil.copy2(ip, out)
    (DST / "labels/train" / ("train2_" + stem + ".txt")).write_text("\n".join(rows) + ("\n" if rows else ""))
    log["capcut_readd"] += 1

# 5) 12/3 관측 자세 새 촬영
by_part = {}
for lf in sorted((NEWSHOT / "labels").glob("*.txt")):
    by_part.setdefault(lf.stem.split("_")[0], []).append(lf)
for part, lfs in by_part.items():
    for i, lf in enumerate(lfs):
        split = "test_look" if part == "TEST" else ("val" if i % 10 == 5 else "train")
        (DST / "images" / split).mkdir(exist_ok=True); (DST / "labels" / split).mkdir(exist_ok=True)
        shutil.copy2(NEWSHOT / "images" / (lf.stem + ".jpg"), DST / "images" / split / ("look_" + lf.stem + ".jpg"))
        shutil.copy2(lf, DST / "labels" / split / ("look_" + lf.name))
        log["look_" + split] += 1

# 6) 균형: "라벨 멀쩡 + 입구 열림 = defective"(뚜껑 없는 병, 고유 36장)를 장당 4번씩 넣음
#    "라벨 멀쩡 + 뚜껑 잘림 = bita500"(106개)이 늘어 입구를 무시하고 라벨만 보게 되는 것을 막기 위함
NOCAP_TIMES = 4
groups = {}
for lf in (DST / "labels/train").glob("*nocap*.txt"):
    base = lf.stem[:-3] if lf.stem.endswith(("_x1", "_x2")) else lf.stem
    groups.setdefault(base, []).append(lf)
for base, lfs in groups.items():
    src = DST / "labels/train" / (base + ".txt")
    ip = next((DST / "images/train").glob(base + ".*"))
    for k in range(len(lfs) + 1, NOCAP_TIMES + 1):
        shutil.copy2(ip, ip.with_name(f"{base}_r{k}{ip.suffix}"))
        shutil.copy2(src, src.with_name(f"{base}_r{k}.txt"))
        log["nocap_oversample"] += 1

(DST / "data.yaml").write_text(
    f"path: {DST.as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\n"
    "names: ['AA', 'ball', 'bita500', 'cup', 'defective', 'eraser', 'square']\n")
cnt = {}
for s in ("train", "val", "test", "test_look"):
    c = Counter()
    for f in (DST / "labels" / s).glob("*.txt"):
        c.update(l.split()[0] for l in f.read_text().splitlines() if l.strip())
    cnt[s] = {"images": len(list((DST / "images" / s).iterdir())), "boxes": dict(sorted(c.items()))}
json.dump({"base": "data/v4_2", "fixes": dict(log), "counts": cnt}, open(DST / "counts_v4_3.json", "w"), indent=1, ensure_ascii=False)
print(dict(log)); print(json.dumps(cnt, ensure_ascii=False))
