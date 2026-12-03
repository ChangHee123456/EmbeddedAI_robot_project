"""v4.2 대 v4.3 비교 (12/3).
1) 기존 시험 89장, 관측 자세 시험 17장(test_look): mAP50, mAP50-95
2) 병 하나하나 판정: 정답 박스와 IoU 0.5 이상인 예측의 클래스 (conf 0.25)
   - test_look 의 병
   - 뚜껑 없는 병(입구 열림 = defective) val+test 14장  <- v4.3 에서 bita500 으로 바뀌면 문제
사용: .venv/Scripts/python.exe tools/v4_3_compare.py
"""
import json
from collections import Counter
from pathlib import Path

from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data/v4_3"
NAMES = ['AA', 'ball', 'bita500', 'cup', 'defective', 'eraser', 'square']
MODELS = {"v4.2": ROOT / "runs_v2/v4_2/weights/best.pt", "v4.3": ROOT / "runs_v2/v4_3/weights/best.pt"}


def iou(a, b):
    ax1, ay1, ax2, ay2 = a[0] - a[2] / 2, a[1] - a[3] / 2, a[0] + a[2] / 2, a[1] + a[3] / 2
    bx1, by1, bx2, by2 = b[0] - b[2] / 2, b[1] - b[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    i = max(0, min(ax2, bx2) - max(ax1, bx1)) * max(0, min(ay2, by2) - max(ay1, by1))
    return i / (a[2] * a[3] + b[2] * b[3] - i + 1e-9)


def bottle_check(model, imgs):
    """정답 병마다 (정답, 예측) 쌍. 예측 없음 = 'miss'."""
    out = Counter(); wrong = []
    for r in model.predict([str(p) for p in imgs], conf=0.25, iou=0.5, agnostic_nms=True, verbose=False):
        p = Path(r.path); lf = p.parent.parent.parent / "labels" / p.parent.name / (p.stem + ".txt")
        gt = [[int(l.split()[0])] + list(map(float, l.split()[1:])) for l in lf.read_text().splitlines() if l.strip()]
        pr = [(int(c), list(map(float, b))) for c, b in zip(r.boxes.cls, r.boxes.xywhn)]
        for g in gt:
            if g[0] not in (2, 4):
                continue
            best = max(pr, key=lambda q: iou(g[1:], q[1]), default=None)
            pc = NAMES[best[0]] if best and iou(g[1:], best[1]) >= 0.5 else "miss"
            out[(NAMES[g[0]], pc)] += 1
            if pc != NAMES[g[0]]:
                wrong.append(f"{p.stem}: {NAMES[g[0]]}->{pc}")
    return out, wrong


if __name__ == "__main__":
    (D / "test_look.yaml").write_text(f"path: {D.as_posix()}\ntrain: images/train\nval: images/test_look\nnames: {NAMES}\n")
    nocap = sorted(p for s in ("val", "test") for p in (D / "images" / s).glob("*nocap*"))
    look = sorted((D / "images/test_look").glob("*.jpg"))
    report = {}
    for name, w in MODELS.items():
        m = YOLO(str(w)); r = {}
        t = m.val(data=str(D / "data.yaml"), split="test", batch=8, verbose=False, plots=False)
        r["test89"] = {"mAP50": round(t.box.map50, 4), "mAP50-95": round(t.box.map, 4)}
        t = m.val(data=str(D / "test_look.yaml"), split="val", batch=8, verbose=False, plots=False)
        r["test_look"] = {"mAP50": round(t.box.map50, 4), "mAP50-95": round(t.box.map, 4)}
        for key, imgs in (("look_bottles", look), ("nocap_bottles", nocap)):
            c, wrong = bottle_check(m, imgs)
            r[key] = {f"{a}->{b}": n for (a, b), n in sorted(c.items())}
            r[key + "_wrong"] = wrong
        report[name] = r
    print(json.dumps(report, ensure_ascii=False, indent=1))
    (ROOT / "runs_v2/v4_3/compare.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
