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

# 긴 별칭부터 매칭되도록 사전 정렬 (domain_config.py의 BOX_MAP/OBJECT_MAP 구조 파싱)
_SORTED_BOX_ALIASES = sorted(
    [(alias, box) for box, info in BOX_MAP.items() for alias in info.get("aliases", [])],
    key=lambda kv: -len(kv[0]),
)
_SORTED_OBJ_ALIASES = sorted(
    [(alias, cls_name) for cls_name, info in OBJECT_MAP.items() if cls_name != "defective" for alias in info.get("aliases", [])],
    key=lambda kv: -len(kv[0]),
)


def _obj_real_cls(o):
    return o.get("real_cls") or o.get("shape") or o.get("cls")


def _is_defective(o):
    if "defect" in o and o["defect"] is not None:
        return bool(o["defect"])
    return o.get("cls") == "defective"


_SOURCE_POSITION = re.compile(
    r"(?P<side>왼쪽|오른쪽|좌측|우측)(?:\s*에\s*있는\s*|\s+"
    r"(?=것|" + "|".join(re.escape(alias) for alias, _ in _SORTED_OBJ_ALIASES) + r"))"
)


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
    # 명시적 개수(1개, 2개, 하나만 등)가 있으면 '모두/전부'보다 우선 적용
    if any(w in text for w in ("하나만", "1개만", "한 개만", "하나", "1개", "한 개")):
        return 1
    m = re.search(r"(\d+)\s*개", text)
    if m:
        return max(1, int(m.group(1)))
    if "두 개" in text or "둘" in text:
        return 2
    if "세 개" in text:
        return 3
    if any(w in text for w in ("전부", "모두", "다 ", "다.", "나머지")) or text.endswith("다"):
        return None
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
    elif re.match(r"그\s*밖의\s*것", text) or any(w in text for w in ("나머지", "다른건", "다른 건", "다른 것", "다른것", "그 외", "전부", "모두", "다")):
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
    """'~가 있으면 A, 없으면 B' 및 '~가 없으면 A, 있으면 B' 조건문을 현재 장면 기준으로 치환한다."""
    prefix_pat = r"^(.*(?:,|마지막에|그\s*다음(?:에)?|정리하고|넣고|옮기고|버리고|치우고)\s+)?"

    def _inherit_subject(chosen_part, other_part):
        if _find_classes(chosen_part) or _find_defect_kinds(chosen_part):
            return chosen_part
        if _find_classes(other_part) or _find_defect_kinds(other_part):
            subj = re.sub(r"\s*(?:왼쪽|좌측|오른쪽|우측).*$", "", other_part).strip()
            if subj:
                return subj + " " + chosen_part
        return chosen_part

    # 패턴 1: X 있으면 A, 없으면 B
    m1 = re.search(
        prefix_pat + r"([^,]+?)(?:이|가)?\s*있으면\s*(.+?)(?:,|(?:\s*(?:옮기고|넣고|버리고|치우고|하고))|\s)+(?:없으면|아니면)\s*(.+)",
        command,
    )
    if m1:
        prefix = (m1.group(1) or "").strip()
        cond_part, then_part, else_part = m1.group(2), m1.group(3), m1.group(4)
        cond_objs = _match_objects(cond_part, objects, set())
        chosen = then_part.strip() if cond_objs else _inherit_subject(else_part.strip(), then_part.strip())
        if cond_objs and not _find_classes(chosen) and not _find_defect_kinds(chosen):
            chosen = cond_part.strip() + " " + chosen
        return (prefix + ", " + chosen) if prefix else chosen

    # 패턴 2 (역순): X 없으면 A, 있으면 B
    m2 = re.search(
        prefix_pat + r"([^,]+?)(?:이|가)?\s*없으면\s*(.+?)(?:,|(?:\s*(?:옮기고|넣고|버리고|치우고|하고))|\s)+있으면\s*(.+)",
        command,
    )
    if m2:
        prefix = (m2.group(1) or "").strip()
        cond_part, absent_part, present_part = m2.group(2), m2.group(3), m2.group(4)
        cond_objs = _match_objects(cond_part, objects, set())
        chosen = _inherit_subject(present_part.strip(), absent_part.strip()) if cond_objs else absent_part.strip()
        if cond_objs and not _find_classes(chosen) and not _find_defect_kinds(chosen):
            chosen = cond_part.strip() + " " + chosen
        return (prefix + ", " + chosen) if prefix else chosen

    # 패턴 3 (단일 조건문): X 있으면 Y  /  X 없으면 Y
    m3 = re.search(prefix_pat + r"([^,]+?)(?:이|가)?\s*(있으면|없으면)\s*(.+)", command)
    if m3:
        prefix = (m3.group(1) or "").strip()
        cond_part, cond_op, body_part = m3.group(2), m3.group(3), m3.group(4).strip()
        cond_exists = bool(_match_objects(cond_part, objects, set()))
        ok_cond = cond_exists if cond_op == "있으면" else (not cond_exists)
        if ok_cond:
            chosen = body_part
            first_seg = re.split(r"(?:\.|,|그\s*다음)", chosen, maxsplit=1)[0]
            if cond_exists and not _find_classes(first_seg) and not _find_defect_kinds(first_seg) and not re.search(r"(?:빼고|제외)", first_seg):
                chosen = cond_part.strip() + " " + chosen
            return (prefix + ", " + chosen) if prefix else chosen
        return prefix if prefix else "__COND_FALSE__"

    return None


