# -*- coding: utf-8 -*-
"""집기 진단 기록(logs/pick_diag_*.jsonl) 요약 (2026-12-03). 로봇을 움직이지 않는다. PC·Jetson 어디서나.

    python3 diag_summary.py                    # 오늘 기록
    python3 diag_summary.py logs/pick_diag_20261203.jsonl
    python3 diag_summary.py --all              # logs/ 의 모든 기록

실패를 세 가지로 나눈다 (sort_l2.diag_log 가 남긴 그리퍼 각도 기준):
    못 잡음   : 쥔 직후(g_close)부터 거의 끝까지 닫힘 -> 손가락이 물체를 비껴감 (위치 오차 의심)
    빠짐      : 쥔 직후엔 물체가 있었는데(g_close 가 닫는 값보다 작음) 들어 올린 뒤(g_after) 끝까지 닫힘
    이동 실패 : IK·자세 문제로 집기 동작 자체를 못 함
"""
import argparse
import datetime
import glob
import io
import json
import os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
HELD_GAP = 4      # g_close 가 닫는 값보다 이만큼 이상 작으면 "쥔 직후엔 물체가 있었음"


def kind(r):
    if r.get("ok"):
        return "성공"
    if r.get("note") == "집기 이동 실패":
        return "이동 실패"
    gc, grip = r.get("g_close"), r.get("grip")
    if gc is not None and grip is not None and gc < grip - HELD_GAP:
        return "빠짐"
    return "못 잡음"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    if a.files:
        files = a.files
    elif a.all:
        files = sorted(glob.glob(os.path.join(HERE, "logs", "pick_diag_*.jsonl")))
    else:
        files = [os.path.join(HERE, "logs", "pick_diag_%s.jsonl" % datetime.date.today().strftime("%Y%m%d"))]
    recs = []
    for f in files:
        if not os.path.exists(f):
            print("없음:", f)
            continue
        with io.open(f, encoding="utf-8") as fh:
            recs += [json.loads(l) for l in fh if l.strip()]
    if not recs:
        print("기록 없음")
        return
    by = defaultdict(list)
    for r in recs:
        by[r.get("eff") or r.get("cls")].append(r)
    kinds = ("성공", "못 잡음", "빠짐", "이동 실패")
    print("물체별 집기 결과 (%d회, 파일 %d개)" % (len(recs), len(files)))
    print("  %-10s %s" % ("물체", "  ".join("%-6s" % k for k in kinds)))
    for c in sorted(by):
        n = [sum(1 for r in by[c] if kind(r) == k) for k in kinds]
        print("  %-10s %s" % (c, "  ".join("%-6d" % v for v in n)))
    print("\n실패 상세 (위치·그리퍼: 쥔 직후 / 수직 상승 뒤 / 들어 올린 뒤, 닫는 값)")
    for r in recs:
        k = kind(r)
        if k == "성공":
            continue
        print("  %s %-9s %-6s (%5.0f, %5.0f) z=%-3s 손목=%-5s 기울기=%-4s 그리퍼 %s/%s/%s 닫는값 %s %s" % (
            r.get("t", ""), r.get("eff") or r.get("cls"), k, r.get("x") or 0, r.get("y") or 0, r.get("z"),
            r.get("roll"), r.get("pitch"), r.get("g_close"), r.get("g_lift_v", "-"), r.get("g_after"), r.get("grip"),
            ("사진 " + r["photo"]) if r.get("photo") else ""))


if __name__ == "__main__":
    main()
