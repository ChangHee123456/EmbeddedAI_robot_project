# -*- coding: utf-8 -*-
"""2026 YU VLA 경진대회 공식 낱말 풀 · 클래스 · 박스 매핑 사전 (Single Source of Truth).

경진대회 안내(8p) 공개 낱말 표에 맞춰 YOLO 7종 클래스와 공식 별칭,
좌/우 2개 분류 박스 표현을 한 파일에서 관리한다. (Python 3.6 ~ 3.15 호환)
"""

# 1. YOLO 7종 클래스 <-> 경진대회 공식 낱말 풀 별칭 매핑
OBJECT_MAP = {
    "AA": {
        "ko": "건전지",
        "aliases": ["건전지", "배터리", "AA 건전지", "AA건전지"],
        "group": "정상품",
    },
    "square": {
        "ko": "원목 큐브",
        "aliases": ["원목 큐브", "큐브", "나무 블록"],
        "group": "정상품",
    },
    "eraser": {
        "ko": "지우개",
        "aliases": ["지우개"],
        "group": "정상품",
    },
    "bita500": {
        "ko": "비타500",
        "aliases": ["비타500", "비타 500", "비타민 음료", "병"],
        "group": "정상품",
    },
    "ball": {
        "ko": "탁구공",
        "aliases": ["탁구공", "공"],
        "group": "정상품",
    },
    "cup": {
        "ko": "종이컵",
        "aliases": ["종이컵", "컵"],
        "group": "정상품",
    },
    "defective": {
        "ko": "불량품",
        "aliases": [
            "불량품", "결함 있는 것", "얼룩묻는큐브"
            "뚜껑 없는 병", "뚜껑없는병", "찌그러진공",
            "찌그러진 공", "얼룩 묻은 큐브","결함있는것"
        ],
        "group": "불량품",
    },
}

# 2. 상태/묶음 분류 규칙
GROUP_MAP = {
    "정상품": ["AA", "ball", "bita500", "cup", "eraser", "square"],
    "정상": ["AA", "ball", "bita500", "cup", "eraser", "square"],
    "불량품": ["defective"],
    "불량": ["defective"],
    "결함": ["defective"],
    "결함 있는 것": ["defective"],
}

# 3. 분류 박스 2개 (경진대회 규정: 좌·우 2개만 사용, 로봇 뒤에서 볼 때 기준)
BOX_MAP = {
    "left": {
        "ko": "왼쪽",
        "aliases": ["왼쪽", "좌측", "왼쪽 박스", "좌측 박스", "왼쪽 상자", "좌측 상자"],
    },
    "right": {
        "ko": "오른쪽",
        "aliases": ["오른쪽", "우측", "오른쪽 박스", "우측 박스", "오른쪽 상자", "우측 상자"],
    },
}

LABEL_KO = {cls_name: info["ko"] for cls_name, info in OBJECT_MAP.items()}

# 4. 경진대회 규칙: 불량품은 불량 비타500(뚜껑·라벨) / 찌그러진 종이컵 / 찌그러진 탁구공 / 빨간 큐브(YOLO 'defective') 4가지뿐.
#    아래 클래스로 검출된 물체는 정상품만 있으므로 사진 검사(VLM) 없이 바로 정상품으로 본다 (12/5, 지우개를 불량으로 오판한 사례).
#    빨간 큐브는 YOLO 가 'defective' 로 잡으므로 'square'(원목 큐브)는 정상품.
NORMAL_ONLY_CLS = ("AA", "eraser", "square")


def format_vocab_for_prompt():
    """system_prompt 뒤에 자동으로 덧붙일 경진대회 공식 어휘 사전 텍스트를 생성한다."""
    lines = ["[경진대회 공식 어휘 매핑 사전 (domain_config.py)]", "1) 물체 클래스 및 공식 별칭:"]
    for cls_name, info in OBJECT_MAP.items():
        aliases = ", ".join(info["aliases"])
        lines.append('  - "%s" (%s, 기본상태=%s): %s' % (cls_name, info["ko"], info["group"], aliases))

    lines.append("2) 상태 표현 매핑:")
    for grp, members in GROUP_MAP.items():
        lines.append("  - %s = %s" % (grp, ", ".join(members)))

    lines.append("3) 분류 박스(box) 매핑 (좌·우 2개만 존재):")
    for box_key, info in BOX_MAP.items():
        lines.append('  - "%s" (%s): %s' % (box_key, info["ko"], ", ".join(info["aliases"])))
    return "\n".join(lines)
