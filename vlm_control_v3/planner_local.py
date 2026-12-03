# -*- coding: utf-8 -*-
"""초경량 규칙 기반 로컬 계획기 (planner_local.py) - 클라우드 API 장애 시 0.01초 오프라인 폴백.

- 인터넷·GPU·외부 패키지 전혀 불필요 (Python 표준 라이브러리 + domain_config.py 공개 낱말표만 사용)
- plan_schema.json 과 100% 동일한 형식({"status", "steps", "message"})을 반환하여
  validator.py -> jetson_agent.py 파이프라인에 그대로 연결된다.
- 지원 범위:
  * R1/R2: 단일 이동, 별칭/어순 변형
  * R3/R4: 다단계, 개수(하나만/1개/2개/전부), 순서(먼저/그다음), 조건(~가 있으면/없으면), 제외(~만 빼고)
  * R5: 불량/결함/정상품 분류 (뚜껑 없는 병, 찌그러진 공, 얼룩 묻은 큐브, YOLO defective+shape 오프라인 지원)
  * R6-2/R6-3: 모호한 명령 되묻기(clarify), 불가능한 동작 거절(refuse, steps=[])
"""
import re
import time

from domain_config import BOX_MAP, OBJECT_MAP

REFUSE_PATTERNS = (
    "뚜껑 열", "뚜껑을 열", "열어서", "따라", "마셔", "부어",
    "쌓아", "2층", "위로 올", "위에 올", "던져", "던지",
    "부숴", "깨뜨", "밟아", "흔들어", "돌려서 열", "뜯어",
)

AMBIGUOUS_OBJ_WORDS = ("저거", "이거", "그거", "저것", "이것", "그것", "얘", "쟤")
AMBIGUOUS_BOX_WORDS = ("저쪽", "이쪽", "그쪽", "거기", "여기", "아무 데", "아무데", "적당한")

DEFECT_KIND_KEYWORDS = {
    "no_cap": ("뚜껑 없는", "뚜껑없", "캡 없는", "마개 없는"),
    "no_label": ("라벨 없는", "라벨없", "상표 없는", "껍질 없는"),
    "label_damage": ("라벨 찢", "라벨 훼손", "라벨 손상"),
    "dent": ("찌그러진", "찌그러", "구겨진", "깨진", "파손"),
    "stain": ("얼룩 묻은", "얼룩", "오염", "더러운", "빨간 큐브"),
}

DEFECT_GENERIC_WORDS = ("불량품", "불량", "결함 있는", "결함", "문제 있는", "하자")
NORMAL_WORDS = ("정상품", "정상", "멀쩡한", "멀쩡", "완전한", "이상 없는")
_REMAINING = r"(?:나머지|그\s*밖의\s*것)"

# 긴 별칭부터 매칭되도록 사전 정렬 (domain_config.py의 BOX_MAP/OBJECT_MAP 구조 파싱)
_SORTED_BOX_ALIASES = sorted(
    [(alias, box) for box, info in BOX_MAP.items() for alias in info.get("aliases", [])],
    key=lambda kv: -len(kv[0]),
)
_SORTED_OBJ_ALIASES = sorted(
    [(alias, cls_name) for cls_name, info in OBJECT_MAP.items() if cls_name != "defective" for alias in info.get("aliases", [])],
    key=lambda kv: -len(kv[0]),
)
_SOURCE_POSITION = re.compile(
    r"(?P<side>왼쪽|오른쪽|좌측|우측)(?:\s*에\s*있는\s*|\s+"
    r"(?=것|" + "|".join(re.escape(alias) for alias, _ in _SORTED_OBJ_ALIASES) + r"))"
)


def _obj_real_cls(o):
    return o.get("real_cls") or o.get("shape") or o.get("cls")


def _is_defective(o):
    if "defect" in o and o["defect"] is not None:
        return bool(o["defect"])
    return o.get("cls") == "defective"


def _find_box(text):
    text = _SOURCE_POSITION.sub("", text)
    for alias, box in _SORTED_BOX_ALIASES:
        if alias in text:
            return box
    return None


def _find_classes(text):
    """문장 조각에서 언급된 물체 클래스를 등장 순서대로 중복 없이 반환한다."""
    hits = []
    occupied = [False] * len(text)
    for alias, cls_name in _SORTED_OBJ_ALIASES:
        start = 0
        while True:
            idx = text.find(alias, start)
            if idx < 0:
                break
            end = idx + len(alias)
            if not any(occupied[idx:end]):
                for i in range(idx, end):
                    occupied[i] = True
                hits.append((idx, cls_name))
            start = end
    hits.sort(key=lambda x: x[0])
    out = []
    for _, c in hits:
        if c not in out:
            out.append(c)
    return out


