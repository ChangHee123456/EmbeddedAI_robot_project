# -*- coding: utf-8 -*-
"""2차 학습 공통: 클래스 순서(1차와 동일), 촬영 코드 -> 클래스 변환"""
NAMES = ["AA", "ball", "bita500", "cup", "defective", "eraser", "square"]  # 1차 모델·Jetson 스크립트와 같은 순서

# 촬영 코드(jetson/collect.py OBJECTS) -> (7클래스, 11클래스 세부 이름(configs/classes11.yaml), GDINO 프롬프트)
CODES = {
    "battery":         ("AA",        "battery_aa",            "battery."),
    "pingpong":        ("ball",      "pingpong_ball",         "ping pong ball."),
    "vita_a":          ("bita500",   "vita500",               "bottle."),
    "vita_b":          ("bita500",   "vita500",               "bottle."),
    "cup":             ("cup",       "paper_cup",             "paper cup."),
    "eraser_sleeve":   ("eraser",    "eraser",                "eraser."),
    "eraser_bare":     ("eraser",    "eraser",                "eraser."),
    "cube_yellow":     ("square",    "wood_cube",             "cube."),
    "vita_a_nocap":    ("defective", "vita500_nocap",         "bottle."),
    "vita_b_nocap":    ("defective", "vita500_nocap",         "bottle."),
    "vita_label":      ("defective", "vita500_label_damaged", "bottle."),
    "pingpong_dented": ("defective", "pingpong_dented",       "ball."),
    "cube_red":        ("defective", "cube_stained",          "cube."),   # 얼룩 큐브 대용 (사용자 결정 11/16)
    "cup_crushed":     ("defective", "cup_crushed",           "paper cup."),
}


def cls7(code):
    return NAMES.index(CODES[code][0])
