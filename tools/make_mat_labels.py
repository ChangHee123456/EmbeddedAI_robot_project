# -*- coding: utf-8 -*-
"""
매트 시험지 정답 라벨: Grounding DINO 박스(gdino/*.json) + Claude가 사진 보고 지정한 클래스
- MAP[이미지번호] = {박스번호: 클래스}  (없는 박스 = 오탐/판별 불가 조각으로 버림)
- Q1/Q2/Q3 = 사용자 확인 대기 항목 (t00 병 뚜껑, t01 병 뚜껑, t02 컵 KIA 여부). None이면 그 박스는 정답에서 뺌
- 출력: data/testset/mat/labels/NNN.txt (YOLO), 물체 없는 사진은 빈 txt
"""
import json
import os

R = "data/testset/mat"
C = {"AA": 0, "ball": 1, "bita500": 2, "cup": 3, "defective": 4, "eraser": 5, "square": 6}
A, B, V, U, D, E, S = "AA", "ball", "bita500", "cup", "defective", "eraser", "square"

Q1 = None  # t00 노랑 비타500 (라벨 멀쩡) 뚜껑: V 또는 D
Q2 = None  # t01 노랑 비타500 뚜껑: V 또는 D
Q3 = None  # t02 컵: D(KIA 찌그러진 컵) 또는 U

MAP = {
    # t00: 종이컵 / 건전지 / 노랑 비타500(Q1) / 라벨 손상병=D / 노랑 큐브 / 공(002)
    0: {0: U, 1: Q1, 2: A}, 1: {0: Q1, 1: A}, 2: {0: Q1, 1: B, 2: A}, 3: {0: U, 1: D, 2: A},
    4: {0: U, 1: D}, 5: {0: U, 1: Q1, 2: A}, 6: {0: U, 1: Q1, 2: A}, 7: {}, 8: {0: S, 1: U},
    # t01: ZERO병(뚜껑 없음)=D / 노랑 비타500(Q2) / 노랑 큐브=S / 빨강 큐브=D / 컵
    9: {0: D, 1: U, 2: S, 3: D}, 10: {0: Q2, 1: S, 2: D}, 11: {0: Q2, 1: D},
    12: {0: D, 1: U, 2: S, 3: D}, 13: {0: D, 1: U}, 14: {0: D, 1: S, 2: D, 3: U},
    15: {0: D, 1: D, 2: S}, 16: {0: D}, 17: {0: U, 1: S, 2: D},
    # t02: 지우개 / 탁구공 / 빨강 큐브=D / 컵(Q3) / 건전지
    18: {0: B, 1: Q3, 2: E, 3: D}, 19: {0: Q3, 1: B, 2: D}, 20: {0: Q3, 1: D},
    21: {0: B, 1: E}, 22: {0: E}, 23: {0: Q3, 1: B, 2: E, 3: D}, 24: {0: B, 1: E},
    25: {}, 26: {0: Q3, 1: D, 2: A},
    # t03: 흰 컵 / 탁구공 / 노랑 큐브 / 건전지 / 지우개 / 빨강 큐브=D
    27: {0: U, 1: B, 2: S, 3: A, 4: E}, 28: {0: U, 1: B, 2: E}, 29: {0: U, 1: E},
    30: {0: B, 1: S, 2: A}, 31: {0: S, 1: A}, 32: {0: U, 1: B, 2: S, 3: A, 4: E},
    33: {0: U, 1: B, 2: S}, 34: {}, 35: {0: U, 1: E, 2: A, 3: D},
    # t04: KIA 찌그러진 컵=D / 비타500(뚜껑 닫힘)=V / 지우개 / 건전지 / 찌그러진 탁구공=D / 노랑 큐브
    36: {0: D, 1: V, 2: A, 3: E}, 37: {0: D, 1: V, 2: E}, 38: {0: D, 1: E},
    39: {0: D, 1: V, 2: A}, 40: {0: A}, 41: {0: D, 1: V, 2: E, 3: A},
    42: {0: D, 1: V, 2: E}, 43: {0: V}, 44: {0: D, 1: A, 2: S},
}
W, H = 640, 480


def main():
    os.makedirs(R + "/labels", exist_ok=True)
    skipped = 0
    for i, m in MAP.items():
        n = f"{i:03d}"
        dets = json.load(open(f"{R}/gdino/{n}.json"))
        lines = []
        for j, c in m.items():
            if c is None:
                skipped += 1
                continue
            x1, y1, x2, y2 = dets[j]["box"]
            lines.append(f"{C[c]} {(x1 + x2) / 2 / W:.6f} {(y1 + y2) / 2 / H:.6f} "
                         f"{(x2 - x1) / W:.6f} {(y2 - y1) / H:.6f}")
        open(f"{R}/labels/{n}.txt", "w").write("\n".join(lines) + ("\n" if lines else ""))
    print("images", len(MAP), "boxes", sum(len(m) for m in MAP.values()) - skipped, "skipped(None)", skipped)


if __name__ == "__main__":
    main()
