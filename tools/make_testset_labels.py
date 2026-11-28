# -*- coding: utf-8 -*-
"""
시험지 정답 라벨 생성: Grounding DINO 박스(gdino/*.json) + Claude가 사진 보고 지정한 클래스
- MAP[이미지] = {박스번호: 클래스}  (목록에 없는 박스는 오탐으로 버림)
- EXTRA = 1차 탐지에서 놓친 물체를 낮은 임계값 재탐지(low/*.json)로 찾은 박스 [x1,y1,x2,y2]
- 출력: testset/white/labels/*.txt (YOLO), 빈 배경은 빈 txt, eval 목록 eval_all.txt
"""
import json, os
R = "data/testset/white"
C = {"AA": 0, "ball": 1, "bita500": 2, "cup": 3, "defective": 4, "eraser": 5, "square": 6}
A, B, V, U, D, E, S = "AA", "ball", "bita500", "cup", "defective", "eraser", "square"
MAP = {
 26: {0: U, 1: E, 2: S, 3: A}, 27: {0: U, 1: S, 2: E, 3: A}, 28: {0: U, 1: E, 2: A, 3: S},
 29: {0: U, 1: E, 2: S, 3: A}, 30: {0: U, 1: S},
 31: {0: D, 1: V, 2: S, 3: B}, 32: {0: D, 1: V, 2: S, 3: B}, 33: {0: D, 1: V, 2: S, 3: B},
 34: {0: D, 1: V, 2: S, 3: B}, 35: {0: D, 1: V, 2: B},
 36: {0: U, 1: D, 2: D, 3: E}, 37: {0: D, 1: D, 2: E}, 38: {0: U, 1: D, 2: E, 3: D},
 39: {0: U, 1: D, 2: E, 3: D}, 40: {0: U, 1: D},
 46: {0: B, 1: V, 2: S, 3: A}, 47: {0: S, 1: B, 2: A}, 48: {0: V, 1: A, 2: B},
 49: {0: V, 1: B, 2: S, 3: A}, 50: {0: V, 1: B},
 51: {0: D, 1: A, 2: U, 3: D}, 52: {0: D, 1: A, 2: U}, 53: {0: D, 1: A, 2: U, 3: D},
 54: {0: U, 1: A, 2: D}, 55: {0: U, 1: A, 2: D},
 56: {0: V, 1: B, 2: E, 3: S}, 57: {0: B, 1: E, 2: S}, 58: {0: V, 1: B, 2: E, 3: S},
 59: {0: V, 1: B, 2: E, 3: S}, 60: {0: V, 1: S, 2: B},
 66: {0: E}, 67: {0: U, 1: E}, 68: {0: U, 1: E}, 69: {0: D, 1: E}, 70: {0: D},
 71: {0: E}, 72: {}, 74: {0: E, 1: A, 2: D},
}
EXTRA = {
 48: [(S, [556.9, 341.1, 638.5, 478.5])],
 54: [(D, [106.6, 205.6, 412.6, 478.1])],
 55: [(D, [129.1, 366.1, 385.0, 478.6])],
 66: [(D, [1.8, 376.2, 411.8, 478.2])],
 67: [(D, [2.3, 401.1, 240.0, 478.5])],
 71: [(D, [1.8, 413.8, 407.6, 478.5])],
}
BG = list(range(6, 11)) + list(range(21, 26)) + list(range(75, 84))
W, H = 640, 480
os.makedirs(R + "/labels", exist_ok=True)
names = []
def yolo(c, b):
    x1, y1, x2, y2 = [max(0, v) for v in b]; x2, y2 = min(W, x2), min(H, y2)
    return "%d %.6f %.6f %.6f %.6f" % (C[c], (x1 + x2) / 2 / W, (y1 + y2) / 2 / H, (x2 - x1) / W, (y2 - y1) / H)
for i, m in MAP.items():
    dets = json.load(open("%s/gdino/%03d.json" % (R, i)))
    rows = [yolo(c, dets[k]["box"]) for k, c in m.items()] + [yolo(c, b) for c, b in EXTRA.get(i, [])]
    open("%s/labels/%03d.txt" % (R, i), "w").write("\n".join(rows) + ("\n" if rows else ""))
    names.append(i)
for i in BG:
    open("%s/labels/%03d.txt" % (R, i), "w").write(""); names.append(i)
open(R + "/eval_all.txt", "w").write("\n".join("./images/%03d.jpg" % i for i in sorted(names)) + "\n")
open(R + "/data.yaml", "w").write("path: .\ntrain: eval_all.txt\nval: eval_all.txt\nnames: [AA, ball, bita500, cup, defective, eraser, square]\n")
print(len(names), "images;", sum(len(m) for m in MAP.values()) + sum(len(v) for v in EXTRA.values()), "boxes")
