#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""노트북(Windows PC)용 L3 자연어 명령 콘솔.

동작 흐름:
  1. Jetson 에이전트(:5001)에서 현재 검출된 물체 목록(objects)과 카메라 스냅샷을 받아옴 (또는 --mock 가짜 장면 사용)
  2. Gemini API 로 자연어 명령 -> 구조화 JSON 계획 생성 (planner.py)
  3. 실행 전 코드로 의미·도달 가능성 검증 (validator.py)
  4. 기본은 안전한 DRY-RUN(계획만 확인, 모터 정지). --execute 옵션(또는 대화창 /exec on)일 때만 Jetson 에 실행 지시!

사용 예시 (노트북 PowerShell):
  # 1) 로봇 연결 전 노트북에서 Gemini 계획/검증만 바로 테스트 (--mock)
  python z:\work\vla\ctrl\laptop_cmd.py --mock

  # 2) 실제 Jetson 카메라 장면으로 계획만 확인 (모터 안 움직임, 안전)
  python z:\work\vla\ctrl\laptop_cmd.py --jetson http://192.168.0.20:5001

  # 3) 실제 DOFBOT 로봇 팔 구동까지 실행 (--execute)
  python z:\work\vla\ctrl\laptop_cmd.py --jetson http://192.168.0.20:5001 --execute
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from gemini_client import list_gemini_models, load_env
from planner import make_plan

MOCK_OBJECTS = [
    {"id": 0, "cls": "AA", "label_ko": "건전지", "score": 0.94, "x": 185.0, "y": -35.0, "pos_hint": "오른쪽", "reachable": True, "unreachable_reason": None},
    {"id": 1, "cls": "AA", "label_ko": "건전지", "score": 0.91, "x": 210.0, "y": 55.0, "pos_hint": "왼쪽", "reachable": True, "unreachable_reason": None},
    {"id": 2, "cls": "ball", "label_ko": "공", "score": 0.96, "x": 224.0, "y": -28.0, "pos_hint": "오른쪽", "reachable": True, "unreachable_reason": None},
    {"id": 3, "cls": "bita500", "label_ko": "비타500", "score": 0.95, "x": 195.0, "y": 40.0, "pos_hint": "왼쪽", "reachable": True, "unreachable_reason": None},
    {"id": 4, "cls": "eraser", "label_ko": "지우개", "score": 0.89, "x": 175.0, "y": -5.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
    {"id": 5, "cls": "square", "label_ko": "큐브", "score": 0.93, "x": 235.0, "y": 15.0, "pos_hint": "가운데", "reachable": True, "unreachable_reason": None},
]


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
            "  -> 로봇 없이 Gemini 계획만 먼저 테스트하려면 `--mock` 옵션을 붙여 실행하세요."
            % (url, e.reason)
        )


def fetch_scene(jetson_url, mock=False, move_look=False, use_image=True):
    if mock:
        return [dict(o) for o in MOCK_OBJECTS], None
    q = "look=%d&image=%d" % (1 if move_look else 0, 1 if use_image else 0)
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
        print("  id=%-2d | %-9s (%s) | 신뢰도 %.2f | %s | %s"
              % (o["id"], o["cls"], o.get("label_ko", ""), o.get("score", 0.0), pos, status))


def run_once(command, jetson_url, execute=False, mock=False, use_image=True, provider=None, model=None):
    """명령 1회 처리. 되묻기(clarify) 상태면 'clarify'를 반환해 다음 입력과 이어 붙일 수 있게 한다."""
    objects, image_b64 = fetch_scene(
        jetson_url, mock=mock, move_look=(execute and not mock), use_image=use_image
    )
    print_scene(objects, is_mock=mock)

    print("\n[VLM 계획 생성 중...] 명령: %r" % command)
    plan, errs, meta = make_plan(command, objects, image_b64=image_b64, provider=provider, model=model)

    print("[응답 시간] %.2f초 (모델: %s, 입력토큰: %s, 출력토큰: %s%s)" % (
        meta.get("latency_s", 0.0),
        meta.get("model", ""),
        meta.get("prompt_tokens", "-"),
        meta.get("output_tokens", "-"),
        ", 1회 자동재시도됨" if meta.get("retried") else "",
    ))
    print("[생성된 JSON 계획]\n" + json.dumps(plan, ensure_ascii=False, indent=2))

    if errs:
        print("\n[검증 실패 - 모터로 전달하지 않고 차단됨]")
        for e in errs:
            print("  - " + e)
        return "error"

    status = plan["status"]
    if status == "clarify":
        print("\n[되묻기 (clarify)] 로봇: %s" % plan["message"])
        print("  (답변을 입력하시면 원래 명령과 합쳐서 다시 계획을 세웁니다)")
        return "clarify"

    if status == "refuse":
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

    if mock or not execute:
        print("\n[DRY-RUN 모드] 모터는 움직이지 않았습니다. (실제 구동: --execute 또는 대화창에서 `/exec on`)")
        return "ok"

    print("\n[실제 로봇 구동 시작] 총 %d단계" % len(steps))
    for i, st in enumerate(steps):
        o = by_id[st["object_id"]]
        box = st["box"]
        print("  -> [%d/%d] %s(%s) -> %s 이동 중..." % (
            i + 1, len(steps), o["cls"], o.get("label_ko", ""), box
        ), flush=True)
        res = _http_json(
            "%s/execute_step" % jetson_url.rstrip("/"),
            method="POST",
            payload={
                "cls": o["cls"],
                "x": o["x"],
                "y": o["y"],
                "box": box,
                "reobserve": True,
            },
            timeout=90,
        )
        if not res.get("ok"):
            print("  [중단] %d단계 실패: %s" % (i + 1, res.get("note") or res.get("error")))
            return "exec_fail"
        print("  [성공] %s" % res.get("note"))

    print("[전체 완료] 명령 수행이 끝났습니다!")
    return "ok"


