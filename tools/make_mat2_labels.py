# -*- coding: utf-8 -*-
"""
매트 시험지 2차(data/testset/mat2, 11/16 밤 촬영) 정답 만들기
- 박스: Grounding DINO(gdino/*.json), 클래스: Claude가 사진 보고 지정 (사진만으로 판단 가능한 것만)
- 판단 불가(뚜껑 잘린 비타500 병, 정체를 알 수 없는 가장자리 조각, 일부만 보여 불량 여부를 모르는 공 등)는
  채점용 사본에서 회색으로 가리고 정답에서 뺌 (M = gdino 박스 번호, R = 직접 지정한 영역 [x1,y1,x2,y2])
- 목록에 없는 박스(키보드·노트북·매트 무늬 등)는 버림
- 출력: data/testset/mat2_eval/images|labels (v2_build의 시험지), data/testset/mat2/check/review_*.jpg (사용자 확인용)
"""
import json
import os

import cv2
import numpy as np

SRC, OUT = "data/testset/mat2", "data/testset/mat2_eval"
C = {"AA": 0, "ball": 1, "bita500": 2, "cup": 3, "defective": 4, "eraser": 5, "square": 6}
A, B, V, U, D, E, S = "AA", "ball", "bita500", "cup", "defective", "eraser", "square"
M = "MASK"
GRAY = (128, 128, 128)

# 이미지번호: ({박스번호: 클래스 또는 M}, [가릴 영역])
T = {
    # t10 병B(ZERO) 닫힘·병A 열림·건전지 - P0~P3은 뚜껑 잘림 -> 가림, P4(004)만 판단 가능
    0: ({0: M, 1: M, 2: A}, []), 1: ({0: M, 1: A, 2: M}, []), 2: ({0: M, 1: M}, []),
    3: ({0: M, 1: M, 2: A}, []), 4: ({0: D, 1: V, 2: A}, []),
    # t11 흰 컵·찌그러진 컵·찌그러진 공 (가장자리 찌그러진 컵 조각은 가림)
    5: ({0: U, 1: D}, [[460, 190, 640, 480]]), 6: ({0: U, 1: D, 2: M}, []), 7: ({0: U, 1: D}, []),
    8: ({0: U, 1: D}, [[455, 230, 640, 480]]), 9: ({0: U}, [[495, 380, 640, 480], [130, 440, 230, 480]]),
    # t12 찌그러진 공·노랑 큐브·지우개·탁구공
    10: ({0: D, 1: E, 2: S, 3: B}, []), 11: ({0: D, 1: E, 2: S, 3: B}, []),
    12: ({0: D, 1: E}, [[595, 150, 640, 470]]), 13: ({0: D, 1: S, 2: B, 3: E}, []),
    # t13 빨강 큐브·노랑 큐브·건전지
    14: ({0: S, 1: D, 2: A}, []), 15: ({0: S, 1: D, 2: A}, []),
    16: ({0: A, 1: D}, [[595, 150, 640, 260]]), 17: ({0: S, 1: D, 2: A}, []),
    # t14 라벨 손상 병(손상 보임)·흰 컵·지우개
    18: ({0: U, 1: D, 2: E}, []), 19: ({0: U, 1: D, 2: E}, []), 20: ({0: U, 1: D}, []),
    21: ({0: U, 1: D, 2: E}, []),
    # t15 병B 닫힘(뚜껑 보임)·찌그러진 공·노랑 큐브·건전지
    22: ({0: V, 1: D, 2: S, 3: A}, []), 23: ({0: D, 1: M, 2: A, 3: S}, []),
    24: ({0: V, 1: D}, [[595, 340, 640, 460]]), 25: ({0: V, 1: D, 2: S, 3: A}, []),
    # t16 병A 열림(뚜껑 부분 잘림 -> 가림)·흰 컵·지우개
    26: ({0: U, 1: M, 2: E}, []), 27: ({0: U, 1: M, 2: E}, []), 28: ({0: M, 1: E, 2: M}, []),
    29: ({0: U, 1: M, 2: E}, []),
    # t17 찌그러진 KIA 컵·빨강 큐브·탁구공
    30: ({0: D, 1: D, 2: B}, []), 31: ({0: D, 1: B, 2: D}, []), 32: ({0: D, 1: D}, []),
    33: ({0: D, 1: D, 2: B}, []),
    # t18 병A 닫힘(뚜껑 잘림 -> 가림)·라벨 손상 병·노랑 큐브
    34: ({0: M, 1: D, 2: S}, []), 35: ({0: D, 1: S, 2: M}, []),
    36: ({0: M, 1: S}, [[595, 0, 640, 240]]), 37: ({0: M, 1: D, 2: S}, []),
    # t19 빨강 큐브·탁구공·지우개·건전지 (040 가장자리 공은 반만 보여 불량 여부 판단 불가 -> 가림)
    38: ({0: B, 1: A, 2: D, 3: E}, []), 39: ({0: B, 1: A, 2: E, 3: D}, []),
    40: ({0: M, 1: D, 2: E}, [[595, 260, 640, 360]]), 41: ({0: B, 1: A, 2: D, 3: E}, []),
    # t20 빈 매트
    42: ({}, []), 43: ({}, []), 44: ({}, []), 45: ({}, []),
}
W, H = 640, 480
COL = {A: (0, 200, 255), B: (255, 255, 255), V: (0, 140, 255), U: (255, 200, 0), D: (0, 0, 255), E: (255, 0, 0), S: (0, 255, 255)}


