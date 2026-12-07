#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""2026 YU VLA 경진대회 R1~R6 자동 모의 채점기 (eval_commands.py).

MuJoCo나 Jetson 연결 없이, 실제 planner.make_plan() + validator.validate() 를
commands_test.json 전체(R1~R6)에 대해 자동으로 돌려 라운드별 정답률(%)과 응답 시간을 측정한다.

실행 예:
    python eval_commands.py                    # 전체 17문항 채점
    python eval_commands.py --level R5         # R5 불량 분류만 채점
    python eval_commands.py --limit 3          # 앞 3문항만 빠른 테스트
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from gemini_client import load_env
from laptop_cmd import MOCK_COMP_OBJECTS, MOCK_DEFECT_OBJECTS, MOCK_OBJECTS
from planner import make_plan

SCENES = {
    "normal6": MOCK_OBJECTS,
    "defects4": MOCK_DEFECT_OBJECTS,
    "comp6": MOCK_COMP_OBJECTS,
}


def grade_case(case, plan, errs, objects):
    """단일 문항 채점: (passed: bool, detail: str)."""
    if errs:
        return False, "검증 오류: " + "; ".join(errs)
    if not isinstance(plan, dict):
        return False, "plan이 dict가 아님"

    exp_status = case.get("expect_status", "ok")
    got_status = plan.get("status")
    steps = plan.get("steps") or []

    if got_status != exp_status:
        return False, "status 불일치 (기대=%s, 실제=%s)" % (exp_status, got_status)

    if exp_status in ("clarify", "refuse"):
        if steps:
            return False, "%s인데 steps가 비어있지 않음 (%d개)" % (exp_status, len(steps))
        return True, "%s 정확 (팔 동작 0회)" % exp_status

    by_id = {o["id"]: o for o in objects}

    if "expect_count" in case:
        got_counts = {}
        for st in steps:
            o = by_id.get(st["object_id"])
            if not o:
                return False, "없는 object_id=%s" % st["object_id"]
            cls = o.get("real_cls") or o["cls"]
            got_counts.setdefault(cls, {})
            got_counts[cls][st["box"]] = got_counts[cls].get(st["box"], 0) + 1
        if got_counts != case["expect_count"]:
            return False, "개수 불일치 (기대=%s, 실제=%s)" % (case["expect_count"], got_counts)
        return True, "개수 조건 일치 (%d단계)" % len(steps)

    exp_pairs = [(s["id"], s["box"]) for s in case.get("expect_steps", [])]
    got_pairs = [(st["object_id"], st["box"]) for st in steps]

    if case.get("ordered"):
        if got_pairs != exp_pairs:
            return False, "순서/대상 불일치 (기대=%s, 실제=%s)" % (exp_pairs, got_pairs)
        return True, "순서+대상 완벽 일치"

    if sorted(got_pairs) != sorted(exp_pairs):
        return False, "대상/박스 불일치 (기대=%s, 실제=%s)" % (exp_pairs, got_pairs)
    return True, "대상+박스 완벽 일치 (%d단계)" % len(steps)


def main():
    load_env()
    ap = argparse.ArgumentParser(description="2026 YU VLA R1~R6 Automated Grader")
    ap.add_argument("--file", default=os.path.join(HERE, "commands_test.json"), help="테스트 문항 JSON 경로")
    ap.add_argument("--level", default=None, help="특정 라운드만 실행 (예: R1, R2, R3, R4, R5, R6-2, R6-3)")
    ap.add_argument("--limit", type=int, default=0, help="앞 N개 문항만 실행 (0이면 전체)")
    ap.add_argument("--provider", default=None, help="VLM 공급자 지정 (기본: .env 자동)")
    ap.add_argument("--model", default=None, help="VLM 모델 지정")
    ap.add_argument("--delay", type=float, default=0.5, help="API 호출 간 대기 초 (기본: 0.5)")
    args = ap.parse_args()

    with open(args.file, "r", encoding="utf-8") as f:
        cases = json.load(f)

    if args.level:
        cases = [c for c in cases if c["level"].upper() == args.level.upper()]
    if args.limit > 0:
        cases = cases[: args.limit]
    if not cases:
        print("실행할 테스트 문항이 없습니다.")
        sys.exit(1)

    print("=" * 72)
    print(" 2026 YU VLA 자동 모의 채점 시작 (총 %d문항, MuJoCo/Jetson 불필요)" % len(cases))
    print("=" * 72)

    results = []
    by_level = {}
    t_all = time.time()

    for idx, case in enumerate(cases, 1):
        scene_name = case.get("scene", "normal6")
        objects = [dict(o) for o in SCENES[scene_name]]
        cid = case.get("id", "#%d" % idx)
        lvl = case["level"]
        cmd = case["command"]
        try:
            plan, errs, meta = make_plan(
                cmd, objects, image_b64=None, provider=args.provider, model=args.model
            )
            ok, detail = grade_case(case, plan, errs, objects)
            lat = meta.get("latency_s", 0.0)
            retried = bool(meta.get("retried"))
        except Exception as e:
            ok, detail, lat, retried = False, "예외 발생: %s" % e, 0.0, False
            plan = None

        tag = "PASS" if ok else "FAIL"
        print("[%2d/%2d] %-5s | %s | %5.2fs%s | %s" % (
            idx, len(cases), cid, tag, lat, "(REPLAN)" if retried else "", cmd
        ))
        if not ok:
            print("        -> %s" % detail)

        by_level.setdefault(lvl, []).append(ok)
        results.append({
            "id": cid, "level": lvl, "command": cmd, "passed": ok,
            "detail": detail, "latency_s": lat, "retried": retried, "plan": plan,
        })
        if args.delay > 0 and idx < len(cases):
            time.sleep(args.delay)

    total_ok = sum(1 for r in results if r["passed"])
    avg_lat = sum(r["latency_s"] for r in results) / float(len(results))

    print("\n" + "=" * 72)
    print(" 라운드별 채점 결과 요약 (총 소요 %.1f초, 평균 응답 %.2f초)" % (time.time() - t_all, avg_lat))
    print("-" * 72)
    for lvl in sorted(by_level.keys()):
        arr = by_level[lvl]
        n_ok = sum(1 for x in arr if x)
        print("  %-6s : %2d / %2d  (%5.1f%%)" % (lvl, n_ok, len(arr), 100.0 * n_ok / len(arr)))
    print("-" * 72)
    print("  전체   : %2d / %2d  (%5.1f%%)" % (total_ok, len(results), 100.0 * total_ok / len(results)))
    print("=" * 72)

    log_dir = os.path.join(HERE, "logs")
    if not os.path.isdir(log_dir):
        os.makedirs(log_dir)
    out_path = os.path.join(log_dir, "eval_report.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "total": len(results),
            "passed": total_ok,
            "accuracy_pct": round(100.0 * total_ok / len(results), 2),
            "avg_latency_s": round(avg_lat, 3),
            "results": results,
        }, f, ensure_ascii=False, indent=2)
    print("리포트 저장됨 -> %s" % out_path)


if __name__ == "__main__":
    main()