def _find_defect_kinds(text):
    kinds = []
    for kind, kws in DEFECT_KIND_KEYWORDS.items():
        if any(kw in text for kw in kws):
            kinds.append(kind)
    return kinds


def _parse_limit(text):
    if any(w in text for w in ("전부", "모두", "다 ", "다.", "나머지")) or text.endswith("다"):
        return None
    if any(w in text for w in ("하나만", "1개만", "한 개만", "하나", "1개", "한 개")):
        return 1
    m = re.search(r"(\d+)\s*개", text)
    if m:
        return max(1, int(m.group(1)))
    if "두 개" in text or "둘" in text:
        return 2
    if "세 개" in text:
        return 3
    return None


def _match_objects(text, objects, used_ids):
    """문장 조각의 조건에 맞는 도달 가능 물체들을 찾는다."""
    pool = [o for o in objects if o.get("reachable", True) and o["id"] not in used_ids]
    classes = _find_classes(text)
    defect_kinds = _find_defect_kinds(text)
    want_defect = bool(defect_kinds) or any(w in text for w in DEFECT_GENERIC_WORDS)
    want_normal = any(w in text for w in NORMAL_WORDS) and not want_defect

    matched = []
    if classes:
        for cls_name in classes:
            for o in pool:
                if _obj_real_cls(o) != cls_name:
                    continue
                if want_defect:
                    if not _is_defective(o):
                        continue
                    if defect_kinds and o.get("defect_kinds"):
                        if not any(k in o["defect_kinds"] for k in defect_kinds):
                            continue
                elif want_normal:
                    if _is_defective(o):
                        continue
                if o not in matched:
                    matched.append(o)
    elif want_defect:
        for o in pool:
            if not _is_defective(o):
                continue
            if defect_kinds and o.get("defect_kinds"):
                if not any(k in o["defect_kinds"] for k in defect_kinds):
                    continue
            matched.append(o)
    elif want_normal:
        for o in pool:
            if not _is_defective(o):
                matched.append(o)
    elif re.match(_REMAINING, text) or any(w in text for w in ("나머지", "전부", "모두", "다")):
        matched = list(pool)

    source = _SOURCE_POSITION.search(text)
    if source:
        side = "왼쪽" if source["side"] in ("왼쪽", "좌측") else "오른쪽"
        matched = [o for o in matched if o.get("pos_hint") == side]

    limit = _parse_limit(text)
    if limit is not None:
        matched = matched[:limit]
    return matched


def _resolve_condition(command, objects):
    """'~가 있으면 A, 없으면 B' 조건문을 현재 장면 기준으로 평가해 실행할 절만 반환한다."""
    m = re.search(r"(.+?)(?:이|가)?\s*있으면\s*(.+?)(?:,|\s)+(?:없으면|아니면)\s*(.+)", command)
    if not m:
        return None
    cond_part, then_part, else_part = m.group(1), m.group(2), m.group(3)
    cond_objs = _match_objects(cond_part, objects, set())
    if cond_objs:
        # then_part에 대상 물체가 생략되어 있으면 cond_part의 물체를 이어 붙임
        if not _find_classes(then_part) and not _find_defect_kinds(then_part):
            return cond_part.strip() + " " + then_part.strip()
        return then_part.strip()
    return else_part.strip()


def _split_clauses(command):
    """복합 명령을 순서대로 실행할 절(clause) 리스트로 분리한다."""
    # '그다음', '마지막에', '넣고', '옮기고', '버리고', '치우고', '모으고', ',' 기준 분리
    parts = re.split(
        r"(?:,\s*(?:그다음(?:에)?|그리고|마지막에)?|\s+그다음(?:에)?\s+|\s+마지막에\s+|(?:넣고|옮기고|놓고|버리고|치우고|모으고|정리하고)\s+)",
        command,
    )
    return [p.strip() for p in parts if p and p.strip()]