def _split_clauses(command):
    """복합 명령을 순서대로 실행할 절(clause) 리스트로 분리한다."""
    # 쉼표 없이 '오른쪽 다른건...' 처럼 박스 뒤에 새 주어가 바로 이어지는 경우도 절로 분리
    norm = re.sub(
        r"((?:왼쪽|좌측|오른쪽|우측)(?:\s*(?:박스|상자))?(?:으로|로|에)?)\s+(?=(?:다른\s*건|다른\s*것|나머지|정상품|불량품|결함))",
        r"\1, ",
        command,
    )
    parts = re.split(
        r"(?:\.\s+(?:그\s*다음(?:에)?\s+|그리고\s+)?|,\s*(?:그\s*다음(?:에)?|그리고)?|\s+그\s*다음(?:에)?\s+|(?:정리하고|모아두고|모으고|넣고|옮기고|버리고|치우고|놓고|두고)\s+)",
        norm,
    )
    clauses = [p.strip() for p in parts if p and p.strip()]
    # 도치법 병합: 앞절에 박스만 있고 물체명이 없는데, 바로 뒷절에 물체명만 있고 박스가 없으면 한 절로 합침
    merged = []
    for c in clauses:
        if (
            merged
            and _find_box(merged[-1]) is not None
            and not _find_classes(merged[-1])
            and not _find_defect_kinds(merged[-1])
            and not any(w in merged[-1] for w in DEFECT_GENERIC_WORDS + NORMAL_WORDS)
            and _find_box(c) is None
            and (_find_classes(c) or _find_defect_kinds(c) or any(w in c for w in DEFECT_GENERIC_WORDS + NORMAL_WORDS))
        ):
            merged[-1] = merged[-1] + " " + c
        else:
            merged.append(c)
    clauses = merged
    # '마지막에'가 포함된 절은 실제 실행 순서의 맨 뒤로 배치
    normal_c = [c for c in clauses if "마지막에" not in c]
    last_c = [c for c in clauses if "마지막에" in c]
    return normal_c + last_c


CONFIRM_WORDS = (
    "응", "네", "예", "그래", "좋아", "상관없", "아무거나", "포함", "둘 다", "둘다",
    "있는 것만", "있는것만", "1개만", "하나만", "한 개만", "그냥",
    "옮겨", "치워", "버려", "넣어", "놓아", "정리", "모아", "알겠어",
)


def _apply_clarify_answer(cmd):
    """되묻기 후 '(추가 지정: ...)' 답변이 붙어 오면 (정리된 명령, clarify_box, confirmed, clarify_state)를 반환한다."""
    clarify_box = None
    confirmed = False
    clarify_state = None
    base = cmd
    while True:
        m = re.search(r"\(추가 지정:\s*([^()]+?)\)\s*$", base)
        if not m:
            break
        base = base[:m.start()].strip()
        ans = m.group(1).strip()
        if any(w in ans for w in CONFIRM_WORDS):
            confirmed = True
        has_ans_norm = any(w in ans for w in NORMAL_WORDS)
        has_ans_def = any(w in ans for w in DEFECT_GENERIC_WORDS)
        if has_ans_norm and has_ans_def:
            confirmed = True
        elif has_ans_norm:
            confirmed = True
            if clarify_state is None:
                clarify_state = "normal"
        elif has_ans_def:
            confirmed = True
            if clarify_state is None:
                clarify_state = "defect"
        ans_box = _find_box(ans)
        ans_objs = _find_classes(ans) or _find_defect_kinds(ans)

        if ans_box:
            if clarify_box is None:
                clarify_box = ans_box
            for w in AMBIGUOUS_BOX_WORDS:
                if w in base:
                    base = base.replace(w, ans)
        if ans_objs:
            replaced = False
            for w in AMBIGUOUS_OBJ_WORDS:
                if w in base:
                    base = base.replace(w, ans)
                    replaced = True
            if not replaced and not ans_box:
                base = ans + " " + base
        if not ans_box and not ans_objs and not confirmed:
            base = base + " " + ans
    return base, clarify_box, confirmed, clarify_state


