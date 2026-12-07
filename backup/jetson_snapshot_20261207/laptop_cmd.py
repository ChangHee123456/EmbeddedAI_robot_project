#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""노트북(Windows PC)용 L3~L5 자연어 명령 콘솔.

동작 흐름:
  1. Jetson 에이전트(:5001)에서 현재 검출된 물체 목록(objects), 하단 id 번호표 사진, 확대 Crop 사진을 받아옴
  2. 외관/불량 조건 명령 시 inspector.py 로 세부 상태(뚜껑 없음, 라벨 없음, 라벨 손상, 찌그러짐) 선행 판정
  3. VLM API 로 자연어 명령 -> 구조화 JSON 계획 생성 (planner.py) 및 의미·도달성 검증 (validator.py)
  4. 기본은 안전한 DRY-RUN(계획만 확인, 모터 정지). --execute 또는 `/exec on` 일 때만 구동하며, 파지 실패 시 자동 재시도!

사용 예시 (노트북 PowerShell):
  # 1) 로봇 연결 전 모의 장면 테스트 (--mock / --mock-defects)
  python laptop_cmd.py --mock
  python laptop_cmd.py --mock-defects

  # 2) 실제 Jetson 카메라 장면으로 계획만 확인 (모터 안 움직임, 안전)
  python laptop_cmd.py

  # 3) 실제 DOFBOT 로봇 팔 구동까지 실행 (--execute)
  python laptop_cmd.py --execute
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from gemini_client import list_gemini_models, load_env
from inspector import REAL_CLS_ENUM, inspect_scene_objects, save_reference_crop
from planner import make_plan

