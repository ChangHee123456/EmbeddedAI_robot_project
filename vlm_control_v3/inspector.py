#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""L5 시각 검사원 모듈 (inspector.py) - 물체 확대(Crop) 기반 세부 불량 판정 및 파지 확인.

13주차 강의안 48페이지 '판정 정확도를 올리는 5가지 요령'을 그대로 구현:
  1. 잘라서 크게 보낸다: 전체 640x480 영상 대신 물체 bbox 확대 사진(crop_b64) 사용
  2. 정상품 사진을 함께: ref_normal/{cls}.jpg 에 기준 사진이 있으면 자동으로 나란히 첨부해 비교
  3. 이유를 먼저 쓰게 한다: 뚜껑 유무 -> 라벨 부착/훼손 -> 외형 찌그러짐 -> 표면 오염 순으로 reason 먼저 기술 후 결론
  4. 불량 종류는 enum으로 고정: none, no_cap, no_label, label_damage, dent, stain
  5. 단독 채점 지원: `python inspector.py crop.jpg --name bita500` 으로 개별 사진 시험 가능
"""
import argparse
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from domain_config import LABEL_KO
from gemini_client import ask_vlm

REF_DIR = os.path.join(HERE, "ref_normal")

DEFECT_ENUM = ("none", "no_cap", "no_label", "label_damage", "dent", "stain")
DEFECT_KO = {
    "none": "정상",
    "no_cap": "뚜껑 없음",
    "no_label": "라벨 없음",
    "label_damage": "라벨 손상",
    "dent": "찌그러짐",
    "stain": "오염/얼룩",
}
REAL_CLS_ENUM = ("AA", "ball", "bita500", "cup", "eraser", "square")

INSPECT_KEYWORDS = (
    "뚜껑", "캡", "마개",
    "라벨", "상표", "비닐", "껍질", "스티커",
    "찌그러", "구겨", "눌린", "깨진", "파손",
    "얼룩", "오염", "더러", "이물질",
    "손상", "훼손", "찢어", "벗겨",
    "불량", "결함", "정상", "멀쩡", "완전한",
    "없는", "있는", "붙은", "안 붙은", "열린", "닫힌",
    "검사",
)

SINGLE_DEFECT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "reason": {"type": "STRING", "description": "뚜껑, 라벨, 형상, 표면을 차례로 관찰한 근거"},
        "real_cls": {"type": "STRING", "enum": list(REAL_CLS_ENUM)},
        "has_cap": {"type": "BOOLEAN"},
        "has_label": {"type": "BOOLEAN"},
        "defect": {"type": "BOOLEAN"},
        "defect_kinds": {
            "type": "ARRAY",
            "items": {"type": "STRING", "enum": list(DEFECT_ENUM)},
        },
    },
    "required": ["reason", "real_cls", "has_cap", "has_label", "defect", "defect_kinds"],
}

BATCH_DEFECT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "object_id": {"type": "INTEGER"},
                    "reason": {"type": "STRING"},
                    "real_cls": {"type": "STRING", "enum": list(REAL_CLS_ENUM)},
                    "has_cap": {"type": "BOOLEAN"},
                    "has_label": {"type": "BOOLEAN"},
                    "defect": {"type": "BOOLEAN"},
                    "defect_kinds": {
                        "type": "ARRAY",
                        "items": {"type": "STRING", "enum": list(DEFECT_ENUM)},
                    },
                },
                "required": ["object_id", "reason", "real_cls", "has_cap", "has_label", "defect", "defect_kinds"],
            },
        }
    },
    "required": ["items"],
}

GRASP_CHECK_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "reason": {"type": "STRING"},
        "holding": {"type": "BOOLEAN"},
    },
    "required": ["reason", "holding"],
}

INSPECT_SYSTEM_PROMPT = """너는 DOFBOT 로봇 셀의 품질 외관 검사원(Visual Inspector)이다.
물체별로 잘라낸 확대 사진(Crop)을 보고 원래 물체 종류(real_cls)와 세부 불량 상태를 정확히 판정한다.

[물체별 정상 기준]
- "bita500" (비타500 병): 갈색 병. 정상품은 (1) 병 입구 맨 위에 주황/노란 뚜껑(캡)이 닫혀 있고, (2) 몸통 가운데에 주황/노란 비타500 상표 라벨이 감겨 있다.
  * 병 입구가 뚫려 있거나 뚜껑이 안 보이면 -> has_cap=false, defect=true, defect_kinds에 "no_cap" 포함
  * 몸통에 주황/노란 라벨이 아예 벗겨져 맨 갈색 유리병만 보이면 -> has_label=false, defect=true, defect_kinds에 "no_label" 포함
  * 라벨은 붙어 있으나 크게 찢어지거나 일부 벗겨져 훼손되었으면 -> has_label=true, defect=true, defect_kinds에 "label_damage" 포함
  * 뚜껑도 없고 라벨도 없으면 -> defect_kinds에 ["no_cap", "no_label"] 둘 다 포함!