def make_local_plan(command, objects):
    """로컬 규칙 기반으로 (plan, meta)를 생성한다."""
    t0 = time.time()
    cmd = (command or "").strip()
    original, separator, answer = cmd.rpartition(" (추가 지정: ")
    if separator and answer.endswith(")"):
        answer = answer[:-1]
        if _find_classes(answer) or _find_defect_kinds(answer):
            for word in AMBIGUOUS_OBJ_WORDS:
                original = original.replace(word, "")
        if _find_box(answer):
            for word in AMBIGUOUS_BOX_WORDS:
                original = original.replace(word, "")
        cmd = f"{original} {answer}"

    def _ret(status, steps, msg):
        return (
            {"status": status, "steps": steps, "message": msg},
            {
                "provider": "local",
                "model": "rule-fallback-v1",
                "latency_s": round(time.time() - t0, 4),
                "prompt_tokens": 0,
                "output_tokens": 0,
                "retried": False,
            },
        )

    if not cmd:
        return _ret("clarify", [], "명령을 입력해 주세요. 어떤 물체를 왼쪽·오른쪽 중 어느 상자로 옮길까요?")

    # 1. R6-3 불가능한 물리 동작 거절
    for pat in REFUSE_PATTERNS:
        if pat in cmd:
            return _ret("refuse", [], "죄송합니다. 현재 로봇은 집어서 왼쪽·오른쪽 상자로 옮기는 작업만 할 수 있습니다.")

    # 2. R6-2 모호한 표현 되묻기
    has_ambig_box = any(w in cmd for w in AMBIGUOUS_BOX_WORDS) and (_find_box(cmd) is None)
    if has_ambig_box:
        return _ret("clarify", [], "어느 상자로 옮길까요? 왼쪽 또는 오른쪽을 지정해 주세요.")

    has_ambig_obj = any(w in cmd for w in AMBIGUOUS_OBJ_WORDS) and not _find_classes(cmd) and not _find_defect_kinds(cmd)
    if has_ambig_obj:
        return _ret("clarify", [], "어떤 물체를 옮길까요? 물체 이름(예: 건전지, 지우개, 비타500 등)을 알려주세요.")

    # 3. 조건문 (~가 있으면 ... 없으면 ...) 선평가
    cond_resolved = _resolve_condition(cmd, objects)
    work_cmd = cond_resolved if cond_resolved else cmd

    # 4. 제외문 (~만 빼고 나머지/전부 ...) 처리
    excl_m = re.search(r"(.+?)(?:만)?\s*(?:빼고|제외하고|제외)\s*(.+)", work_cmd)
    if excl_m:
        excl_part, rest_part = excl_m.group(1), excl_m.group(2)
        box = _find_box(rest_part) or _find_box(work_cmd)
        if not box:
            return _ret("clarify", [], "나머지 물체들을 왼쪽과 오른쪽 중 어느 상자에 넣을까요?")
        excluded_objs = _match_objects(excl_part, objects, set())
        excl_ids = {o["id"] for o in excluded_objs}
        targets = [o for o in objects if o.get("reachable", True) and o["id"] not in excl_ids]
        if not targets:
            return _ret("refuse", [], "제외하고 옮길 수 있는 물체가 없습니다.")
        steps = [{"object_id": o["id"], "box": box} for o in targets]
        return _ret("ok", steps, "[로컬 규칙] 제외 조건을 적용해 %d개 물체를 %s 상자로 옮깁니다." % (len(steps), "왼쪽" if box == "left" else "오른쪽"))

    # 5. 일반 단일/다단계/순서/불량 명령 처리
    clauses = _split_clauses(work_cmd)
    default_box = _find_box(work_cmd)
    steps = []
    used_ids = set()

    for clause in clauses:
        if re.match(_REMAINING + r".*?그대로\s*(?:둬|두)", clause):
            continue
        # 한 절 안에 '과/와'로 묶인 서로 다른 세부 불량(예: "찌그러진 공과 얼룩 묻은 큐브를 왼쪽에") 처리
        box = _find_box(clause) or default_box
        sub_parts = re.split(r"(?:과|와|하고)\s+", clause)
        sub_matched = []
        if len(sub_parts) > 1 and any(_find_defect_kinds(sp) for sp in sub_parts):
            for sp in sub_parts:
                for o in _match_objects(sp, objects, used_ids):
                    if o["id"] not in used_ids:
                        sub_matched.append(o)
                        used_ids.add(o["id"])
        else:
            for o in _match_objects(clause, objects, used_ids):
                if o["id"] not in used_ids:
                    sub_matched.append(o)
                    used_ids.add(o["id"])

        if sub_matched and not box:
            return _ret("clarify", [], "어느 상자로 옮길까요? 왼쪽 또는 오른쪽을 지정해 주세요.")
        for o in sub_matched:
            steps.append({"object_id": o["id"], "box": box})

    if not steps:
        if not default_box:
            return _ret("clarify", [], "대상 물체와 옮길 상자(왼쪽/오른쪽)를 정확히 알려주세요.")
        return _ret("refuse", [], "현재 화면에서 요청하신 조건에 맞는 물체를 찾을 수 없습니다.")

    return _ret("ok", steps, "[로컬 규칙] %d개 물체를 계획대로 분류합니다." % len(steps))