MOCK_OBJECTS = [
    {"id": 0, "cls": "AA", "label_ko": "건전지", "score": 0.94, "x": 185.0, "y": -35.0, "pos_hint": "오른쪽", "reachable": True, "unreachable_reason": None},
    {"id": 1, "cls": "AA", "label_ko": "건전지", "score": 0.91, "x": 210.0, "y": 55.0, "pos_hint": "왼쪽", "reachable": True, "unreachable_reason": None},
    {"id": 2, "cls": "ball", "label_ko": "공", "score": 0.96, "x": 224.0, "y": -28.0, "pos_hint": "오른쪽", "reachable": True, "unreachable_reason": None},
    {"id": 3, "cls": "bita500", "label_ko": "비타500", "score": 0.95, "x": 195.0, "y": 40.0, "pos_hint": "왼쪽", "reachable": True, "unreachable_reason": None},
    {"id": 4, "cls": "eraser", "label_ko": "지우개", "score": 0.89, "x": 175.0, "y": -5.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
    {"id": 5, "cls": "square", "label_ko": "큐브", "score": 0.93, "x": 235.0, "y": 15.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
]

MOCK_DEFECT_OBJECTS = [
    {"id": 0, "cls": "bita500", "real_cls": "bita500", "label_ko": "비타500", "condition_ko": "정상품", "defect": False, "defect_kinds": ["none"], "has_cap": True, "has_label": True, "inspect_reason": "뚜껑과 라벨 모두 정상 부착됨", "inspected": True, "score": 0.95, "x": 190.0, "y": -45.0, "pos_hint": "오른쪽", "reachable": True, "unreachable_reason": None},
    {"id": 1, "cls": "defective", "real_cls": "bita500", "label_ko": "비타500", "condition_ko": "불량(뚜껑 없음)", "defect": True, "defect_kinds": ["no_cap"], "has_cap": False, "has_label": True, "inspect_reason": "병 입구에 뚜껑이 없고 라벨은 부착됨", "inspected": True, "score": 0.91, "x": 205.0, "y": 5.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
    {"id": 2, "cls": "defective", "real_cls": "bita500", "label_ko": "비타500", "condition_ko": "불량(라벨 없음)", "defect": True, "defect_kinds": ["no_label"], "has_cap": True, "has_label": False, "inspect_reason": "뚜껑은 닫혀 있으나 몸통에 비타500 라벨이 벗겨져 없음", "inspected": True, "score": 0.89, "x": 215.0, "y": 50.0, "pos_hint": "왼쪽", "reachable": True, "unreachable_reason": None},
    {"id": 3, "cls": "defective", "real_cls": "cup", "label_ko": "종이컵", "condition_ko": "불량(찌그러짐)", "defect": True, "defect_kinds": ["dent"], "has_cap": False, "has_label": False, "inspect_reason": "하얀 종이컵 옆면이 심하게 찌그러짐", "inspected": True, "score": 0.92, "x": 180.0, "y": 35.0, "pos_hint": "왼쪽", "reachable": True, "unreachable_reason": None},
]

# 경진대회 실전형 가상 장면 (P1~P6 6칸: 정상 3종 + 불량 3종 혼합, MuJoCo 없이 R1~R6 전 라운드 리허설 가능)
MOCK_COMP_OBJECTS = [
    {"id": 0, "cls": "AA", "real_cls": "AA", "label_ko": "건전지", "condition_ko": "정상품", "defect": False, "defect_kinds": ["none"], "inspected": True, "score": 0.95, "x": 180.0, "y": 50.0, "pos_hint": "왼쪽", "reachable": True, "unreachable_reason": None},
    {"id": 1, "cls": "eraser", "real_cls": "eraser", "label_ko": "지우개", "condition_ko": "정상품", "defect": False, "defect_kinds": ["none"], "inspected": True, "score": 0.92, "x": 180.0, "y": 0.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
    {"id": 2, "cls": "cup", "real_cls": "cup", "label_ko": "종이컵", "condition_ko": "정상품", "defect": False, "defect_kinds": ["none"], "inspected": True, "score": 0.94, "x": 180.0, "y": -50.0, "pos_hint": "오른쪽", "reachable": True, "unreachable_reason": None},
    {"id": 3, "cls": "defective", "real_cls": "bita500", "label_ko": "비타500", "condition_ko": "불량(뚜껑 없음)", "defect": True, "defect_kinds": ["no_cap"], "has_cap": False, "has_label": True, "inspect_reason": "병 입구에 뚜껑이 없음", "inspected": True, "score": 0.93, "x": 230.0, "y": 50.0, "pos_hint": "왼쪽", "reachable": True, "unreachable_reason": None},
    {"id": 4, "cls": "defective", "real_cls": "ball", "label_ko": "공", "condition_ko": "불량(찌그러짐)", "defect": True, "defect_kinds": ["dent"], "inspect_reason": "주황 탁구공 옆면이 움푹 찌그러짐", "inspected": True, "score": 0.91, "x": 230.0, "y": 0.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
    {"id": 5, "cls": "defective", "real_cls": "square", "label_ko": "큐브", "condition_ko": "불량(오염/얼룩)", "defect": True, "defect_kinds": ["stain"], "inspect_reason": "빨간색 불량 큐브(오염/얼룩)", "inspected": True, "score": 0.94, "x": 230.0, "y": -50.0, "pos_hint": "오른쪽", "reachable": True, "unreachable_reason": None},
]

# 전 품목 가상 장면 (정상품 6종 각 1개 + 불량품 5종 각 1개 = 총 11개, 건전지 1개)
MOCK_ALL_OBJECTS = [
    {"id": 0,  "cls": "AA",        "real_cls": "AA",      "label_ko": "건전지",  "condition_ko": "정상품",           "defect": False, "defect_kinds": ["none"],     "inspected": True, "score": 0.95, "x": 175.0, "y":  60.0, "pos_hint": "왼쪽",   "reachable": True, "unreachable_reason": None},
    {"id": 1,  "cls": "square",    "real_cls": "square",  "label_ko": "큐브",    "condition_ko": "정상품",           "defect": False, "defect_kinds": ["none"],     "inspected": True, "score": 0.94, "x": 175.0, "y":  20.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
    {"id": 2,  "cls": "eraser",    "real_cls": "eraser",  "label_ko": "지우개",  "condition_ko": "정상품",           "defect": False, "defect_kinds": ["none"],     "inspected": True, "score": 0.93, "x": 175.0, "y": -20.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
    {"id": 3,  "cls": "bita500",   "real_cls": "bita500", "label_ko": "비타500", "condition_ko": "정상품",           "defect": False, "defect_kinds": ["none"],     "has_cap": True,  "has_label": True,  "inspected": True, "score": 0.96, "x": 175.0, "y": -60.0, "pos_hint": "오른쪽", "reachable": True, "unreachable_reason": None},
    {"id": 4,  "cls": "ball",      "real_cls": "ball",    "label_ko": "공",      "condition_ko": "정상품",           "defect": False, "defect_kinds": ["none"],     "inspected": True, "score": 0.95, "x": 205.0, "y":  50.0, "pos_hint": "왼쪽",   "reachable": True, "unreachable_reason": None},
    {"id": 5,  "cls": "cup",       "real_cls": "cup",     "label_ko": "종이컵",  "condition_ko": "정상품",           "defect": False, "defect_kinds": ["none"],     "inspected": True, "score": 0.94, "x": 205.0, "y":   0.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
    {"id": 6,  "cls": "defective", "real_cls": "bita500", "label_ko": "비타500", "condition_ko": "불량(뚜껑 없음)",  "defect": True,  "defect_kinds": ["no_cap"],   "has_cap": False, "has_label": True,  "inspect_reason": "병 입구에 뚜껑이 없음", "inspected": True, "score": 0.92, "x": 205.0, "y": -50.0, "pos_hint": "오른쪽", "reachable": True, "unreachable_reason": None},
    {"id": 7,  "cls": "defective", "real_cls": "bita500", "label_ko": "비타500", "condition_ko": "불량(라벨 없음)",  "defect": True,  "defect_kinds": ["no_label"], "has_cap": True,  "has_label": False, "inspect_reason": "몸통 라벨이 벗겨져 없음", "inspected": True, "score": 0.90, "x": 235.0, "y":  60.0, "pos_hint": "왼쪽",   "reachable": True, "unreachable_reason": None},
    {"id": 8,  "cls": "defective", "real_cls": "ball",    "label_ko": "공",      "condition_ko": "불량(찌그러짐)",   "defect": True,  "defect_kinds": ["dent"],     "inspect_reason": "주황 탁구공 옆면이 움푹 찌그러짐", "inspected": True, "score": 0.91, "x": 235.0, "y":  20.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
    {"id": 9,  "cls": "defective", "real_cls": "square",  "label_ko": "큐브",    "condition_ko": "불량(오염/얼룩)",  "defect": True,  "defect_kinds": ["stain"],    "inspect_reason": "빨간색 불량 큐브(오염/얼룩)", "inspected": True, "score": 0.93, "x": 235.0, "y": -20.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
    {"id": 10, "cls": "defective", "real_cls": "cup",     "label_ko": "종이컵",  "condition_ko": "불량(찌그러짐)",   "defect": True,  "defect_kinds": ["dent"],     "inspect_reason": "하얀 종이컵 옆면이 찌그러짐", "inspected": True, "score": 0.92, "x": 235.0, "y": -60.0, "pos_hint": "오른쪽", "reachable": True, "unreachable_reason": None},
]

TRACE_LOG_PATH = os.path.join(HERE, "logs", "trace.jsonl")


def _trace(t0, state, **info):
    """14주차 vla_agent.py 스타일의 상태 전이 타임라인 로그를 logs/trace.jsonl에 기록한다."""
    try:
        log_dir = os.path.dirname(TRACE_LOG_PATH)
        if not os.path.isdir(log_dir):
            os.makedirs(log_dir)
        row = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "t": round(time.time() - t0, 2), "state": state}
        row.update(info)
        with open(TRACE_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _http_json(url, method="GET", payload=None, timeout=60):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        raise RuntimeError("Jetson HTTP %d 오류: %s" % (e.code, body))
    except urllib.error.URLError as e:
        raise RuntimeError(
            "Jetson(%s)에 연결할 수 없습니다 (%s).\n"
            "  -> Jetson SSH에서 `cd ~/work/vla/ctrl && python3 jetson_agent.py` 가 켜져 있는지 확인하세요.\n"
            "  -> 로봇 없이 계획기만 먼저 테스트하려면 `--mock` 옵션을 붙여 실행하세요."
            % (url, e.reason)
        )


def fetch_scene(jetson_url, mock=False, mock_defects=False, mock_comp=False, mock_all=False, move_look=False, use_image=True):
    if mock_all:
        return [dict(o) for o in MOCK_ALL_OBJECTS], None
    if mock_comp:
        return [dict(o) for o in MOCK_COMP_OBJECTS], None
    if mock_defects:
        return [dict(o) for o in MOCK_DEFECT_OBJECTS], None
    if mock:
        return [dict(o) for o in MOCK_OBJECTS], None
    q = "look=%d&image=%d&crops=1" % (1 if move_look else 0, 1 if use_image else 0)
    res = _http_json("%s/observe?%s" % (jetson_url.rstrip("/"), q), timeout=30)
    if not res.get("ok"):
        raise RuntimeError("Jetson 관측 실패: %s" % res.get("error"))
    return res.get("objects", []), res.get("image_b64")


def print_scene(objects, is_mock=False):
    tag = "MOCK 가상 장면" if is_mock else "실시간 카메라 관측"
    print("\n[%s] 검출된 물체 %d개:" % (tag, len(objects)))
    if not objects:
        print("  (검출된 물체가 없습니다)")
        return
    for o in objects:
        status = "가능" if o.get("reachable", True) else ("불가: " + str(o.get("unreachable_reason")))
        pos = "(%5.0f, %5.0f) mm [%s]" % (o.get("x") or 0, o.get("y") or 0, o.get("pos_hint", ""))
        cond = (" | 상태: " + o["condition_ko"]) if o.get("condition_ko") else ""
        print("  id=%-2d | %-9s (%s) | 신뢰도 %.2f | %s | %s%s"
              % (o["id"], o["cls"], o.get("label_ko", ""), o.get("score", 0.0), pos, status, cond))


def run_once(command, jetson_url, execute=False, mock=False, mock_defects=False, mock_comp=False, mock_all=False,
             use_image=True, provider=None, model=None, retries=2, force_inspect=False):
    """명령 1회 처리. 되묻기(clarify) 상태면 'clarify'를 반환해 다음 입력과 이어 붙일 수 있게 한다."""
    t0 = time.time()
    is_any_mock = bool(mock or mock_defects or mock_comp or mock_all)
    objects, image_b64 = fetch_scene(
        jetson_url, mock=mock, mock_defects=mock_defects, mock_comp=mock_comp, mock_all=mock_all,
        move_look=False, use_image=use_image
    )
    _trace(t0, "OBSERVE", command=command, count=len(objects), mock=is_any_mock)
    print_scene(objects, is_mock=is_any_mock)

    print("\n[VLM 계획 생성 중...] 명령: %r" % command)
    plan, errs, meta = make_plan(
        command, objects, image_b64=image_b64, provider=provider, model=model,
        force_inspect=force_inspect
    )
    _trace(t0, "REPLAN" if meta.get("retried") else "PLAN",
           status=(plan or {}).get("status"), steps=len((plan or {}).get("steps") or []),
           errors=errs, latency_s=meta.get("latency_s"))

    print("[응답 시간] %.2f초 (모델: %s, 입력토큰: %s, 출력토큰: %s%s)" % (
        meta.get("latency_s", 0.0),
        meta.get("model", ""),
        meta.get("prompt_tokens", "-"),
        meta.get("output_tokens", "-"),
        ", 1회 자동재시도됨" if meta.get("retried") else "",
    ))
    print("[생성된 JSON 계획]\n" + json.dumps(plan, ensure_ascii=False, indent=2))

    if errs:
        _trace(t0, "VALIDATE_ERR", errors=errs)
        print("\n[검증 실패 - 모터로 전달하지 않고 차단됨]")
        for e in errs:
            print("  - " + e)
        return "error"

    status = plan["status"]
    if status == "clarify":
        _trace(t0, "CLARIFY", message=plan["message"])
        print("\n[되묻기 (clarify)] 로봇: %s" % plan["message"])
        print("  (답변을 입력하시면 원래 명령과 합쳐서 다시 계획을 세웁니다)")
        return "clarify"

    if status == "refuse":
        _trace(t0, "REFUSE", message=plan["message"])
        print("\n[명령 거부 (refuse)] 로봇: %s" % plan["message"])
        return "refuse"

    print("\n[검증 통과!] 로봇: %s" % plan["message"])
    by_id = {o["id"]: o for o in objects}
    steps = plan["steps"]
    for i, st in enumerate(steps):
        o = by_id[st["object_id"]]
        print("  Step %d/%d: id=%d %s(%s) (%.0f, %.0f) -> %s"
              % (i + 1, len(steps), o["id"], o["cls"], o.get("label_ko", ""),
                 o["x"], o["y"], st["box"]))

    if is_any_mock or not execute:
        _trace(t0, "DRY_RUN_DONE", steps=len(steps))
        print("\n[DRY-RUN 모드] 모터는 움직이지 않았습니다. (실제 구동: --execute 또는 대화창에서 `/exec on`)")
        return "ok"

    max_attempts = max(1, 1 + int(retries))
    time_limit_s = 170.0  # 경진대회 명령당 3분(180초) 제한 안전 마진
    t_start = time.time()
    box_ko_map = {"left": "왼쪽 박스", "right": "오른쪽 박스"}
    print("\n[실제 로봇 구동 시작] 총 %d단계 (실패 시 단계별 최대 %d회 시도, 제한시간 %.0f초)"
          % (len(steps), max_attempts, time_limit_s))
    completed_records = []
    fail_count = 0
    execution_error = None
    for i, st in enumerate(steps):
        if time.time() - t_start > time_limit_s:
            _trace(t0, "TIMEOUT", step=i + 1)
            print("  [시간 제한] 3분 제한에 근접하여 안전하게 종료합니다.")
            fail_count += (len(steps) - i)
            break
        o = by_id[st["object_id"]]
        box = st["box"]
        cur_x, cur_y = o["x"], o["y"]
        step_ok = False
        for attempt in range(1, max_attempts + 1):
            if time.time() - t_start > time_limit_s:
                _trace(t0, "TIMEOUT", step=i + 1, attempt=attempt)
                print("  [시간 제한] 재시도 전 3분 제한에 근접하여 종료합니다.")
                break
            try_tag = "(시도 %d/%d)" % (attempt, max_attempts) if max_attempts > 1 else ""
            print("  -> [%d/%d] %s(%s) -> %s 이동 중... %s" % (
                i + 1, len(steps), o["cls"], o.get("label_ko", ""), box, try_tag
            ), flush=True)
            _trace(t0, "STEP_START", step=i + 1, attempt=attempt, cls=o["cls"], box=box)
            try:
                res = _http_json(
                    "%s/execute_step" % jetson_url.rstrip("/"),
                    method="POST",
                    payload={
                        "cls": o["cls"],
                        "real_cls": o.get("real_cls"),
                        "id": o.get("id"),   # (12/5 ID 완전 도입) Jetson 이 재관측에서 같은 번호 물체를 찾음
                        "x": cur_x,
                        "y": cur_y,
                        "box": box,
                        "reobserve": True,
                        "z_offset": -2.0 if attempt > 1 else 0.0,
                        "match_radius": 260.0,
                    },
                    timeout=90,
                )
            except (RuntimeError, OSError, ValueError) as exc:
                execution_error = str(exc)
                _trace(t0, "STEP_UNCONFIRMED", step=i + 1, attempt=attempt, reason=execution_error)
                print("  [실행 중단] Jetson 응답을 확인할 수 없습니다: %s" % execution_error)
                break
            if res.get("matched_xy"):
                cur_x, cur_y = res["matched_xy"]
            if res.get("ok"):
                _trace(t0, "STEP_OK", step=i + 1, attempt=attempt, cls=o["cls"], box=box, note=res.get("note"))
                print("  [확인: 잡음/놓임] %s" % res.get("note"))
                step_ok = True
                cond = ("(%s)" % o["condition_ko"]) if o.get("condition_ko") else ""
                completed_records.append("%s%s → %s" % (
                    o.get("label_ko") or o["cls"], cond, box_ko_map.get(box, box)
                ))
                break
            reason = res.get("note") or res.get("error") or "실패"
            if attempt < max_attempts:
                _trace(t0, "STEP_RETRY", step=i + 1, attempt=attempt, reason=reason)
                print("  [복구 재시도 %d/%d] 실패(%s) -> 관측 자세에서 매트 전체 재탐색 후 다시 잡습니다!"
                      % (attempt, retries, reason), flush=True)
            else:
                _trace(t0, "STEP_FAIL", step=i + 1, attempt=attempt, reason=reason)
                print("  [건너뜀] %d단계 %d회 모두 실패(%s) -> 중단하지 않고 다음 단계를 진행합니다."
                      % (i + 1, max_attempts, reason), flush=True)
        if not step_ok:
            fail_count += 1
        if execution_error is not None:
            break

    elapsed = time.time() - t_start
    # R5 채점 항목(5점): 끝나면 무엇을 어디에 옮겼는지 화면에 한 문장으로 출력
    if execution_error is not None:
        summary_line = ("확인된 이동은 " + ", ".join(completed_records) + "이며, 이후 결과는 확인하지 못했습니다."
                        if completed_records else "확인된 이동 결과가 없습니다.")
    elif completed_records:
        summary_line = "이동을 완료했습니다 (" + ", ".join(completed_records) + ")."
    else:
        summary_line = "옮긴 물체가 없습니다."
    _trace(t0, "DONE", ok=len(completed_records), total=len(steps), elapsed_s=round(elapsed, 2), summary=summary_line)
    print("\n" + "=" * 64)
    print("[결과 보고] %s (성공 %d/%d, 소요 %.1f초)" % (summary_line, len(completed_records), len(steps), elapsed))
    print("=" * 64)
    if fail_count == 0:
        return "ok"
    return "partial" if len(completed_records) > 0 else "exec_fail"


def main():
    load_env()
    default_jetson = os.environ.get("JETSON_URL", "http://192.168.0.20:5001")

    ap = argparse.ArgumentParser(description="DOFBOT L3~L5 Laptop Command Console")
    ap.add_argument("--jetson", default=default_jetson, help="Jetson 에이전트 주소 (기본: %s)" % default_jetson)
    ap.add_argument("--execute", action="store_true", help="실제로 로봇 팔 모터를 움직인다 (기본: 계획만 확인)")
    ap.add_argument("--mock", action="store_true", help="Jetson 연결 없이 가상 물체 6개로 계획기만 시험")
    ap.add_argument("--mock-defects", action="store_true", help="가상 불량 비타500(뚜껑없음/라벨없음/정상) 장면으로 L5 계획 시험")
    ap.add_argument("--mock-comp", action="store_true", help="경진대회 실전형 가상 장면(정상 3종 + 불량 3종 P1~P6)으로 R1~R6 시험")
    ap.add_argument("--mock-all", action="store_true", help="전 품목 가상 장면(정상품 6종 각 1개 + 불량품 5종 각 1개 = 총 11개)으로 시험")
    ap.add_argument("--inspect", action="store_true", help="명령어와 무관하게 항상 L5 물체 확대 외관 검사를 수행")
    ap.add_argument("--no-image", action="store_true", help="카메라 이미지를 빼고 장면 JSON 텍스트만 전송")
    ap.add_argument("--provider", choices=["auto", "gemini", "openai", "claude", "ollama", "local"], default=None,
                    help="사용할 AI 업체 (auto/gemini/openai/claude/ollama/local, 장애 시 자동 로컬 폴백)")
    ap.add_argument("--model", default=None, help="모델 이름 직접 지정 (생략 시 업체별 기본 모델)")
    ap.add_argument("--retries", type=int, default=2, help="파지 실패 시 자동 재시도 횟수 (기본: 2 -> 최대 3회 시도)")
    ap.add_argument("--check-models", action="store_true", help="현재 Gemini API 키로 사용 가능한 모델 목록 조회")
    ap.add_argument("--cmd", default=None, help="대화형 모드 대신 명령 한 문장만 실행하고 종료")
    args = ap.parse_args()

    if args.check_models:
        try:
            models = list_gemini_models()
            print("[사용 가능한 Gemini 모델 목록] (%d개):" % len(models))
            for m in models:
                print("  - " + m)
        except Exception as e:
            print("[오류] %s" % e)
            sys.exit(1)
        return

    use_image = not args.no_image
    execute = args.execute
    retries = max(0, int(args.retries))
    is_mock_mode = bool(args.mock or args.mock_defects or args.mock_comp or args.mock_all)

    if args.cmd:
        try:
            run_once(args.cmd, args.jetson, execute=execute, mock=args.mock,
                     mock_defects=args.mock_defects, mock_comp=args.mock_comp, mock_all=args.mock_all,
                     use_image=use_image, provider=args.provider, model=args.model,
                     retries=retries, force_inspect=args.inspect)
        except Exception as e:
            print("\n[오류] %s" % e)
            sys.exit(1)
        return

    print("=" * 64)
    print(" DOFBOT L3~L5 자연어 명령 콘솔 (노트북 -> VLM -> Jetson)")
    print(" - 대상 서버 : %s" % ("MOCK 가상 장면 모드" if is_mock_mode else args.jetson))
    print(" - 현재 모드 : %s" % ("EXECUTE (실제 모터 구동!)" if (execute and not is_mock_mode) else "DRY-RUN (안전 · 계획만 출력)"))
    print(" - 보조 명령 : /obs, /inspect (불량검사), /save_ref <cls> <id>, /exec on|off, /reset, /quit")
    print("=" * 64)

    pending_cmd = None
    while True:
        mode_tag = "EXEC" if (execute and not is_mock_mode) else ("MOCK" if is_mock_mode else "DRY")
        prompt_str = "\n[%s%s] 명령 입력> " % (mode_tag, "·답변대기" if pending_cmd else "")
        try:
            sys.stdout.write(prompt_str)
            sys.stdout.flush()
            raw = sys.stdin.buffer.readline()
            if not raw:
                raise EOFError
            try:
                line = raw.decode("utf-8").strip()
            except UnicodeDecodeError:
                try:
                    line = raw.decode("cp949").strip()
                except UnicodeDecodeError:
                    line = raw.decode("utf-8", errors="replace").strip()
            line = "".join(ch for ch in line if ch >= " " and ch != "\ufffd").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n종료합니다.")
            break

        if not line:
            continue
        if line in ("/quit", "/exit", "quit", "exit"):
            print("종료합니다.")
            break
        if line == "/help":
            print("  /obs                : 현재 카메라 검출 장면만 출력")
            print("  /inspect            : 현재 화면 물체들의 확대 사진으로 L5 정밀 불량(뚜껑/라벨/찌그러짐) 판정")
            print("  /save_ref <cls> <id>: 현재 id번 물체 사진을 정상품 기준 사진으로 저장 (예: /save_ref bita500 0)")
            print("  /exec on | off      : 실제 모터 구동 켜기 / 끄기(DRY-RUN)")
            print("  /retries N          : 파지 실패 시 자동 재시도 횟수 변경 (현재 %d회)" % retries)
            print("  /reset              : Jetson 놓기 슬롯 번호(left/right) 0으로 초기화")
            print("  /cancel             : 되묻기(clarify) 대기 취소")
            print("  /quit               : 프로그램 종료")
            continue
        if line == "/inspect":
            if is_mock_mode:
                objs, _ = fetch_scene(args.jetson, mock=args.mock, mock_defects=args.mock_defects,
                                      mock_comp=args.mock_comp, mock_all=args.mock_all)
                print_scene(objs, is_mock=True)
            else:
                try:
                    objs, _ = fetch_scene(args.jetson, move_look=False, use_image=True)
                    if not objs:
                        print("  (검사할 물체가 없습니다)")
                        continue
                    print("  [L5 외관 검사 중...] %d개 물체 확대(Crop) 사진 판정 요청..." % len(objs), flush=True)
                    inspect_scene_objects(objs, provider=args.provider, model=args.model)
                    print_scene(objs, is_mock=False)
                    for o in objs:
                        if o.get("inspected"):
                            print("    * id=%d [%s -> 실제 %s]: %s | 근거: %s"
                                  % (o["id"], o["cls"], o.get("real_cls"), o.get("condition_ko"), o.get("inspect_reason")))
                except Exception as e:
                    print("[오류] %s" % e)
            continue
        if line.startswith("/save_ref"):
            parts = line.split()
            if len(parts) != 3 or parts[1] not in REAL_CLS_ENUM or not parts[2].isdigit():
                print("사용법: /save_ref <클래스> <id>   (허용 클래스: %s)" % ", ".join(REAL_CLS_ENUM))
                print("  예시: /save_ref bita500 0")
                continue
            if is_mock_mode:
                print("--mock 모드에서는 기준 사진을 저장할 수 없습니다.")
                continue
            try:
                objs, _ = fetch_scene(args.jetson, move_look=False, use_image=True)
                by_id = {o["id"]: o for o in objs}
                oid = int(parts[2])
                if oid not in by_id or not by_id[oid].get("crop_b64"):
                    print("id=%d 물체를 찾을 수 없거나 확대 사진이 없습니다. 먼저 /obs 로 id를 확인하세요." % oid)
                    continue
                saved = save_reference_crop(parts[1], by_id[oid]["crop_b64"])
                print("[저장 완료] %s 정상 기준 사진 저장됨 -> %s" % (parts[1], saved))
            except Exception as e:
                print("[오류] %s" % e)
            continue
        if line.startswith("/retries"):
            parts = line.split()
            if len(parts) == 2 and parts[1].isdigit():
                retries = int(parts[1])
                print("자동 재시도 횟수 변경 -> %d회 (단계당 최대 %d회 시도)" % (retries, retries + 1))
            else:
                print("사용법: /retries 2  (현재: %d회 재시도)" % retries)
            continue
        if line == "/cancel" or (pending_cmd and line.lower() in ("아니", "아니요", "아니오", "취소", "그만", "안해", "안 해", "no", "cancel")):
            pending_cmd = None
            print("이전 되묻기 대기를 취소했습니다.")
            continue
        if line == "/obs":
            try:
                objs, _ = fetch_scene(args.jetson, mock=args.mock, mock_defects=args.mock_defects,
                                      mock_comp=args.mock_comp, mock_all=args.mock_all, move_look=False, use_image=False)
                print_scene(objs, is_mock=is_mock_mode)
            except Exception as e:
                print("[오류] %s" % e)
            continue
        if line.startswith("/exec"):
            parts = line.split()
            if len(parts) == 2 and parts[1] in ("on", "off"):
                if is_mock_mode and parts[1] == "on":
                    print("--mock 모드에서는 실제 모터를 움직일 수 없습니다. --mock 없이 실행하세요.")
                else:
                    execute = (parts[1] == "on")
                    print("모드 변경 -> %s" % ("EXECUTE (실제 모터 구동)" if execute else "DRY-RUN (계획만 출력)"))
            else:
                print("사용법: /exec on  또는  /exec off")
            continue
        if line == "/reset":
            if is_mock_mode:
                print("[MOCK] 슬롯 초기화 생략")
            else:
                try:
                    res = _http_json("%s/reset_slots" % args.jetson.rstrip("/"), method="POST", payload={})
                    print("슬롯 카운터 초기화 완료:", res.get("slot_counts"))
                except Exception as e:
                    print("[오류] %s" % e)
            continue

        if pending_cmd:
            # 이전 되묻기 답변이 아니라 완전히 새로운 전체 명령(길이 15자 이상 + 박스 + 동작어)을 입력하면 이전 대기 자동 해제
            _has_box = any(w in line for w in ("왼쪽", "좌측", "오른쪽", "우측"))
            _has_act = any(w in line for w in ("옮겨", "넣어", "버려", "정리", "치워", "놓아", "놔"))
            if len(line) >= 15 and _has_box and _has_act:
                print("  [안내] 새 명령으로 인식해 이전 되묻기 대기를 초기화합니다.")
                pending_cmd = None

        full_cmd = line if not pending_cmd else ("%s (추가 지정: %s)" % (pending_cmd, line))
        try:
            result = run_once(
                full_cmd, args.jetson, execute=execute, mock=args.mock,
                mock_defects=args.mock_defects, mock_comp=args.mock_comp, mock_all=args.mock_all,
                use_image=use_image, provider=args.provider, model=args.model,
                retries=retries, force_inspect=args.inspect
            )
            if result == "clarify":
                pending_cmd = full_cmd
            else:
                pending_cmd = None
        except Exception as e:
            pending_cmd = None
            print("\n[오류] %s" % e)


if __name__ == "__main__":
    main()