- "cup" (종이컵): 하얀 종이컵. 입구나 몸통이 찌그러졌으면 "dent", 얼룩이 있으면 "stain" (뚜껑/라벨은 원래 없는 물체이므로 정상일 때도 불량으로 치지 않음).
- "ball" (탁구공): 흰색 둥근 공. 표면의 작은 브랜드 로고/글씨나 둥근 곡면 그림자는 정상이며, 눈에 띄게 크게 움푹 눌려 찌그러졌을 때만 "dent", 심한 검은 얼룩이 있을 때만 "stain".
- "square" (원목 큐브 / 노란 큐브): 정상품은 노란색(또는 연한 원목색) 블록이며, 표면에 과일·그림·글자 등 원래 인쇄된 무늬가 있는 것이 정상이다. 노란색이나 원래 그려진 그림은 절대 오염/착색이 아니므로 정상품(defect=false)으로 판정한다.
  * 큐브가 빨간색(붉은색)이면 불량품 -> real_cls="square", defect=true, defect_kinds에 "stain" 포함
  * 모서리가 심하게 깨지거나 찌그러졌으면 -> "dent" 포함
- "AA" (건전지), "eraser" (파란 지우개): 이 두 품목은 불량품이 존재하지 않으므로 항상 정상품(defect=false, defect_kinds=["none"])으로 판정한다.