def main():
    for d in ("images", "labels"):
        os.makedirs(os.path.join(OUT, d), exist_ok=True)
    os.makedirs(SRC + "/check", exist_ok=True)
    tiles, nbox, nmask = [], 0, 0
    for i, (m, rects) in T.items():
        n = "%03d" % i
        img = cv2.imread("%s/images/%s.jpg" % (SRC, n))
        dets = json.load(open("%s/gdino/%s.json" % (SRC, n)))
        masks = [dets[j]["box"] for j, c in m.items() if c == M] + rects
        for x1, y1, x2, y2 in masks:
            cv2.rectangle(img, (int(x1), int(y1)), (int(x2), int(y2)), GRAY, -1)
        nmask += len(masks)
        cv2.imwrite("%s/images/%s.jpg" % (OUT, n), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
        lines, prev = [], img.copy()
        for j, c in m.items():
            if c == M:
                continue
            x1, y1, x2, y2 = dets[j]["box"]
            lines.append("%d %.6f %.6f %.6f %.6f" % (C[c], (x1 + x2) / 2 / W, (y1 + y2) / 2 / H, (x2 - x1) / W, (y2 - y1) / H))
            cv2.rectangle(prev, (int(x1), int(y1)), (int(x2), int(y2)), COL[c], 3)
            cv2.putText(prev, c, (int(x1) + 4, int(y1) + 30), 0, 1.0, (0, 0, 0), 5)
            cv2.putText(prev, c, (int(x1) + 4, int(y1) + 30), 0, 1.0, COL[c], 2)
        nbox += len(lines)
        open("%s/labels/%s.txt" % (OUT, n), "w").write("\n".join(lines) + ("\n" if lines else ""))
        cv2.putText(prev, n, (5, 470), 0, 1.1, (0, 0, 255), 3)
        tiles.append(cv2.resize(prev, (480, 360)))
    for k in range(0, len(tiles), 12):
        g = tiles[k:k + 12]
        while len(g) % 3:
            g.append(np.zeros_like(g[0]))
        cv2.imwrite("%s/check/review_%d.jpg" % (SRC, k // 12 + 1),
                    np.vstack([np.hstack(g[r:r + 3]) for r in range(0, len(g), 3)]), [cv2.IMWRITE_JPEG_QUALITY, 80])
    print("images", len(T), "boxes", nbox, "masked regions", nmask)


if __name__ == "__main__":
    main()
