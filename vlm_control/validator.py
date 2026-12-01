# -*- coding: utf-8 -*-
"""L3 계획 검증기 (Validator) - LLM/VLM 출력이 실행 가능한지 코드로 검증한다.

세 겹의 방어 중 2번째(의미 검증):
1. 형식 방어: JSON 스키마 제약 (plan_schema.json)
2. 의미 방어: validate() - 존재하는 id인가, 중복은 없는가, 팔이 닿는(reachable) 물체인가, 유효한 구역인가
3. 물리 방어: dofbot_arm.py (작업 영역, IK 해, 서보 각도 제한, 속도 제한)
"""

BOXES = ("left", "center", "right")
STATUSES = ("ok", "clarify", "refuse")
MAX_STEPS = 8


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def validate(plan, objects):
    """문제가 없으면 빈 리스트 [], 문제가 있으면 오류 사유 문자열 리스트를 반환한다."""
    if not isinstance(plan, dict):
        return ["계획이 JSON 객체(dict) 형식이 아님"]

    status = plan.get("status")
    if status not in STATUSES:
        return ["status 값 오류: %r (허용값: ok, clarify, refuse)" % (status,)]

    msg = plan.get("message")
    if not isinstance(msg, str) or not msg.strip():
        return ["message 필드가 비어 있음"]

    steps = plan.get("steps")
    if not isinstance(steps, list):
        return ["steps 필드가 배열(list)이 아님"]

    if status != "ok":
        if len(steps) > 0:
            return ["status가 %r 일 때는 steps가 빈 배열([])이어야 함 (현재 %d개)" % (status, len(steps))]
        return []

    errs = []
    if not (0 < len(steps) <= MAX_STEPS):
        errs.append("실행 단계 수 오류: %d개 (1~%d개여야 함)" % (len(steps), MAX_STEPS))
        return errs

    by_id = {}
    for o in objects:
        if _is_int(o.get("id")):
            by_id[o["id"]] = o

    used = set()
    for idx, st in enumerate(steps):
        step_no = idx + 1
        if not isinstance(st, dict):
            errs.append("%d단계: 항목이 객체가 아님" % step_no)
            continue

        oid = st.get("object_id")
        box = st.get("box")

        if not _is_int(oid):
            errs.append("%d단계: object_id(%r)가 정수가 아님" % (step_no, oid))
        elif oid not in by_id:
            errs.append("%d단계: 장면에 없는 object_id=%r 선택됨 (현재 id 목록: %s)"
                        % (step_no, oid, sorted(by_id.keys())))
        else:
            if oid in used:
                errs.append("%d단계: 같은 물체(object_id=%d)를 중복해서 옮기려 함" % (step_no, oid))
            used.add(oid)
            obj = by_id[oid]
            if not obj.get("reachable", True):
                reason = obj.get("unreachable_reason") or "작업 가능 영역 밖"
                errs.append("%d단계: object_id=%d(%s)는 팔이 닿지 않음 (%s)"
                            % (step_no, oid, obj.get("cls", "?"), reason))

        if box not in BOXES:
            errs.append("%d단계: 허용되지 않은 구역 box=%r (허용값: left, center, right)" % (step_no, box))

    return errs
