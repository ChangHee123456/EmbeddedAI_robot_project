# -*- coding: utf-8 -*-
"""우리 팀 도메인 어휘 · 클래스 · 구역 매핑 사전 (Single Source of Truth).

YOLO 검출기의 영문 클래스 코드 <-> 한국어 이름/별칭(음성 발음 포함) <-> 상위 분류 <-> 놓는 구역을
이 파일 한 곳에서 직접 정의하고 관리한다. (Python 3.6 ~ 3.15 호환)
팀에서 새로운 표현이나 분류 규칙을 추가할 때 이 파일만 수정하면 된다.
"""

# 1. YOLO 7종 클래스 <-> 한국어 대표명, 동의어/음성인식(STT) 별칭, 상위 분류 매핑
OBJECT_MAP = {
    "AA": {
        "ko": "건전지",
        "aliases": ["건전지", "AA건전지", "AA 건전지", "에이에이 건전지", "배터리", "전지"],
        "group": "부품",
    },
    "ball": {
        "ko": "탁구공",
        "aliases": ["공", "탁구공", "핑퐁볼", "주황색 공", "주황 공", "둥근 공", "볼"],
        "group": "부품",
    },
    "bita500": {
        "ko": "비타500",
        "aliases": ["비타500", "비타 500", "비타오백", "비타 오백", "병", "갈색 병", "유리병", "음료수병"],
        "group": "완제품",
    },
    "cup": {
        "ko": "종이컵",
        "aliases": ["컵", "종이컵", "미니종이컵", "미니 종이컵", "하얀 컵", "흰 컵"],
        "group": "포장재",
    },
    "eraser": {
        "ko": "지우개",
        "aliases": ["지우개", "파란 지우개", "파란색 지우개"],
        "group": "부품",
    },
    "square": {
        "ko": "원목 큐브",
        "aliases": ["큐브", "원목 큐브", "나무 큐브", "나무 블록", "사각 물체", "사각 블록", "네모 블록", "노란 큐브", "블록"],
        "group": "부품",
    },
    "defective": {
        "ko": "불량품",
        "aliases": ["불량품", "결함품", "불량", "불량 물체", "찌그러진 물체", "파손품"],
        "group": "불량품",
    },
}

# 2. 상위 묶음 분류 규칙 (12주차 분류 규칙 호환: "완제품은 오른쪽, 부품은 왼쪽" 같은 명령 처리용)
GROUP_MAP = {
    "완제품": ["bita500"],
    "포장재": ["cup"],
    "완제품·포장재": ["bita500", "cup"],
    "부품": ["AA", "ball", "eraser", "square"],
    "정상품": ["AA", "ball", "bita500", "cup", "eraser", "square"],
    "불량품": ["defective"],
}

# 3. 내려놓는 구역(box) 코드 <-> 한국어 표현 매핑
BOX_MAP = {
    "left": {
        "ko": "왼쪽",
        "aliases": ["왼쪽", "좌측", "왼편", "왼쪽 박스", "좌측 박스", "왼쪽 구역"],
    },
    "center": {
        "ko": "가운데",
        "aliases": ["가운데", "중앙", "센터", "중간", "가운데 박스", "중앙 박스", "가운데 구역"],
    },
    "right": {
        "ko": "오른쪽",
        "aliases": ["오른쪽", "우측", "오른편", "오른쪽 박스", "우측 박스", "오른쪽 구역"],
    },
}

LABEL_KO = {cls_name: info["ko"] for cls_name, info in OBJECT_MAP.items()}


def format_vocab_for_prompt():
    """system_prompt 뒤에 자동으로 덧붙일 표준 어휘 사전 텍스트를 생성한다."""
    lines = ["[팀 지정 표준 어휘 매핑 사전 (domain_config.py)]", "1) 물체 클래스 매핑:"]
    for cls_name, info in OBJECT_MAP.items():
        aliases = ", ".join(info["aliases"])
        lines.append('  - "%s" (%s, 분류=%s): %s' % (cls_name, info["ko"], info["group"], aliases))

    lines.append("2) 묶음(카테고리) 표현 매핑:")
    for grp, members in GROUP_MAP.items():
        lines.append("  - %s = %s" % (grp, ", ".join(members)))

    lines.append("3) 목표 구역(box) 매핑:")
    for box_key, info in BOX_MAP.items():
        lines.append('  - "%s" (%s): %s' % (box_key, info["ko"], ", ".join(info["aliases"])))
    return "\n".join(lines)
