#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""실물 구동 로그(logs/trace.jsonl, logs/l3_calls.jsonl, sort_*.csv)를 읽어
경진대회·발표용 실물 성공률 표(Markdown + 콘솔 표)로 요약해 주는 스크립트.

사용 예:
    python summarize_runs.py                          # 기본 logs/ 폴더 요약
    python summarize_runs.py --csv sort_20261201.csv  # Jetson CSV 파지 로그까지 함께 요약
    python summarize_runs.py --out logs/summary.md    # Markdown 파일로 저장
"""
import argparse
import csv
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _read_jsonl(path):
    rows = []
    if not path or not os.path.isfile(path):
        return rows
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s:
                continue
            try:
                rows.append(json.loads(s))
            except Exception:
                pass
    return rows


def summarize_trace(trace_rows):
    """logs/trace.jsonl 을 명령(세션) 단위로 묶어 실물 실행 통계를 계산한다."""
    sessions = []
    cur = None
    for r in trace_rows:
        st = r.get("state")
        if st == "OBSERVE":
            if cur is not None:
                sessions.append(cur)
            cur = {
                "ts": r.get("ts", ""),
                "command": r.get("command", ""),
                "mock": bool(r.get("mock")),
                "status": "unknown",
                "plan_latency_s": None,
                "replanned": False,
                "retries": 0,
                "step_ok": 0,
                "step_fail": 0,
                "step_total": 0,
                "elapsed_s": None,
                "summary": "",
            }
        if cur is None:
            continue
        if st in ("PLAN", "REPLAN"):
            cur["status"] = r.get("status") or cur["status"]
            cur["plan_latency_s"] = r.get("latency_s")
            cur["step_total"] = int(r.get("steps") or 0)
            if st == "REPLAN":
                cur["replanned"] = True
        elif st == "STEP_OK":
            cur["step_ok"] += 1
        elif st == "STEP_RETRY":
            cur["retries"] += 1
        elif st == "STEP_FAIL":
            cur["step_fail"] += 1
        elif st == "DONE":
            cur["elapsed_s"] = r.get("elapsed_s")
            cur["summary"] = r.get("summary", "")
            if r.get("total") is not None:
                cur["step_total"] = int(r["total"])
            if r.get("ok") is not None:
                cur["step_ok"] = int(r["ok"])
        elif st == "DRY_RUN_DONE":
            cur["mock"] = True
    if cur is not None:
        sessions.append(cur)
    return sessions


def summarize_csv(csv_paths):
    """Jetson sort_*.csv (또는 jetson_agent 실행 CSV)에서 물체별 파지 성공률을 집계한다."""
    stats = {}
    for p in csv_paths:
        if not os.path.isfile(p):
            continue
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            reader = csv.DictReader(f)
            for row in reader:
                cls = (row.get("cls") or row.get("class") or "unknown").strip()
                ok_raw = str(row.get("ok") or row.get("success") or "").strip().lower()
                is_ok = ok_raw in ("1", "true", "ok", "yes", "y")
                s = stats.setdefault(cls, {"ok": 0, "total": 0})
                s["total"] += 1
                if is_ok:
                    s["ok"] += 1
    return stats


def build_markdown(sessions, calls, csv_stats):
    lines = ["# DOFBOT VLA 실물 실행 결과 요약", ""]

    real_exec = [s for s in sessions if not s["mock"] and s["elapsed_s"] is not None]
    dry_runs = [s for s in sessions if s["mock"] or s["elapsed_s"] is None]

    lines.append("## 1. 실물 구동(Execute) 명령 요약")
    if real_exec:
        full_ok = sum(1 for s in real_exec if s["step_total"] > 0 and s["step_ok"] == s["step_total"])
        total_steps = sum(s["step_total"] for s in real_exec)
        ok_steps = sum(s["step_ok"] for s in real_exec)
        total_retries = sum(s["retries"] for s in real_exec)
        avg_elapsed = sum(float(s["elapsed_s"]) for s in real_exec) / float(len(real_exec))

        lines.append("")
        lines.append("| 지표 | 결과 |")
        lines.append("|---|---|")
        lines.append("| 실물 실행 명령 수 | %d회 |" % len(real_exec))
        lines.append("| 명령 완전 성공률 | %d / %d (%.1f%%) |" % (full_ok, len(real_exec), 100.0 * full_ok / len(real_exec)))
        lines.append("| 단계(스텝) 성공률 | %d / %d (%.1f%%) |" % (ok_steps, total_steps, (100.0 * ok_steps / total_steps) if total_steps else 0.0))
        lines.append("| L5 복구 재시도(STEP_RETRY) | 총 %d회 |" % total_retries)
        lines.append("| 명령당 평균 소요 시간 | %.1f초 (3분 제한 대비 %.1f%%) |" % (avg_elapsed, 100.0 * avg_elapsed / 180.0))
        lines.append("")
        lines.append("### 명령별 상세 내역")
        lines.append("| 시각 | 명령 | 성공/전체 | 재시도 | 소요(초) | 결과 보고 |")
        lines.append("|---|---|---:|---:|---:|---|")
        for s in real_exec:
            lines.append("| %s | %s | %d/%d | %d | %.1f | %s |" % (
                s["ts"], s["command"].replace("|", "/"), s["step_ok"], s["step_total"],
                s["retries"], float(s["elapsed_s"]), (s["summary"] or "-").replace("|", "/"),
            ))
    else:
        lines.append("- 아직 실물 구동(`--execute`) 완료 로그가 없습니다. (모의/계획 로그: %d건)" % len(dry_runs))

    lines.append("")
    lines.append("## 2. VLM 계획기 호출 통계 (`logs/l3_calls.jsonl`)")
    if calls:
        n = len(calls)
        ok_plan = sum(1 for c in calls if not c.get("errors"))
        retried = sum(1 for c in calls if c.get("retried"))
        fallback = sum(1 for c in calls if (c.get("meta") or {}).get("fallback_from"))
        lats = [float((c.get("meta") or {}).get("latency_s") or 0.0) for c in calls]
        avg_lat = sum(lats) / float(n)
        lines.append("")
        lines.append("| 지표 | 결과 |")
        lines.append("|---|---|")
        lines.append("| 총 호출 횟수 | %d회 |" % n)
        lines.append("| 스키마·의미 검증 통과율 | %d / %d (%.1f%%) |" % (ok_plan, n, 100.0 * ok_plan / n))
        lines.append("| 1회 자동 재계획(REPLAN) | %d회 |" % retried)
        lines.append("| 로컬 자동 폴백 전환 | %d회 |" % fallback)
        lines.append("| 평균 계획 응답 시간 | %.2f초 |" % avg_lat)
    else:
        lines.append("- `logs/l3_calls.jsonl` 기록이 없습니다.")

    if csv_stats:
        lines.append("")
        lines.append("## 3. 물체별 실물 파지 성공률 (CSV 로그 기준)")
        lines.append("")
        lines.append("| 물체 클래스 | 성공 / 시도 | 성공률 |")
        lines.append("|---|---:|---:|")
        tot_ok, tot_all = 0, 0
        for cls in sorted(csv_stats.keys()):
            st = csv_stats[cls]
            tot_ok += st["ok"]
            tot_all += st["total"]
            lines.append("| %s | %d / %d | %.1f%% |" % (
                cls, st["ok"], st["total"], 100.0 * st["ok"] / st["total"]
            ))
        lines.append("| **합계** | **%d / %d** | **%.1f%%** |" % (
            tot_ok, tot_all, (100.0 * tot_ok / tot_all) if tot_all else 0.0
        ))

    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description="DOFBOT VLA 실물 실행 성공률 표 요약기")
    ap.add_argument("--log-dir", default=os.path.join(HERE, "logs"), help="trace.jsonl / l3_calls.jsonl 폴더")
    ap.add_argument("--csv", nargs="*", default=None, help="Jetson sort_*.csv 파일 경로(선택)")
    ap.add_argument("--out", default=None, help="Markdown 파일로 저장할 경로 (예: logs/summary.md)")
    args = ap.parse_args()

    trace_rows = _read_jsonl(os.path.join(args.log_dir, "trace.jsonl"))
    call_rows = _read_jsonl(os.path.join(args.log_dir, "l3_calls.jsonl"))

    csv_paths = args.csv if args.csv else glob.glob(os.path.join(HERE, "sort_*.csv"))
    csv_stats = summarize_csv(csv_paths)

    sessions = summarize_trace(trace_rows)
    md = build_markdown(sessions, call_rows, csv_stats)
    print(md)

    if args.out:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir and not os.path.isdir(out_dir):
            os.makedirs(out_dir)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(md)
        print("[저장 완료] %s" % args.out)


if __name__ == "__main__":
    main()
