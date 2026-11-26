# -*- coding: utf-8 -*-
"""캘리브레이션 시트 v2 (마커 6개, 모서리 좌표 포함) PDF + layout.json 생성 (PC 전용).

관측 자세 [86,126,0,1,90] 의 화면에 6개가 모두 들어오도록 배치 (calib/H.npy 로 검사, 흰 여백 6 mm 포함 최소 30 px 여유). 좌우 대칭.
놓는 법: 로봇 쪽 종이 끝 = 베이스 회전축에서 정면 110 mm, 인쇄된 가운데선 = 베이스 중심.

    python make_calib_sheet.py          -> calib_sheet_v2.pdf, calib_sheet_v2.png, layout.json
"""
import json
import os

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE_W, PAGE_H = 297.0, 210.0       # A4 가로 (mm)
EDGE_X = 110.0                      # 로봇 쪽 종이 끝의 베이스 x (mm)
MARK = 30.0                         # 검은 부분 한 변 (mm)
DICT = cv2.aruco.DICT_4X4_50
MARKERS = {4: (295, 40), 5: (295, -40), 6: (250, 40), 7: (250, -40), 8: (205, 40), 9: (205, -40)}
CHECKS = {"C1": (185, 0), "C2": (228, 0), "C3": (272, 0)}
plt.rcParams["font.family"] = ["Malgun Gothic", "DejaVu Sans"]


def to_page(x, y):
    """베이스 (x 정면, y 왼쪽) -> 종이 (u 오른쪽, v 위쪽) mm. 종이 아래 변이 로봇 쪽."""
    return PAGE_W / 2.0 - y, x - EDGE_X


def corners(x, y):
    """ArUco 모서리 순서 (마커 그림 기준 왼쪽위, 오른쪽위, 오른쪽아래, 왼쪽아래).
    마커 위쪽이 로봇에서 먼 쪽(+x), 그림 왼쪽이 로봇 왼쪽(+y)."""
    h = MARK / 2.0
    return [[x + h, y + h], [x + h, y - h], [x - h, y - h], [x - h, y + h]]


def main():
    d = cv2.aruco.getPredefinedDictionary(DICT)
    fig = plt.figure(figsize=(PAGE_W / 25.4, PAGE_H / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, PAGE_W)
    ax.set_ylim(0, PAGE_H)
    ax.axis("off")

    # 가운데선 (y=0): 베이스 중심에 맞춘다
    cu, _ = to_page(0, 0)
    ax.plot([cu, cu], [0, PAGE_H], color="0.6", lw=0.4, ls=(0, (4, 3)))
    ax.text(cu + 1.5, 3, "가운데선 y=0 (베이스 중심)", fontsize=6, color="0.4")

    for mid, (x, y) in MARKERS.items():
        bits = cv2.aruco.generateImageMarker(d, mid, 6)          # 6x6 칸 (테두리 포함), 1칸=1px
        u, v = to_page(x, y)
        cell = MARK / 6.0
        x0, y0 = u - MARK / 2.0, v + MARK / 2.0                   # 왼쪽 위
        ax.add_patch(Rectangle((x0, y0 - MARK), MARK, MARK, color="black", lw=0))
        for r in range(6):
            for c in range(6):
                if bits[r, c] > 127:
                    ax.add_patch(Rectangle((x0 + c * cell, y0 - (r + 1) * cell), cell, cell, color="white", lw=0))
        # 좌표 글씨는 마커 바깥 옆에 (마커 사이 흰 여백을 비워 둔다)
        side = -1 if y > 0 else 1
        ax.text(u + side * (MARK / 2.0 + 8), v, "ID%d\n(%d, %+d)" % (mid, x, y),
                ha="right" if side < 0 else "left", va="center", fontsize=7)

    for name, (x, y) in CHECKS.items():
        u, v = to_page(x, y)
        ax.plot([u - 4, u + 4], [v, v], color="black", lw=0.5)
        ax.plot([u, u], [v - 4, v + 4], color="black", lw=0.5)
        ax.text(u + 2, v + 1.5, "%s (%d, %+d)" % (name, x, y), fontsize=5.5)

    # 인쇄 크기 확인 눈금 (가로, 세로 각 100 mm)
    for (a, b), (c, e), lab, rot in (((20, 120), (14, 14), "가로 100 mm", 0), ((14, 14), (40, 140), "세로 100 mm", 90)):
        ax.plot([a, b], [c, e], color="black", lw=0.6)
        for t in range(11):
            p = t / 10.0
            uu, vv = a + (b - a) * p, c + (e - c) * p
            if rot == 0:
                ax.plot([uu, uu], [vv - 1.5, vv + 1.5], color="black", lw=0.5)
            else:
                ax.plot([uu - 1.5, uu + 1.5], [vv, vv], color="black", lw=0.5)
    ax.text(70, 17, "가로 100 mm 확인", ha="center", fontsize=6)
    ax.text(17, 90, "세로 100 mm 확인", va="center", rotation=90, fontsize=6)

    ax.text(PAGE_W - 6, 30, "DOFBOT 캘리브레이션 시트 v2 · A4 가로 · 실제 크기(100%) 인쇄",
            ha="right", fontsize=7.5, weight="bold")
    ax.text(PAGE_W - 6, 24, "DICT_4X4_50 · ID 4~9 · 검은 부분 30 mm · 좌표 = 베이스 기준 마커 중심 (x 정면, y 왼쪽)",
            ha="right", fontsize=6)
    ax.text(PAGE_W - 6, 19, "관측 자세 [86,126,0,1] 기준 배치 · layout.json 과 함께 사용 · 종이를 평평하게",
            ha="right", fontsize=6)
    ax.text(PAGE_W / 2.0, 8, "▼ 로봇 쪽: 이 변 = 베이스 회전축에서 정면 110 mm, 가운데선 = 베이스 중심 ▼",
            ha="center", fontsize=8, color="#c0392b", weight="bold")

    pdf = os.path.join(HERE, "calib_sheet_v2.pdf")
    fig.savefig(pdf)
    fig.savefig(os.path.join(HERE, "calib_sheet_v2.png"), dpi=254)    # 검사용 (10 px/mm)
    plt.close(fig)

    layout = dict(
        version=2, dictionary="DICT_4X4_50", marker_mm=MARK, paper="A4 landscape",
        robot_edge_x_mm=EDGE_X, center_line_y_mm=0.0, look_pose_designed_for=[86, 126, 0, 1, 90],
        corner_order="aruco: top-left, top-right, bottom-right, bottom-left (marker top = far side +x)",
        markers={str(k): dict(center=list(v), corners=corners(*v)) for k, v in MARKERS.items()},
        checks={k: list(v) for k, v in CHECKS.items()},
    )
    with open(os.path.join(HERE, "layout.json"), "w", encoding="utf-8") as f:
        json.dump(layout, f, indent=1, ensure_ascii=False)
    print("저장:", pdf)


if __name__ == "__main__":
    main()