def make_local_plan(command, objects):
    """로컬 규칙 기반으로 (plan, meta)를 생성한다."""
    t0 = time.time()
    cmd, clarify_box, confirmed, clarify_state = _apply_clarify_answer((command or "").strip())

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

    # 2. R6-2 모호한 표현 되묻기 (부분적으로 모호한 표현이 섞여 있어도 되묻기)
    if any(w in cmd for w in AMBIGUOUS_BOX_WORDS):
        return _ret("clarify", [], "어느 상자로 옮길까요? 모호한 위치 대신 왼쪽 또는 오른쪽을 지정해 주세요.")

    has_ambig_obj = any(w in cmd for w in AMBIGUOUS_OBJ_WORDS) and not _find_classes(cmd) and not _find_defect_kinds(cmd)
    if has_ambig_obj:
        return _ret("clarify", [], "어떤 물체를 옮길까요? 물체 이름(예: 건전지, 지우개, 비타500 등)을 알려주세요.")

    # 3. 조건문 (~가 있으면 ... 없으면 ... / 단일 조건문) 선평가
    cond_resolved = _resolve_condition(cmd, objects)
    if cond_resolved == "__COND_FALSE__":
        return _ret("refuse", [], "조건에 해당하지 않아 옮길 물체가 없습니다.")
    work_cmd = cond_resolved if cond_resolved else cmd

    # 4. 일반 단일/다단계/순서/제외/불량 명령 처리 (절 단위로 처리)
    clauses = _split_clauses(work_cmd)
    default_box = _find_box(work_cmd)
    steps = []
    used_ids = set()

    def _with_state(txt):
        if not clarify_state or _find_defect_kinds(txt) or any(w in txt for w in DEFECT_GENERIC_WORDS + NORMAL_WORDS):
            return txt
        return ("정상품 " if clarify_state == "normal" else "불량품 ") + txt

    # 다른 절에 명시적으로 지정된 물체(예: '공은 마지막에 오른쪽 상자에')가 있으면,
    # 앞선 불량/나머지 절에서 먼저 빼앗아 가지 않도록 예약 ID 파악
    explicit_single_ids = set()
    if len(clauses) > 1:
        for c in clauses:
            if not re.search(r"(?:빼고|제외하고|제외)", c) and _find_classes(c) and not any(w in c for w in ("나머지", "다른건", "다른 건", "전부", "모두")):
                for o in _match_objects(_with_state(c), objects, set()):
                    explicit_single_ids.add(o["id"])

    for idx_c, clause in enumerate(clauses):
        if re.match(r"(?:나머지|그\s*밖의\s*것).*?그대로\s*(?:둬|두)", clause):
            continue
        # 여러 절이 있을 때 박스가 빠진 절 처리:
        # 단, '건전지 1개, 지우개 1개, 나무 블록 1개를 좌측 박스에'처럼 동사·박스 없이 쉼표로 나열된 앞 절은 뒤 절의 박스를 공유!
        clause_box = _find_box(clause) or clarify_box
        has_action_verb = bool(re.search(r"(?:넣|옮|버|치|놓|정리|모아|모으|두)", clause))
        if clause_box is None and len(clauses) > 1 and not has_action_verb:
            for nxt in clauses[idx_c + 1:]:
                nb = _find_box(nxt)
                if nb:
                    clause_box = nb
                    break
        box = clause_box if len(clauses) > 1 else (clause_box or default_box)

        excl_m = re.search(r"(.+?)(?:만)?\s*(?:빼고|제외하고|제외)\s*(.+)", clause)
        sub_matched = []
        if excl_m:
            excl_part, rest_part = excl_m.group(1), excl_m.group(2)
            excl_ids = {o["id"] for o in _match_objects(_with_state(excl_part), objects, set())}
            # rest_part에 '불량품/정상품' 같은 범위 조건이 있으면 그 범위 안에서만 제외
            cand_objs = _match_objects(rest_part, objects, used_ids | excl_ids)
            if not cand_objs and not any(w in rest_part for w in DEFECT_GENERIC_WORDS + NORMAL_WORDS):
                cand_objs = [o for o in objects if o.get("reachable", True) and o["id"] not in (used_ids | excl_ids)]
            for o in cand_objs:
                if len(clauses) > 1 and o["id"] in explicit_single_ids:
                    continue
                if o["id"] not in used_ids:
                    sub_matched.append(o)
                    used_ids.add(o["id"])
        else:
            eff_clause = _with_state(clause)
            sub_parts = re.split(r"(?:과|와|하고)\s+", eff_clause)
            if len(sub_parts) > 1 and any(_find_defect_kinds(sp) for sp in sub_parts):
                for sp in sub_parts:
                    for o in _match_objects(sp, objects, used_ids):
                        if o["id"] not in used_ids:
                            sub_matched.append(o)
                            used_ids.add(o["id"])
            else:
                for o in _match_objects(eff_clause, objects, used_ids):
                    if o["id"] not in used_ids:
                        sub_matched.append(o)
                        used_ids.add(o["id"])

        # 같은 종류의 물체에 정상품과 불량품이 함께 있는데 정상/불량을 명시하지 않았고 '전부/모두'도 아니면 되묻기
        if (
            not confirmed
            and not excl_m
            and not _find_defect_kinds(clause)
            and not any(w in clause for w in DEFECT_GENERIC_WORDS + NORMAL_WORDS + ("전부", "모두", "나머지", "다른건", "다른 건"))
            and _find_classes(clause)
        ):
            for cname in _find_classes(clause):
                same_cls_pool = [o for o in objects if o.get("reachable", True) and _obj_real_cls(o) == cname]
                has_norm = any(not _is_defective(o) for o in same_cls_pool)
                has_def = any(_is_defective(o) for o in same_cls_pool)
                if has_norm and has_def:
                    ko_name = same_cls_pool[0].get("label_ko") or cname
                    return _ret(
                        "clarify",
                        [],
                        "화면에 정상 %s와(과) 불량 %s이(가) 함께 있습니다. 정상품, 불량품 중 어떤 것을 옮길까요? (상관없으면 '포함' 또는 '응')"
                        % (ko_name, ko_name),
                    )

        # 앞 단계에서 이미 다 써버려 뒷 단계 물체가 0개가 된 경우 되묻기
        if not confirmed and not sub_matched and len(steps) > 0 and _find_classes(clause):
            req_cls = _find_classes(clause)
            if any(_obj_real_cls(o) in req_cls for o in objects if o.get("reachable", True)):
                return _ret(
                    "clarify",
                    [],
                    "'%s'에 필요한 물체가 이미 앞 단계에서 모두 사용되어 부족합니다. 앞 단계(%d개)만 옮길까요?"
                    % (clause, len(steps)),
                )

        # 요청한 개수(예: 2개)보다 실제 장면에 있는 물체가 부족하면 임의로 옮기지 않고 되묻기
        req_limit = _parse_limit(clause)
        if not confirmed and req_limit is not None and 0 < len(sub_matched) < req_limit:
            return _ret(
                "clarify",
                [],
                "요청하신 물체는 %d개인데 현재 화면에는 %d개뿐입니다. 있는 %d개만 옮길까요?"
                % (req_limit, len(sub_matched), len(sub_matched)),
            )

        if sub_matched and not box:
            return _ret("clarify", [], "'%s'의 물체는 왼쪽과 오른쪽 중 어느 상자로 옮길까요?" % clause)
        for o in sub_matched:
            steps.append({"object_id": o["id"], "box": box})

    if not steps:
        if not default_box:
            return _ret("clarify", [], "대상 물체와 옮길 상자(왼쪽/오른쪽)를 정확히 알려주세요.")
        return _ret("refuse", [], "현재 화면에서 요청하신 조건에 맞는 물체를 찾을 수 없습니다.")

    return _ret("ok", steps, "[로컬 규칙] %d개 물체를 계획대로 분류합니다." % len(steps))