def main():
    load_env()
    default_jetson = os.environ.get("JETSON_URL", "http://192.168.0.20:5001")

    ap = argparse.ArgumentParser(description="DOFBOT L3 Laptop Command Console (Gemini)")
    ap.add_argument("--jetson", default=default_jetson, help="Jetson 에이전트 주소 (기본: %s)" % default_jetson)
    ap.add_argument("--execute", action="store_true", help="실제로 로봇 팔 모터를 움직인다 (기본: 계획만 확인)")
    ap.add_argument("--mock", action="store_true", help="Jetson 연결 없이 가상 물체 6개로 Gemini 계획기만 시험")
    ap.add_argument("--no-image", action="store_true", help="카메라 이미지를 빼고 장면 JSON 텍스트만 전송")
    ap.add_argument("--provider", choices=["auto", "gemini", "openai", "claude"], default=None,
                    help="사용할 AI 업체 (기본: .env 에 키가 입력된 업체 자동 감지)")
    ap.add_argument("--model", default=None, help="모델 이름 직접 지정 (생략 시 업체별 기본 모델)")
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

    if args.cmd:
        try:
            run_once(args.cmd, args.jetson, execute=execute, mock=args.mock,
                     use_image=use_image, provider=args.provider, model=args.model)
        except Exception as e:
            print("\n[오류] %s" % e)
            sys.exit(1)
        return

    print("=" * 64)
    print(" DOFBOT L3 자연어 명령 콘솔 (노트북 -> Gemini -> Jetson)")
    print(" - 대상 서버 : %s" % ("MOCK 가상 장면 모드" if args.mock else args.jetson))
    print(" - 현재 모드 : %s" % ("EXECUTE (실제 모터 구동!)" if (execute and not args.mock) else "DRY-RUN (안전 · 계획만 출력)"))
    print(" - 보조 명령 : /obs (장면 보기), /exec on|off (모터 구동 전환), /reset (슬롯 초기화), /quit (종료)")
    print("=" * 64)

    pending_cmd = None
    while True:
        mode_tag = "EXEC" if (execute and not args.mock) else ("MOCK" if args.mock else "DRY")
        prompt_str = "\n[%s%s] 명령 입력> " % (mode_tag, "·답변대기" if pending_cmd else "")
        try:
            line = input(prompt_str).strip()
        except (EOFError, KeyboardInterrupt):
            print("\n종료합니다.")
            break

        if not line:
            continue
        if line in ("/quit", "/exit", "quit", "exit"):
            print("종료합니다.")
            break
        if line == "/help":
            print("  /obs        : 현재 카메라 검출 장면만 출력")
            print("  /exec on    : 실제 모터 구동 활성화")
            print("  /exec off   : 모터 구동 끄기 (DRY-RUN 전환)")
            print("  /reset      : Jetson 놓기 슬롯 번호(left/center/right) 0으로 초기화")
            print("  /cancel     : 되묻기(clarify) 대기 취소")
            print("  /quit       : 프로그램 종료")
            continue
        if line == "/cancel":
            pending_cmd = None
            print("이전 되묻기 대기를 취소했습니다.")
            continue
        if line == "/obs":
            try:
                objs, _ = fetch_scene(args.jetson, mock=args.mock, move_look=False, use_image=False)
                print_scene(objs, is_mock=args.mock)
            except Exception as e:
                print("[오류] %s" % e)
            continue
        if line.startswith("/exec"):
            parts = line.split()
            if len(parts) == 2 and parts[1] in ("on", "off"):
                if args.mock and parts[1] == "on":
                    print("--mock 모드에서는 실제 모터를 움직일 수 없습니다. --mock 없이 실행하세요.")
                else:
                    execute = (parts[1] == "on")
                    print("모드 변경 -> %s" % ("EXECUTE (실제 모터 구동)" if execute else "DRY-RUN (계획만 출력)"))
            else:
                print("사용법: /exec on  또는  /exec off")
            continue
        if line == "/reset":
            if args.mock:
                print("[MOCK] 슬롯 초기화 생략")
            else:
                try:
                    res = _http_json("%s/reset_slots" % args.jetson.rstrip("/"), method="POST", payload={})
                    print("슬롯 카운터 초기화 완료:", res.get("slot_counts"))
                except Exception as e:
                    print("[오류] %s" % e)
            continue

        full_cmd = line if not pending_cmd else ("%s (추가 지정: %s)" % (pending_cmd, line))
        try:
            result = run_once(
                full_cmd, args.jetson, execute=execute, mock=args.mock,
                use_image=use_image, provider=args.provider, model=args.model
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