[판정 규칙]
1. 반드시 reason 필드에 (뚜껑 유무 -> 라벨 유무/상태 -> 외형 찌그러짐 -> 표면 상태) 순서로 눈으로 확인한 사실을 먼저 적고 결론을 내린다.
2. YOLO가 "defective"로 분류했더라도 원래 어떤 물체(bita500, cup, ball, square 4종 중 하나)인지 real_cls에 정확히 적는다. (AA, eraser에는 불량품이 없다.)
3. 정상품이면 defect=false, defect_kinds=["none"] 으로 적는다.
"""


def needs_visual_inspection(command, objects):
    """명령에 외관/불량 조건이 있거나 defective 물체의 세부 구분이 필요한지 판단한다."""
    cmd = (command or "").strip()
    for kw in INSPECT_KEYWORDS:
        if kw in cmd:
            return True
    has_def = any(o.get("cls") == "defective" for o in objects)
    if has_def:
        for name_kw in ("비타", "병", "컵", "종이컵", "공", "탁구공", "건전지", "배터리", "지우개", "큐브", "블록"):
            if name_kw in cmd:
                return True
    return False


def save_reference_crop(cls_name, crop_b64):
    """정상품 확대 사진(base64)을 ref_normal/{cls_name}.jpg 기준 사진으로 저장한다."""
    if not crop_b64:
        raise ValueError("저장할 물체 확대 이미지(crop_b64)가 없습니다.")
    if not os.path.isdir(REF_DIR):
        os.makedirs(REF_DIR)
    out_path = os.path.join(REF_DIR, "%s.jpg" % cls_name)
    with open(out_path, "wb") as f:
        f.write(base64.b64decode(crop_b64))
    return out_path


def _load_reference_parts():
    """ref_normal/ 폴더에 저장된 정상 기준 사진들이 있으면 VLM 입력 파트로 불러온다."""
    parts = []
    if not os.path.isdir(REF_DIR):
        return parts
    for cls_name in REAL_CLS_ENUM:
        p = os.path.join(REF_DIR, "%s.jpg" % cls_name)
        if os.path.isfile(p):
            try:
                with open(p, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
                parts.append({
                    "type": "text",
                    "text": "[정상 기준 사진 - %s(%s) 정상품 예시]:" % (cls_name, LABEL_KO.get(cls_name, cls_name)),
                })
                parts.append({"type": "image_b64", "data": b64})
            except Exception:
                pass
    return parts


def _format_condition_ko(defect, kinds):
    if not defect or not kinds or kinds == ["none"]:
        return "정상품"
    names = [DEFECT_KO.get(k, k) for k in kinds if k != "none"]
    return "불량(%s)" % (", ".join(names) if names else "기타")


def inspect_scene_objects(objects, provider=None, model=None):
    """장면 내 물체들의 확대 사진(crop_b64)을 한 번에 검사해 각 물체 dict에 세부 상태 정보를 채운다."""
    # YOLO가 정상으로 검출한 비-병 클래스(AA, eraser, ball, square, cup)는
    # VLM이 로고/그림자/노란색을 불량으로 오판하지 않도록 그대로 정상품으로 확정하고,
    # defective(세부 형상·불량 판별)와 bita500(뚜껑·라벨 재확인)만 VLM 확대 검사를 수행한다.
    yolo_trust_normal = ("AA", "eraser", "ball", "square", "cup")
    targets = []
    for o in objects:
        if o.get("cls") in yolo_trust_normal:
            o["real_cls"] = o["cls"]
            o["label_ko"] = LABEL_KO.get(o["cls"], o.get("label_ko", o["cls"]))
            o["defect"] = False
            o["defect_kinds"] = ["none"]
            o["condition_ko"] = "정상품"
            o["inspect_reason"] = "YOLO 정상 클래스(%s) 판정 유지" % o["cls"]
            o["inspected"] = True
        elif o.get("crop_b64"):
            targets.append(o)
    if not targets:
        return objects, None

    extra_parts = _load_reference_parts()
    for o in targets:
        extra_parts.append({
            "type": "text",
            "text": "[판정 대상 object_id=%d | YOLO 1차 검출=%s]:" % (o["id"], o["cls"]),
        })
        extra_parts.append({"type": "image_b64", "data": o["crop_b64"]})

    user_q = (
        "위 %d개 판정 대상 물체(object_id 순서대로)의 확대 사진을 각각 면밀히 관찰하여 "
        "원래 물체 종류(real_cls), 뚜껑 유무(has_cap), 라벨 유무(has_label), 불량 여부(defect), "
        "세부 불량 종류(defect_kinds)를 JSON으로 판정하라." % len(targets)
    )
    raw_text, meta = ask_vlm(
        user_text=user_q,
        system_prompt=INSPECT_SYSTEM_PROMPT,
        schema=BATCH_DEFECT_SCHEMA,
        provider=provider,
        model=model,
        temperature=0.0,
        extra_parts=extra_parts,
    )
    parsed = json.loads(raw_text)
    by_id = {o["id"]: o for o in objects}
    for res in parsed.get("items") or []:
        oid = res.get("object_id")
        if oid not in by_id:
            continue
        o = by_id[oid]
        kinds = [k for k in (res.get("defect_kinds") or []) if k in DEFECT_ENUM]
        defect = bool(res.get("defect"))
        if not defect:
            kinds = ["none"]
        elif not kinds or kinds == ["none"]:
            kinds = ["dent"]
        real_cls = res.get("real_cls")
        if real_cls in REAL_CLS_ENUM:
            o["real_cls"] = real_cls
            o["label_ko"] = LABEL_KO.get(real_cls, o.get("label_ko", real_cls))
        # AA 건전지·지우개는 불량품이 존재하지 않으므로 항상 정상품으로 고정
        if real_cls in ("AA", "eraser"):
            defect = False
            kinds = ["none"]
        # YOLO가 이미 defective로 검출한 물체는 VLM이 각도 때문에 정상으로 뒤집지 않도록 불량 유지
        elif o.get("cls") == "defective" and not defect:
            defect = True
            if real_cls == "square":
                default_kind = "stain"
            elif real_cls == "bita500":
                default_kind = "label_damage" if res.get("has_cap") is True else "no_cap"
            else:
                default_kind = "dent"
            kinds = [default_kind]
        o["has_cap"] = res.get("has_cap")
        o["has_label"] = res.get("has_label")
        o["defect"] = defect
        o["defect_kinds"] = kinds
        o["condition_ko"] = _format_condition_ko(defect, kinds)
        o["inspect_reason"] = res.get("reason", "")
        o["inspected"] = True

    return objects, meta


def inspect_crop_file(crop_path, name="물체", provider=None, model=None):
    """단일 잘라낸 사진 파일(crop_path) 1장을 검사한다 (13주차 강의안 48p 코드 6 호환)."""
    with open(crop_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    extra_parts = _load_reference_parts()
    q = "이 %s 사진은 정상품인가? 뚜껑, 라벨 유무 및 손상, 외형, 표면을 차례로 확인한 뒤 판정하라." % name
    raw_text, meta = ask_vlm(
        user_text=q,
        system_prompt=INSPECT_SYSTEM_PROMPT,
        schema=SINGLE_DEFECT_SCHEMA,
        image_b64=b64,
        provider=provider,
        model=model,
        temperature=0.0,
        extra_parts=extra_parts if extra_parts else None,
    )
    res = json.loads(raw_text)
    res["condition_ko"] = _format_condition_ko(res.get("defect"), res.get("defect_kinds"))
    res["_meta"] = meta
    return res


def grasp_ok(image_path_or_b64, is_b64=False, provider=None, model=None):
    """집어 올린 뒤 그리퍼가 실제로 물체를 쥐고 있는지 영상으로 확인한다 (강의안 48p grasp_ok)."""
    if is_b64:
        b64 = image_path_or_b64
    else:
        with open(image_path_or_b64, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
    raw_text, _ = ask_vlm(
        user_text="로봇 그리퍼 두 손가락 사이에 물체가 실제로 잡혀 있는가? 이유(reason)를 먼저 쓰고 holding(true/false)을 답하라.",
        schema=GRASP_CHECK_SCHEMA,
        image_b64=b64,
        provider=provider,
        model=model,
        temperature=0.0,
    )
    return json.loads(raw_text)


def main():
    ap = argparse.ArgumentParser(description="L5 단일 물체 사진 외관/불량 검사기")
    ap.add_argument("image", help="검사할 물체 crop 이미지 경로 (.jpg/.png)")
    ap.add_argument("--name", default="bita500", help="물체 종류 힌트 (기본: bita500)")
    ap.add_argument("--provider", default=None)
    ap.add_argument("--model", default=None)
    args = ap.parse_args()

    out = inspect_crop_file(args.image, name=args.name, provider=args.provider, model=args.model)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
