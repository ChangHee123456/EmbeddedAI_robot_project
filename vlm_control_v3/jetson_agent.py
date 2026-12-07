#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Jetson Nano 로봇 제어 에이전트 HTTP 서버 (Python 3.6 호환).

역할:
- Jetson은 '눈(검출 + 중복박스 병합 + Crop 추출 + 좌표 변환)'과 '팔(IK + 서보 제어 + 안전 계층)'만 담당한다.
- 노트북(두뇌)이 HTTP로 현재 장면을 조회(/observe)하고, 검증된 단일 스텝 실행(/execute_step)을 요청한다.

실행 방법 (Jetson SSH 터미널):
    cd ~/work/vla/ctrl
    python3 jetson_agent.py --port 5001
"""
import argparse
import base64
import csv
import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import os
from socketserver import ThreadingMixIn
import threading
import time
from urllib.parse import parse_qs, urlparse

import dofbot_arm as arm
import detect_bridge
from domain_config import LABEL_KO
import sort_l2

HERE = os.path.dirname(os.path.abspath(__file__))

# 경진대회 규정: 좌·우 2개 박스만 사용 (로봇 뒤에서 볼 때 기준)
DROP_ZONES = {
    "left": list(sort_l2.DROP["left"]),
    "right": list(sort_l2.DROP["right"]),
}

SLOT_COUNTS = {"left": 0, "right": 0}
MAX_MATCH_DIST_MM = 260.0   # R6-1 복구 시험 대응: 심판이 다른 칸(P1~P6)으로 물체를 옮겨도 매트 전체에서 다시 찾음
MIN_OBS_SCORE = 0.40
MIN_OBS_SCORE_CLS = {"eraser": 0.40}


def _obs_ok(o):
    return o.get("score", 0.0) >= MIN_OBS_SCORE_CLS.get(o.get("cls"), MIN_OBS_SCORE)
TOP_CHECK = True            # 2026-12-03: 위가 잘린 병은 손목을 올려 뚜껑을 보고 판정 (끄려면 False, 또는 /observe?topcheck=0)
TOP_BOTTLE_ASPECT = 1.3     # 손목 올림 화면 박스가 높이 >= 폭 x 이 값이면 병 (12/3 실측: 병 480x173, 480x226)
TOP_MATCH_PX = 140.0       # 두 화면에서 같은 병으로 보는 박스 좌우 중심 차이 (sort_l2.verify_clipped_class 와 같은 값)
# 2026-12-04 옆 시선: 관측 화면 좌우 끝(P4, P6 쪽)에 걸리거나 밖에 있는 물체는 밑판만 돌려 다시 본다.
# 밑판만 돌리면 카메라-바닥 관계가 그대로 돌아가므로 관측 H 결과를 같은 각도만큼 돌리면 된다 (12/4 실측: 큐브 1 mm 일치).
SIDE_SCAN = True            # /observe 에서 좌우 옆 시선도 본다 (끄려면 False, 또는 /observe?side=0)
SIDE_DEG = 17               # 옆 시선 밑판 회전 각도 (+ = 로봇 왼쪽)
SIDE_EDGE_PX = 4            # 박스가 화면 좌우 끝에서 이 안쪽이면 '끝에 걸림'
EDGE_PAIR_MM = 60.0         # (12/7) 관측 화면 끝(잘린) 물체와 옆 시선 물체를 종류와 상관없이 같은 물체로 보는 거리 (잘리면 좌표도 밀림)
_EDGE_REPLACED = []         # (12/7) 이번 관측에서 옆 시선으로 바꾼 관측 화면 끝 상자들 -> 그 잘린 상자는 관측 자세 표에 안 넣음
EDGE_CLIP_PX = 4            # (12/7) 관측 화면 좌우 끝에서 이 안쪽에 닿은 상자 = 잘림 (기록에 edge_clip 표시)
SIDE_SAME_MM = 25.0        # 두 시선의 물체가 이 거리 안이면 같은 물체 (병 지름 42 -> 나란한 병은 42 이상 떨어짐)
SIDE_REOBS_DEG = 10.0       # 재관측 때 목표가 이 각도보다 옆이면 그쪽 옆 시선도 본다
SIDE_ROT_CORR = float(os.environ.get("SIDE_ROT_CORR", "0"))  # 2026-12-04: 옆 시선 좌표를 이만큼 덜 돌림. 실물 P1/P3 밀림이 5~12mm 로 방향이 매번 달라 근거 부족 -> 0 (끔)
# 2026-12-04 병 판정 (v4.3 실측: 뚜껑 없음 = 관측 bita500 / 손목올림 defective, 라벨 손상 = 관측 defective / 앞줄 손목올림 bita500)
TOP_COMBINE = "or"          # "or" = 두 화면 중 하나라도 defective 면 불량, "high" = 예전처럼 손목 올림 화면으로 덮어쓰기
JUDGE_MEMORY_MM = 30.0      # /observe 판정을 위치로 기억해 두고, 잡기 직전 재관측에서 이 거리 안 물체에 다시 씌운다
_JUDGED = []                # [{x, y, cls, real_cls, score}] — 마지막 /observe 의 뚜껑 확인 판정
_ARM_LOCK = threading.Lock()

# (2026-12-05, 비전) 물체 번호 출석부. 켜면 /observe 의 id 가 '가까운 순서' 대신 위치로 고정된 번호가 된다.
# 설계: docs/object_id_plan.md 0절
ID_REGISTRY = True
# (2026-12-05) ID 완전 도입 스위치 (ID_REGISTRY 가 켜져 있을 때만 의미 있음).
#   True : /observe 의 cls 를 번호별 판정 기록(최근 10표 다수결, 병은 화면끼리 OR)으로 내보내고,
#          /execute_step 은 요청의 id 로 재관측 목록에서 같은 번호 물체를 찾는다 (못 찾으면 예전 방식: 클래스 + 위치)
#   False: 번호만 고정, 판정(cls·OR·판정 기억 _JUDGED)과 집기 찾기는 예전 방식
ID_JUDGE = True
# (12/5 저녁) 판정 방식 (ID_JUDGE=True 일 때). "hybrid" = 이번 관측(3프레임 점수 투표)이 분명하면 그대로, 애매하면 최근 관측 5번 기록,
#   병 뚜껑은 가장 최근 손목 올림(0.8 이상)과 OR. "vote" = 예전 긴 기억 다수결(최근 10표). 검토: docs/20261205_id_judge_review.md
ID_JUDGE_MODE = "hybrid"
JUDGE_LOG = True            # (12/5 저녁) 관측마다 번호별 판정을 logs/judge_YYYYMMDD.jsonl 에 남김 (방식 비교·기준값 조정용)
# (12/7) 집기 직전 재관측에서 요청 번호가 안 보이면, 이번에 새로 생긴 번호 중 종류가 맞는 물체가 옛 번호를 이어받음
#   (계획 뒤 사람이 물체를 25mm 넘게 옮긴 경우). 옛 번호의 판정 기록(뚜껑 없는 병의 손목 올림 판정 등)이 따라감.
ID_HANDOVER = True
ID_TEMP_BASE = 100          # 좌표가 없는 물체(위아래 모두 잘림 등)에 주는 임시 번호 시작값 (출석부 번호와 겹치지 않게)
try:
    import object_registry
    _REG = object_registry.ObjectRegistry()
    object_registry.JUDGE_MODE = ID_JUDGE_MODE
except Exception as _e:     # 모듈이 없거나 오류면 예전 번호 방식
    print("[ID] object_registry 불러오기 실패 -> 예전 번호 방식:", _e)
    _REG = None
ID_VIEW_MARGIN_PX = 40      # (12/5) 시야 판정: 화면 끝에서 이 안쪽만 '보이는 범위' (끝에 걸린 물체는 안 보여도 잡음으로 안 지움)
_SIDE_FRAMES = {}           # 옆 시선별 프레임 여러 장 (로봇 좌표로 돌린 것). ID_REGISTRY 일 때만 _side_scan 이 채움
HOME_POSE = [72, 89, 90, 91, 81]   # 웹 UI '기본 자세' (DOFBOT 전원 켤 때 자세, 서보 1~5)
_POSE_KNOWN = [False]              # 이 프로세스가 전체 자세(서보 1~5)를 한 번이라도 보냈는지 -> _last 를 믿을 수 있음


def _pos_hint(y):
    if y is None:
        return "미상"
    if y > 25.0:
        return "왼쪽"
    if y < -25.0:
        return "오른쪽"
    return "가운데"


def _check_reachability(o):
    """sort_l2.plan() 과 동일한 기준으로 파지 가능 여부를 판정한다."""
    if o.get("skip") or o.get("x") is None or o.get("y") is None:
        return False, o.get("skip") or "좌표 계산 불가(화면 잘림)"
    min_sc = getattr(sort_l2, "MIN_SCORE_CLS", {}).get(o["cls"], sort_l2.MIN_SCORE)
    if o["score"] < min_sc:
        return False, "신뢰도 낮음(%.2f < %.2f)" % (o["score"], min_sc)
    if o["x"] > sort_l2.MAX_X:
        return False, "너무 멂(x=%.0fmm > %.0fmm)" % (o["x"], sort_l2.MAX_X)
    z, _, _ = sort_l2.grasp_of(o)
    for zz in (z, z + sort_l2.LIFT):
        p, err = arm.plan_xyz(o["x"], o["y"], zz)
        if p is None:
            return False, "팔이 닿지 않음(%s)" % err
    return True, None


def _box_iou(a, b):
    if not a or not b or len(a) != 4 or len(b) != 4:
        return 0.0
    ix = max(0.0, min(float(a[2]), float(b[2])) - max(float(a[0]), float(b[0])))
    iy = max(0.0, min(float(a[3]), float(b[3])) - max(float(a[1]), float(b[1])))
    inter = ix * iy
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, float(a[2]) - float(a[0])) * max(0.0, float(a[3]) - float(a[1]))
    area_b = max(0.0, float(b[2]) - float(b[0])) * max(0.0, float(b[3]) - float(b[1]))
    denom = area_a + area_b - inter
    return inter / denom if denom > 0.0 else 0.0


def _dedupe_overlapping_objects(raw_objs, iou_thres=0.45):
    """같은 물체 1개 위에 서로 다른 클래스(예: bita500 + defective) 박스가 겹쳐 잡힌 경우 1개로 합친다."""
    ordered = sorted(raw_objs, key=lambda o: -o.get("score", 0.0))
    kept = []
    for cand in ordered:
        cbox = cand.get("box")
        merged = False
        for prev in kept:
            if _box_iou(cbox, prev.get("box")) >= iou_thres:
                if prev["cls"] == "defective" and cand["cls"] != "defective":
                    prev["real_cls"] = cand["cls"]
                    if cand.get("x") is not None and cand.get("y") is not None:
                        prev["x"], prev["y"] = cand["x"], cand["y"]
                        prev["skip"] = cand.get("skip")
                elif cand["cls"] == "defective" and prev["cls"] != "defective":
                    prev["real_cls"] = prev["cls"]
                    prev["also_defective_score"] = cand.get("score")
                merged = True
                break
        if not merged:
            kept.append(cand)
    return kept


def _rot_obj(o, deg):
    """옆 시선(밑판 deg 회전)에서 관측 H 로 구한 좌표를 로봇 좌표로 돌린다. axis_deg 는 반경 기준이라 그대로."""
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)

    def r(x, y):
        return round(x * c - y * s, 1), round(x * s + y * c, 1)
    if o.get("x") is not None and o.get("y") is not None:
        o["x"], o["y"] = r(o["x"], o["y"])
    if o.get("foot_xy"):
        o["foot_xy"] = list(r(*o["foot_xy"]))
    if o.get("cup") and o["cup"].get("rim_center"):
        o["cup"]["rim_center"] = r(*o["cup"]["rim_center"])
    o["view_deg"] = deg
    return o


def _edge_clipped(b, W=640):
    """(12/7) 관측 화면 좌우 끝에 닿은(잘린) 상자인지."""
    return bool(b) and len(b) == 4 and (b[0] <= EDGE_CLIP_PX or b[2] >= W - 1 - EDGE_CLIP_PX)


def _edge_replaced_box(d):
    """(12/7) 이 관측 프레임 검출이 옆 시선으로 바꾼 관측 화면 끝 물체의 잘린 상자인지 (같은 끝, 가로 중심 60px 안)."""
    b = d.get("box")
    if not _EDGE_REPLACED or not _edge_clipped(b):
        return False
    u = (b[0] + b[2]) / 2.0
    for e in _EDGE_REPLACED:
        if (b[0] <= EDGE_CLIP_PX) == (e[0] <= EDGE_CLIP_PX) and abs(u - (e[0] + e[2]) / 2.0) <= 60.0:
            return True
    return False


def _side_scan(raw, sides=("L", "R")):
    """(2026-12-04) 관측 화면 좌우 끝에 걸린 물체(좌표가 틀림)와 화면 밖 물체를 밑판만 돌린 시선으로 다시 본다.
    - 관측 화면 그쪽 끝에 걸린 물체는 옆 시선에서 같은 클래스를 찾으면 옆 시선 결과로 바꾼다
    - 옆 시선에서 관측 화면 쪽 끝에 걸린 물체는 버린다 (관측 화면에 이미 다 보임)
    - 이미 있는 물체와 SIDE_SAME_MM 안이면 같은 물체로 보고 버린다
    끝나면 관측 자세로 돌아온다. 반환: {deg: 옆 시선 원본 사진}"""
    imgs = {}
    W = 640
    for side in sides:
        deg = SIDE_DEG if side == "L" else -SIDE_DEG
        # 사진 왼쪽 = 로봇 왼쪽(+y). 왼쪽 옆 시선에서 관측 화면 쪽 = 사진 오른쪽 끝
        on_edge = (lambda b: b[0] <= SIDE_EDGE_PX) if side == "L" else (lambda b: b[2] >= W - 1 - SIDE_EDGE_PX)
        inner = (lambda b: b[2] >= W - 1 - SIDE_EDGE_PX) if side == "L" else (lambda b: b[0] <= SIDE_EDGE_PX)
        try:
            arm.move_pose_checked([arm.LOOK[0] + deg] + list(arm.LOOK[1:]))
            if ID_REGISTRY and _REG is not None and hasattr(detect_bridge, "detect_frames"):
                best, side_frames = detect_bridge.detect_frames()
                side_raw = detect_bridge.enrich(best)
            else:
                side_raw, side_frames = detect_bridge.enrich(detect_bridge.detect()), None
            img, _ = detect_bridge.request_frame(timeout=1.5)
            if img is not None:
                imgs[deg] = img
        finally:
            arm.move_pose_checked(arm.LOOK)
        side_raw = [o for o in side_raw if _obs_ok(o)]
        side_raw = _dedupe_overlapping_objects(side_raw, iou_thres=0.45)
        side_new = [_rot_obj(o, deg - math.copysign(SIDE_ROT_CORR, deg)) for o in side_raw
                    if o.get("x") is not None and not inner(o["box"])]
        if side_frames is not None:   # (12/5 ID) 같은 기준으로 거르고 돌린 프레임별 결과 -> _assign_ids 의 2프레임 확인
            _SIDE_FRAMES[side] = [[_rot_obj(o, deg - math.copysign(SIDE_ROT_CORR, deg)) for o in
                                   _dedupe_overlapping_objects([dict(o) for o in f if _obs_ok(o)],
                                                               iou_thres=0.45)
                                   if o.get("x") is not None and not inner(o["box"])] for f in side_frames]
        edge = [o for o in raw if not o.get("view_deg") and o.get("box") and on_edge(o["box"])]
        replaced = []
        for e in edge:
            free = [s for s in side_new if s not in replaced]
            # (12/7) 잘린 화면은 종류도 틀리기 쉽다 (잘린 정상 지우개 -> defective). 종류가 달라도 위치가 가까우면
            # 같은 물체로 보고 온전히 보인 옆 시선 판정으로 바꾼다. 예전엔 같은 종류만 짝지어, 종류가 다르면
            # 옆 시선의 맞는 판정이 '이미 있는 물체 25mm 안'으로 버려지고 잘린 판정이 남았다.
            near = []
            if e.get("x") is not None:
                near = [s for s in free if math.hypot(s["x"] - e["x"], s["y"] - e["y"]) <= EDGE_PAIR_MM]
            if near:
                s = min(near, key=lambda q: math.hypot(q["x"] - e["x"], q["y"] - e["y"]))
            else:
                same = [s for s in free if s["cls"] == e["cls"]]
                if not same:
                    continue
                # 관측 화면 끝 물체는 옆 시선의 가장 가까운 같은 종류 물체로 '반드시' 바꾼다 (12/4 sim: 지운 뒤
                # 옆 시선 물체가 근처 다른 병과 '같은 물체'로 버려져 병 하나가 사라졌음)
                if e.get("x") is not None:
                    s = min(same, key=lambda q: math.hypot(q["x"] - e["x"], q["y"] - e["y"]))
                else:
                    s = same[0]
            if s["cls"] != e["cls"]:
                print("[옆시선 %s] 잘린 화면 %s -> 옆 시선 %s 판정으로 바꿈" % (side, e["cls"], s["cls"]))
            if e.get("box"):
                _EDGE_REPLACED.append(list(e["box"]))
            replaced.append(s)
            s["side_replaced"] = True   # (12/5 ID) 관측 화면 끝 물체를 대신함 -> 관측 화면 안쪽이어도 옆 시선 표를 받음
            if e.get("box"):
                s["look_box"] = list(e["box"])   # (12/5 저녁) 관측 화면에서의 상자 (스트리밍 화면 번호 표시용)
            raw.remove(e)
            raw.append(s)
            print("[옆시선 %s] 관측 화면 끝 %s (%s, %s) -> 옆 시선 (%.0f, %.0f)" % (side, e["cls"], e.get("x"), e.get("y"), s["x"], s["y"]))
        for s in side_new:
            if s in replaced:
                continue
            if any(o.get("x") is not None and math.hypot(o["x"] - s["x"], o["y"] - s["y"]) < SIDE_SAME_MM for o in raw):
                continue
            raw.append(s)
            print("[옆시선 %s] %s (%.0f, %.0f) 추가" % (side, s["cls"], s["x"], s["y"]))
    return imgs


def _sides_for(exp_x, exp_y):
    """재관측 때 목표 예상 위치가 옆쪽이면 그쪽 옆 시선을 본다."""
    if exp_x is None or exp_y is None:
        return ()
    ang = math.degrees(math.atan2(exp_y, exp_x))
    if ang > SIDE_REOBS_DEG:
        return ("L",)
    if ang < -SIDE_REOBS_DEG:
        return ("R",)
    return ()


def _remember_judged(objs):
    """(2026-12-04) /observe 에서 뚜껑 확인한 병 판정을 위치로 기억한다."""
    del _JUDGED[:]
    for o in objs:
        if o.get("top_checked") and o.get("x") is not None:
            _JUDGED.append(dict(x=o["x"], y=o["y"], cls=o["cls"], real_cls=o.get("real_cls"), score=o.get("score")))


def _apply_judged(objs):
    """(2026-12-04) 재관측(뚜껑 확인 없음)에서 기억한 판정을 가까운 병에 다시 씌운다.
    예: 뚜껑 없는 병은 관측 화면만 보면 bita500 이라 'defective' 목표를 못 찾았다."""
    for o in objs:
        if o.get("x") is None or o["cls"] not in ("bita500", "defective"):
            continue
        near = [(math.hypot(j["x"] - o["x"], j["y"] - o["y"]), k) for k, j in enumerate(_JUDGED)]
        near = [d for d in near if d[0] <= JUDGE_MEMORY_MM]
        if not near:
            continue
        j = _JUDGED[min(near)[1]]
        if o["cls"] != j["cls"]:
            print("[판정기억] (%.0f, %.0f) %s -> %s (관측 때 뚜껑 확인 판정)" % (o["x"], o["y"], o["cls"], j["cls"]))
        o["cls"] = j["cls"]
        if j.get("real_cls"):
            o["real_cls"] = j["real_cls"]
            o["shape"] = j["real_cls"]
        o["judged_from_memory"] = True
    return objs


def _forget_judged(x, y):
    """옮긴 물체의 기억은 지운다."""
    for k in range(len(_JUDGED) - 1, -1, -1):
        if math.hypot(_JUDGED[k]["x"] - x, _JUDGED[k]["y"] - y) <= JUDGE_MEMORY_MM:
            del _JUDGED[k]


def _top_check(raw):
    """(2026-12-03) 관측 자세에서 위가 잘린 병은 뚜껑이 안 보여 판정을 믿을 수 없다.
    손목(4번 서보)만 한 번 올려 모든 대상 병을 다시 검출하고, 그 화면의 판정으로 cls/score 를 바꾼다.
    바닥 좌표 x, y 는 관측 자세(H 가 맞는 자세) 값을 그대로 둔다. 끝나면 관측 자세로 돌아온다.
    반환: 손목 올린 화면의 원본 사진 (crop 용, 실패 시 None)"""
    high_imgs = {}
    all_targets = [o for o in raw if o.get("x") is not None and sort_l2.needs_top_check(o)]
    # 2026-12-04: 옆 시선 물체는 그 시선(밑판 각도)에서 손목을 올린다 -> 시선별로 묶어서 처리
    for deg in sorted(set(o.get("view_deg", 0) for o in all_targets)):
        targets = [o for o in all_targets if o.get("view_deg", 0) == deg]
        high_imgs[deg] = _top_check_view(targets, deg)
    return high_imgs


def _top_check_view(targets, deg):
    look_high = [arm.LOOK[0] + deg, arm.LOOK[1], arm.LOOK[2],
                 min(175, arm.LOOK[3] + sort_l2.LOOK_HIGH_DS4), arm.LOOK[4]]
    print("[뚜껑확인] 위가 잘린 병 %d개 (밑판 %+d도) -> 손목 +%d도 올려 재관측" % (len(targets), deg, sort_l2.LOOK_HIGH_DS4))
    high_img = None
    try:
        arm.move_pose_checked(look_high)
        high = detect_bridge.detect(settle=0.6, frames=4)
        high_img, _ = detect_bridge.request_frame(timeout=1.5)
    finally:
        arm.move_pose_checked(arm.LOOK)
    cands = [h for h in high if h["cls"] in ("bita500", "defective") and h["score"] >= sort_l2.MIN_SCORE]
    # 같은 병에 bita500·defective 상자가 겹치면 점수 높은 것 하나만 (v4.3 정상 병에 defective 0.67 겹침 실측)
    cands = _dedupe_overlapping_objects([dict(h) for h in cands], iou_thres=0.45)
    used = set()
    for o in targets:
        u0 = (o["box"][0] + o["box"][2]) / 2.0
        near = [(abs((h["box"][0] + h["box"][2]) / 2.0 - u0), i) for i, h in enumerate(cands) if i not in used]
        near = [d for d in near if d[0] <= TOP_MATCH_PX]
        if not near:
            print("[뚜껑확인] %s (%.0f, %.0f) 재검출 실패 -> 관측 자세 판정 유지" % (o["cls"], o["x"], o["y"]))
            continue
        i = min(near)[1]
        used.add(i)
        best = cands[i]
        old = o["cls"]
        hb = best["box"]
        tall_high = (hb[3] - hb[1]) >= TOP_BOTTLE_ASPECT * max(1.0, hb[2] - hb[0])
        # 손목 올림 화면에선 병 전체가 세로로 길게 보인다 -> 관측 자세 색 규칙이 공(주황 라벨)으로 잘못 본 뒷줄 병도 바로잡는다
        was_bottle = old == "bita500" or o.get("shape") == "bita500" or tall_high
        if not (best["cls"] == "bita500" or was_bottle):
            # (12/5) 병이라는 근거가 없음 (예: 위가 잘린 종이컵이 한 프레임 defective 로 보여 손목 올림이 돌았음).
            # 손목 올림은 병 뚜껑 확인용이므로 이 결과로 판정을 바꾸지도, 번호 기록에 넣지도 않는다.
            print("[뚜껑확인] %s (%.0f, %.0f) 손목올림 %s %.2f 이지만 병 근거 없음 -> 관측 판정 유지, 기록 안 함"
                  % (old, o["x"], o["y"], best["cls"], best["score"]))
            continue
        if TOP_COMBINE == "or" and old == "defective" and best["cls"] != "defective":
            o["top_note"] = "관측 defective %.2f 유지 (손목올림 %s %.2f)" % (o["score"], best["cls"], best["score"])
        else:
            o["cls"], o["score"] = best["cls"], best["score"]
        if best["cls"] == "bita500" or was_bottle:   # 위가 잘린 찌그러진 컵 등을 병으로 바꾸지 않도록
            o["real_cls"] = "bita500"
            o["shape"] = "bita500"
        o.pop("also_defective_score", None)
        o["high_cls"], o["high_score"] = best["cls"], best["score"]   # (12/5 ID) 손목 올림 화면 그대로의 판정
        o["top_checked"] = True
        o["high_box"] = best["box"]
        print("[뚜껑확인] 관측 %s / 손목올림 %s %.2f -> %s, 좌표 (%.0f, %.0f) 유지"
              % (old, best["cls"], best["score"], o["cls"], o["x"], o["y"]))
    return high_img


def _at_look():
    """팔이 관측 자세(명령 각도 기준)에 있는지. 모르면 False (시야를 모르면 아무것도 안 지우는 쪽이 안전)."""
    try:
        return all(abs(float(a) - float(b)) <= 3.0 for a, b in zip(arm._last[:5], arm.LOOK[:5]))
    except Exception:
        return False


def _make_in_view(deg=0.0, exclude_look=False):
    """(12/5 ID) 바닥 점(로봇 좌표 mm)이 이 시선 화면 안(끝 ID_VIEW_MARGIN_PX 제외)에 들어오는지 판정하는 함수.
    deg = 밑판 회전(옆 시선). exclude_look=True 면 관측 자세 화면 안의 점은 제외 (옆 시선은 그쪽을 일부러 버리므로).
    H 를 못 읽으면 None (= '안 보임' 처리 안 함)."""
    try:
        H = detect_bridge.load_H()
        a0, b0, c0 = H[0]
        a1, b1, c1 = H[1]
        a2, b2, c2 = H[2]
        det = (a0 * (b1 * c2 - c1 * b2) - b0 * (a1 * c2 - c1 * a2) + c0 * (a1 * b2 - b1 * a2))
        if abs(det) < 1e-12:
            return None
        Hi = [[(b1 * c2 - c1 * b2) / det, (c0 * b2 - b0 * c2) / det, (b0 * c1 - c0 * b1) / det],
              [(c1 * a2 - a1 * c2) / det, (a0 * c2 - c0 * a2) / det, (c0 * a1 - a0 * c1) / det],
              [(a1 * b2 - b1 * a2) / det, (b0 * a2 - a0 * b2) / det, (a0 * b1 - b0 * a1) / det]]
    except Exception:
        return None
    W, Hh, m = 640, 480, ID_VIEW_MARGIN_PX

    def px(x, y, d):
        r = math.radians(-d)
        c, s = math.cos(r), math.sin(r)
        fx, fy = x * c - y * s, x * s + y * c
        q = [Hi[k][0] * fx + Hi[k][1] * fy + Hi[k][2] for k in range(3)]
        if q[2] <= 0:
            return None
        return q[0] / q[2], q[1] / q[2]

    def inside(p, mm):
        return p is not None and mm <= p[0] <= W - 1 - mm and mm <= p[1] <= Hh - 1 - mm

    def f(x, y):
        if not inside(px(x, y, deg), m):
            return False
        if exclude_look and inside(px(x, y, 0.0), 0):
            return False
        return True
    return f


def _assign_ids(raw, look_frames):
    """(2026-12-05, 비전) raw 순서대로 (번호 목록, 남길지 목록). ID_REGISTRY 가 꺼져 있거나 오류면 예전 방식(가까운 순서 0,1,2..).
    - 관측 자세: 이번 관측의 프레임 여러 장을 출석부에 넣는다. 처음 보는 물체는 2프레임 이상 보여야 번호를 받고,
      번호를 못 받은 관측 자세 물체(한 프레임짜리 오검출)는 목록에서 뺀다
    - 옆 시선 물체(view_deg): 그 시선 결과로 출석부에 넣는다 (프레임 1장이라 2프레임 거르기는 안 함)
    - 손목 올림으로 판정한 병(top_checked): 판정을 기록만 한다 (cls 는 제어 판정 그대로)
    - 좌표가 없는 물체: ID_TEMP_BASE 부터 임시 번호"""
    n = len(raw)
    old_way = (list(range(n)), [True] * n)
    if not ID_REGISTRY or _REG is None:
        return old_way
    if look_frames is not None and not _at_look():
        # (12/5 저녁) 팔이 관측 자세가 아님 -> 바닥 좌표가 틀릴 수 있어 출석부를 바꾸지 않는다 (표·새 번호 없음).
        # 가까운 기존 번호만 붙이고, 없으면 임시 번호.
        try:
            ids, tmp, used = [], ID_TEMP_BASE, set()
            for o in raw:
                oid = _REG.find_near(o["x"], o["y"]) if o.get("x") is not None else None
                if oid is None or oid in used:
                    oid, tmp = tmp, tmp + 1
                used.add(oid)
                ids.append(oid)
            print("[ID] 관측 자세가 아님 -> 번호 기록 안 바꿈 (가까운 번호만 붙임)")
            return ids, [True] * n
        except Exception as e:
            print("[ID] 번호 매기기 오류 -> 예전 방식:", e)
            return old_way
    try:
        ids, keep = [None] * n, [True] * n
        frames = look_frames or [[o for o in raw if not o.get("view_deg")]]
        # 제어와 같은 겹침 합치기를 프레임마다 (같은 물체의 bita500·defective 겹친 상자가 번호 2개로 갈라지지 않게)
        frames = [_dedupe_overlapping_objects([dict(o) for o in f if _obs_ok(o)], iou_thres=0.45)
                  for f in frames]
        # (12/7) 관측 화면 좌우 끝에 잘린 상자: 옆 시선으로 바꾼 물체면 관측 자세 표에서 뺀다 (옆 시선 표로 번호·판정).
        # 안 바꾼 것(옆 시선 없음·못 찾음)은 남기되 edge_clip 표시 -> 출석부가 온전히 본 판정을 이것으로 뒤집지 않음
        frames = [[d for d in f if not _edge_replaced_box(d)] for f in frames]
        for f in frames:
            for d in f:
                if _edge_clipped(d.get("box")):
                    d["edge_clip"] = True
        # 잡음 지우기·check 는 이번 관측이 관측 자세에서 찍은 것일 때만 (다른 자세면 시야를 모름)
        look_view = _make_in_view(0.0) if (look_frames is not None and _at_look()) else None
        seen = _REG.update_frames(frames, source="look", in_view=look_view)
        look_pos = [(r["id"], _REG.get(r["id"])) for r in seen]
        used = set()
        for i, o in enumerate(raw):
            if o.get("view_deg") or o.get("x") is None:
                continue
            near = [(math.hypot(p["x"] - o["x"], p["y"] - o["y"]), oid) for oid, p in look_pos
                    if p is not None and oid not in used]
            lim = (max(_REG.match_mm, getattr(object_registry, "CLIP_MATCH_MM", 0.0))
                   if _edge_clipped(o.get("box")) else _REG.match_mm)   # (12/7) 잘린 상자는 좌표가 밀림
            near = [d for d in near if d[0] <= lim]
            if near:
                ids[i] = min(near)[1]
                used.add(ids[i])
            else:
                keep[i] = False
                print("[ID] 관측 자세 %s (%.0f, %.0f) 한 프레임에만 보임 -> 오검출로 보고 뺌" % (o["cls"], o["x"], o["y"]))
        # (12/5) 옆 시선은 관측 화면 밖·끝에 걸린 물체용. 관측 화면 안쪽(끝 ID_VIEW_MARGIN_PX 제외)은 관측 자세 결과만 쓴다.
        # - 정면에서 잘 보이는 컵에 비스듬히 찍힌 옆 시선 defective 표가 쌓여 불량으로 뒤집히던 문제
        # - 회전 오차로 정면 물체와 25mm 넘게 어긋난 옆 시선 결과가 '새 물체'(유령)로 목록에 들어가던 문제
        # 단, 관측 화면 끝 물체를 대신한 옆 시선 결과(side_replaced) 자리는 받는다.
        look_in = _make_in_view(0.0)
        rep_pts = [(o["x"], o["y"]) for o in raw if o.get("side_replaced") and o.get("x") is not None]

        def side_ok(d):
            if look_in is None or d.get("x") is None:
                return True
            if any(math.hypot(d["x"] - px_, d["y"] - py_) <= _REG.match_mm for px_, py_ in rep_pts):
                return True
            return not look_in(d["x"], d["y"])
        for key in ("L", "R"):
            idx = [i for i, o in enumerate(raw) if o.get("view_deg") and (o["view_deg"] > 0) == (key == "L")
                   and o.get("x") is not None]
            for i in [i for i in idx if not side_ok(raw[i])]:
                keep[i] = False
                print("[ID] 옆 시선 %s %s (%.0f, %.0f) 관측 화면 안쪽 -> 관측 자세 결과를 쓰고 이것은 뺌"
                      % (key, raw[i]["cls"], raw[i]["x"], raw[i]["y"]))
            idx = [i for i in idx if keep[i]]
            frames_s = _SIDE_FRAMES.get(key) or ([[raw[i] for i in idx]] if idx else None)
            if frames_s is None:
                continue
            frames_s = [[d for d in f if side_ok(d)] for f in frames_s]
            side_view = None
            if key in _SIDE_FRAMES:   # 이번에 옆 시선을 실제로 봤을 때만
                d = SIDE_DEG if key == "L" else -SIDE_DEG
                side_view = _make_in_view(d - math.copysign(SIDE_ROT_CORR, d), exclude_look=True)
            seen_s = _REG.update_frames(frames_s, source="side_" + key, in_view=side_view)
            pos_s = [(r["id"], _REG.get(r["id"])) for r in seen_s]
            for i in idx:
                o = raw[i]
                near = [(math.hypot(p["x"] - o["x"], p["y"] - o["y"]), oid) for oid, p in pos_s
                        if p is not None and oid not in used]
                near = [d for d in near if d[0] <= _REG.match_mm]
                if near:
                    ids[i] = min(near)[1]
                    used.add(ids[i])
                else:
                    keep[i] = False
                    print("[ID] 옆 시선 %s %s (%.0f, %.0f) 한 프레임에만 보임 -> 오검출로 보고 뺌" % (key, o["cls"], o["x"], o["y"]))
        for i, o in enumerate(raw):
            if ids[i] is not None and o.get("top_checked"):
                _REG.add_judgement(ids[i], "high", o.get("high_cls") or o["cls"],
                                   o.get("high_score", o.get("score", 0.0)))
        tmp = ID_TEMP_BASE
        for i in range(n):
            if keep[i] and ids[i] is None:
                ids[i] = tmp
                tmp += 1
        return ids, keep
    except Exception as e:
        print("[ID] 번호 매기기 오류 -> 예전 방식:", e)
        return old_way


# (12/5) 웹이 즉시 따라오도록 '마지막 물체 목록'을 에이전트가 보관하고, 바뀌면 /scene_state 로 기다리던 요청에 바로 응답.
# 팔 잠금(_ARM_LOCK)과 무관한 별도 잠금 -> 기다리는 요청이 팔 동작을 막지 않음.
_SCENE_COND = threading.Condition()
_SCENE = {"boot": "%d" % int(time.time()), "ver": 0, "board": 1, "t": None, "by": None, "reset": False, "objects": []}
_SCENE_SKIP_KEYS = ("crop_b64", "image_b64")


def _publish_agent_scene(objects, by, reset=False):
    """마지막 물체 목록 갱신 + 기다리는 요청 깨우기. 실패해도 관측·집기에 영향 없게 예외를 삼킨다."""
    try:
        light = [dict((k, v) for k, v in o.items() if k not in _SCENE_SKIP_KEYS) for o in objects]
        with _SCENE_COND:
            if reset:
                _SCENE["board"] += 1
            _SCENE.update(ver=_SCENE["ver"] + 1, objects=light, by=by, reset=bool(reset),
                          t=datetime.datetime.now().strftime("%H:%M:%S"))
            _SCENE_COND.notify_all()
    except Exception as e:
        print("[목록] 갱신 오류 (무시):", e)
    _publish_stream_ids(objects)


STREAM_IDS_FILE = "/dev/shm/yolo_ids.json"   # (12/5 저녁) 스트리밍 화면(yolo_cam_web.py)이 박스에 번호를 붙이는 데 씀


def _publish_stream_ids(objects):
    """관측 화면 상자 -> 번호 목록을 메모리 파일로 내보낸다. 스트리밍 서버가 지금 화면 상자와 많이 겹치면 번호를 붙인다.
    관측 자세 화면의 상자만 (옆 시선·임시 번호 제외). 실패해도 무시."""
    if objects and not _at_look():   # 관측 자세가 아닌 화면의 상자는 번호가 틀릴 수 있어 내보내지 않음 (이전 것 유지)
        return
    try:
        boxes = []
        for o in objects or []:
            oid = o.get("id")
            # 옆 시선 결과로 바꾼 화면 끝 물체는 관측 화면에서의 상자(look_box)로. 옆 시선에서만 본 물체는 관측 화면에 없음
            b = o.get("look_box") or (None if o.get("view_deg") else o.get("box"))
            if not b or len(b) != 4 or oid is None or oid >= ID_TEMP_BASE:
                continue
            boxes.append([int(b[0]), int(b[1]), int(b[2]), int(b[3]), int(oid)])
        tmp = STREAM_IDS_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"t": time.time(), "boxes": boxes}, f)
        os.replace(tmp, STREAM_IDS_FILE)
    except Exception as e:
        print("[스트리밍 번호] 쓰기 오류 (무시):", e)


def _scene_after_execute(fresh_objs, target, ok):
    """집기 뒤 목록: 직전 목록 + 재관측에서 본 물체(번호 같으면 갱신) - 옮긴 물체. 번호가 고정일 때만 합친다."""
    if not (ID_REGISTRY and _REG is not None):
        return [o for o in (fresh_objs or []) if not (ok and target is not None and o is target)]
    with _SCENE_COND:
        merged = dict((o.get("id"), dict(o)) for o in _SCENE["objects"])
    for o in fresh_objs or []:
        merged[o.get("id")] = o
    if ok and target is not None:
        merged.pop(target.get("id"), None)
    out = []
    for oid, o in merged.items():
        if oid is not None and oid < ID_TEMP_BASE and _REG.get(oid) is None and not any(f is o for f in fresh_objs or []):
            continue   # 기록에서 지워진 번호(옮김·잡음)는 뺀다
        out.append(o)
    out.sort(key=lambda o: (o.get("id") is None, o.get("id")))
    return out


_ID_SHAPE = {}               # (12/5) 번호별로 마지막에 불량품으로 보였을 때의 모양 (집는 방법·이름용). 초기화 때 비움


def _id_judge_on():
    return bool(ID_REGISTRY and ID_JUDGE and _REG is not None)


def _apply_id_judge(item):
    """(2026-12-05 ID 완전 도입) 물체의 cls 를 번호별 판정 기록 결과로 바꾼다. 이번 관측 판정은 obs_cls 에 남긴다.
    번호가 없거나(임시 번호) 기록이 없으면 그대로."""
    if not _id_judge_on():
        return item
    oid = item.get("id")
    if oid is None or oid >= ID_TEMP_BASE:
        return item
    try:
        rec = _REG.get(oid)
    except Exception as e:
        print("[ID] 판정 기록 읽기 오류 -> 이번 관측 판정 사용:", e)
        return item
    if not rec or not rec.get("cls"):
        return item
    now, fin = item["cls"], rec["cls"]
    if now == "defective" and (item.get("real_cls") or item.get("shape")):
        _ID_SHAPE[oid] = item.get("real_cls") or item.get("shape")
    item["obs_cls"] = now
    item["id_decided_by"] = rec.get("decided_by")
    if fin == now:
        return item
    if fin == "defective":
        # 지금 화면은 정상으로 보이지만 기록상 불량 (예: 뚜껑 없는 병을 손목 올림에서 봄).
        # 모양: 병이면 bita500, 아니면 이 번호가 불량으로 보였을 때의 모양 (지금 판정은 깜빡인 오판일 수 있음)
        sh = "bita500" if (now == "bita500" or item.get("real_cls") == "bita500") else (_ID_SHAPE.get(oid) or now)
        item["real_cls"] = sh
        item["shape"] = sh
    else:
        # 기록상 불량이 아님 -> 불량용 모양 정보는 지운다 (병 모양 bita500 은 그대로 둬도 같은 물체)
        if item.get("real_cls") not in (None, fin):
            item.pop("real_cls", None)
        if item.get("shape") not in (None, fin):
            item.pop("shape", None)
    item["cls"] = fin
    print("[ID] #%s 판정 기록으로 %s -> %s (%s)" % (oid, now, fin, rec.get("decided_by")))
    return item


def _judge_log(objects, at_look):
    """(12/5 저녁) 관측 한 번의 번호별 판정을 logs/judge_YYYYMMDD.jsonl 에 한 줄로 남긴다.
    obs = 이번 관측 판정(예전 방식, 1프레임), cls = 내보낸 최종 판정, now/hist/votes = 번호 기록 (방식 비교용)."""
    if not JUDGE_LOG:
        return
    try:
        rows = []
        for o in objects:
            rec = None
            oid = o.get("id")
            if ID_REGISTRY and _REG is not None and oid is not None and oid < ID_TEMP_BASE:
                rec = _REG.get(oid)
            rows.append({
                "id": oid, "cls": o.get("cls"), "obs": o.get("obs_cls", o.get("cls")), "score": round(float(o.get("score", 0.0)), 3),
                "by": o.get("id_decided_by"), "shape": o.get("real_cls") or o.get("shape"),
                "x": o.get("x"), "y": o.get("y"), "view": o.get("view_deg", 0), "top": bool(o.get("top_checked")),
                "high": o.get("high_cls"), "now": rec.get("now") if rec else None, "hist": rec.get("hist") if rec else None,
                "votes": rec.get("sources") if rec else None,
            })
        d = os.path.join(HERE, "logs")
        if not os.path.isdir(d):
            os.makedirs(d)
        line = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "mode": ID_JUDGE_MODE if _id_judge_on() else "off",
                "at_look": at_look, "objects": rows}
        with open(os.path.join(d, "judge_%s.jsonl" % datetime.date.today().strftime("%Y%m%d")), "a") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception as e:
        print("[판정기록] 쓰기 오류:", e)


def observe_scene(move_to_look=False, include_image=True, include_crops=True, top_check=False, side_scan=()):
    """현재 카메라 장면을 관측하여 (objects, image_b64) 를 반환한다.
    side_scan=("L","R") 이면 밑판만 돌린 옆 시선도 본다 (_side_scan).
    top_check=True 면 위가 잘린 병을 손목 올림 화면으로 다시 판정한다 (_top_check)."""
    if move_to_look:
        arm.move_pose_checked(arm.LOOK)

    look_frames = None
    _SIDE_FRAMES.clear()
    del _EDGE_REPLACED[:]
    if ID_REGISTRY and _REG is not None and hasattr(detect_bridge, "detect_frames"):
        best, look_frames = detect_bridge.detect_frames()
        raw = detect_bridge.enrich(best)
    else:
        raw = detect_bridge.enrich(detect_bridge.detect())
    raw = [o for o in raw if _obs_ok(o)]
    raw = _dedupe_overlapping_objects(raw, iou_thres=0.45)

    look_img, high_imgs, side_imgs = None, {}, {}
    if top_check or side_scan:
        try:
            import cv2
            look_img = cv2.imread(detect_bridge.FRAME)   # 다른 시선 사진이 덮어쓰기 전에 관측 자세 사진 보관
        except Exception:
            look_img = None
    if side_scan:
        side_imgs = _side_scan(raw, side_scan)
    raw.sort(key=lambda o: o["x"] if o.get("x") is not None else 1e9)
    if top_check:
        high_imgs = _top_check(raw)

    ids, keep = _assign_ids(raw, look_frames)
    objects = []
    for idx, o in enumerate(raw):
        if not keep[idx]:
            continue
        item = dict(o)
        item["id"] = ids[idx]
        _apply_id_judge(item)                       # (12/5) ID_JUDGE 일 때만 cls 를 판정 기록으로
        ok_reach, reason = _check_reachability(item)
        eff_cls = item.get("real_cls") or item.get("shape") or item["cls"]
        item["label_ko"] = LABEL_KO.get(eff_cls, eff_cls)
        item["pos_hint"] = _pos_hint(item.get("y"))
        item["reachable"] = ok_reach
        item["unreachable_reason"] = reason
        objects.append(item)
    _judge_log(objects, _at_look())

    image_b64 = None
    if include_image or include_crops:
        frame_path = detect_bridge.FRAME
        if not os.path.exists(frame_path):
            detect_bridge.request_frame(timeout=1.5)
        if os.path.exists(frame_path):
            try:
                import cv2
                raw_img = look_img if look_img is not None else cv2.imread(frame_path)
                if raw_img is not None:
                    h, w = raw_img.shape[:2]
                    annot = raw_img.copy() if include_image else None
                    for item in objects:
                        box = item.get("box")
                        if not box or len(box) != 4:
                            continue
                        x1, y1, x2, y2 = [int(v) for v in box]
                        if include_crops:
                            # 뚜껑 재확인한 병은 뚜껑이 보이는 손목 올림 사진에서 잘라 검사기(VLM)에 보낸다
                            vdeg = item.get("view_deg", 0)
                            src, sb = raw_img, (x1, y1, x2, y2)
                            if vdeg:
                                src = side_imgs.get(vdeg)
                            if item.get("high_box") and high_imgs.get(vdeg) is not None:
                                src, sb = high_imgs[vdeg], tuple(int(v) for v in item["high_box"])
                            if src is None:
                                src = raw_img
                            sh_, sw_ = src.shape[:2]
                            bw = max(1, sb[2] - sb[0])
                            bh = max(1, sb[3] - sb[1])
                            pad_x = max(14, int(bw * 0.22))
                            pad_top = max(24, int(bh * 0.35))
                            pad_bot = max(12, int(bh * 0.15))
                            cx1 = max(0, sb[0] - pad_x)
                            cy1 = max(0, sb[1] - pad_top)
                            cx2 = min(sw_, sb[2] + pad_x)
                            cy2 = min(sh_, sb[3] + pad_bot)
                            crop = src[cy1:cy2, cx1:cx2]
                            if crop.size > 0:
                                ok_c, cbuf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
                                if ok_c:
                                    item["crop_b64"] = base64.b64encode(cbuf.tobytes()).decode("ascii")
                        if annot is not None and not item.get("view_deg"):   # 옆 시선 물체 박스는 다른 사진 기준이라 안 그림
                            cv2.rectangle(annot, (x1, y1), (x2, y2), (0, 255, 255), 1)
                            tag = "id=%d" % item["id"]
                            (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
                            ty = y2 + th + 6 if (y2 + th + 8 < h) else max(th + 4, y2 - 4)
                            tx = max(0, min(w - tw - 6, x1))
                            cv2.rectangle(annot, (tx, ty - th - 4), (tx + tw + 6, ty + 3), (0, 0, 0), -1)
                            cv2.putText(annot, tag, (tx + 3, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
                    if annot is not None:
                        ok_a, abuf = cv2.imencode(".jpg", annot, [cv2.IMWRITE_JPEG_QUALITY, 90])
                        if ok_a:
                            image_b64 = base64.b64encode(abuf.tobytes()).decode("ascii")
            except Exception:
                try:
                    with open(frame_path, "rb") as f:
                        image_b64 = base64.b64encode(f.read()).decode("ascii")
                except Exception:
                    image_b64 = None

    return objects, image_b64


# ---------------------------------------------------------------- /fast_state (Jetson 현장 버전에서 병합, 2026-12-01)
_FAST_H = [None]
_LAST_SERVOS = {"v": [90.0, 120.0, 0.0, 0.0, 90.0, 30.0], "t": 0.0}


def fast_state():
    """ROS 노드용 고속 상태: 최신 검출 1프레임 + 서보 각도 (settle 대기, 원본 프레임 요청, crop 생성 없음).
    팔이 움직이는 중(_ARM_LOCK 점유)에는 I2C 충돌을 피하려고 서보를 읽지 않고 마지막 값을 돌려준다(busy=True)."""
    t0 = time.time()
    if _FAST_H[0] is None:
        _FAST_H[0] = detect_bridge.load_H()
    raw = detect_bridge.detect(H=_FAST_H[0], settle=0.0, frames=1)
    raw = [o for o in raw if _obs_ok(o)]
    raw = _dedupe_overlapping_objects(raw, iou_thres=0.45)
    raw.sort(key=lambda o: o["x"] if o.get("x") is not None else 1e9)
    objects = []
    for idx, o in enumerate(raw):
        ok_reach, reason = _check_reachability(o)
        item = dict(o)
        item["id"] = idx
        eff_cls = item.get("real_cls") or item.get("shape") or o["cls"]
        item["label_ko"] = LABEL_KO.get(eff_cls, eff_cls)
        item["pos_hint"] = _pos_hint(o.get("y"))
        item["reachable"] = ok_reach
        item["unreachable_reason"] = reason
        objects.append(item)
    busy = True
    if _ARM_LOCK.acquire(False):
        busy = False
        try:
            sv = arm.read_servos()
            if all(v is not None for v in sv):
                _LAST_SERVOS["v"] = [float(v) for v in sv]
                _LAST_SERVOS["t"] = time.time()
        finally:
            _ARM_LOCK.release()
    return {
        "ok": True, "objects": objects, "servos": list(_LAST_SERVOS["v"]),
        "servo_age_s": round(time.time() - _LAST_SERVOS["t"], 3), "busy": busy,
        "server_ms": round((time.time() - t0) * 1000.0, 1), "t": time.time(),
    }


def _kinds(*vals):
    return set(v for v in vals if v)


def _handover_target(fresh_objs, target_id, target_cls, real_cls, exp_x, exp_y, first_new_id=None):
    """(12/7) 요청 번호가 재관측에 없을 때: 요청 번호가 마지막으로 보인 뒤에 처음 나타난 번호 중 종류가 맞고
    닿는 것을 옛 번호가 이어받는다 (출석부 handover). 맞는 게 없으면 None -> 예전 방식(클래스 + 위치).
    (여러 단계 계획에서 앞 단계 재관측 때 이미 새 번호를 받은 경우도 포함 - sim R6-1)"""
    if not (ID_HANDOVER and ID_REGISTRY and _REG is not None) or target_id is None:
        return None
    if any(o.get("id") == target_id for o in fresh_objs):
        return None                                   # 옛 번호가 보이긴 함(닿지 않음 등) -> 이어받기 아님
    old = _REG.get_any(target_id)                     # 관측 한 번만 보고 옮겨지면 잡음으로 지워졌을 수 있음 -> 보관분도 봄
    if old is None:
        return None
    tk = _kinds(target_cls, real_cls, old.get("cls"), old.get("real_cls"), old.get("shape"), _ID_SHAPE.get(target_id))
    cands = []
    for o in fresh_objs:
        oid = o.get("id")
        if oid is None or oid >= ID_TEMP_BASE or o.get("x") is None:
            continue
        rec = _REG.get(oid)
        if rec is None or rec.get("first_t") is None or rec["first_t"] <= old.get("last_t", 0):
            continue                                  # 요청 번호가 사라지기 전부터 있던 물체는 후보 아님
        ok_ = _kinds(o.get("obs_cls"), o.get("cls"), o.get("real_cls"), o.get("shape"))
        rt, ro = tk - {"defective"}, ok_ - {"defective"}
        same = bool(rt & ro) if (rt and ro) else bool(tk & ok_)
        if same:
            cands.append(o)
    if not cands:
        print("[ID] #%s 이어받을 새 물체 없음 (종류 %s) -> 예전 방식" % (target_id, sorted(tk)))
        return None
    ref = (exp_x, exp_y) if exp_x is not None and exp_y is not None else (old["x"], old["y"])
    c = min(cands, key=lambda o: math.hypot(o["x"] - ref[0], o["y"] - ref[1]))
    new_id = c["id"]
    if not _REG.handover(target_id, new_id):
        return None
    c["id"] = target_id
    c["handover_from"] = new_id
    if c.get("obs_cls"):
        c["cls"] = c["obs_cls"]
    _apply_id_judge(c)                                # 옛 번호의 판정 기록으로 다시 판정
    ok_reach, reason = _check_reachability(c)
    eff_cls = c.get("real_cls") or c.get("shape") or c["cls"]
    c["label_ko"] = LABEL_KO.get(eff_cls, eff_cls)
    c["reachable"], c["unreachable_reason"] = ok_reach, reason
    print("[ID] #%s 옮겨진 것으로 보고 새 번호 #%s 를 이어받음: %s (%.0f, %.0f)%s"
          % (target_id, new_id, c["cls"], c["x"], c["y"], "" if ok_reach else " - 닿지 않음: %s" % reason))
    return c if ok_reach else None


def _find_by_id(fresh_objs, target_id):
    """(2026-12-05 ID 완전 도입) 재관측 목록에서 요청 번호와 같은 물체 (클래스는 안 봄). 닿지 않으면 None."""
    for o in fresh_objs:
        if o.get("id") == target_id and o.get("x") is not None:
            if o.get("reachable"):
                print("[ID] 집기 목표 #%s 번호로 찾음: %s (%.0f, %.0f)" % (target_id, o["cls"], o["x"], o["y"]))
                return o
            print("[ID] 집기 목표 #%s 찾았지만 닿지 않음 -> 예전 방식으로" % target_id)
            return None
    print("[ID] 집기 목표 #%s 재관측에 없음 -> 예전 방식(클래스 + 위치)으로" % target_id)
    return None


def _find_nearest_reachable(fresh_objs, target_cls, exp_x, exp_y, max_dist=MAX_MATCH_DIST_MM, alt_cls=None):
    """재관측 목록에서 목표 물체를 찾는다.
    R6-1 복구 시험에서 심판이 물체를 다른 칸(P1~P6)으로 옮겨도 매트 전체에서 다시 찾도록
    단일 후보는 거리 제한 없이, 다수 후보는 max_dist(260mm) 내에서 가장 가까운 물체를 매칭한다.
    """
    cands = [o for o in fresh_objs if o["cls"] == target_cls and o.get("reachable")
             and (target_cls != "defective" or not alt_cls
                  or (o.get("real_cls") or o.get("shape")) == alt_cls)]
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    if exp_x is None or exp_y is None:
        return None
    best = min(cands, key=lambda o: math.hypot(o["x"] - exp_x, o["y"] - exp_y))
    dist = math.hypot(best["x"] - exp_x, best["y"] - exp_y)
    if dist <= float(max_dist):
        return best
    return None


def _log_execution(cls_name, score, x, y, box, ok, note):
    d = os.path.join(HERE, "logs")
    if not os.path.isdir(d):
        os.makedirs(d)
    path = os.path.join(d, "l3_%s.csv" % datetime.date.today().strftime("%Y%m%d"))
    is_new = not os.path.exists(path)
    with open(path, "a") as f:
        w = csv.writer(f)
        if is_new:
            w.writerow(["time", "cls", "score", "x", "y", "box", "result", "note"])
        w.writerow([time.strftime("%H:%M:%S"), cls_name, score, x, y, box, "ok" if ok else "fail", note])


SLIP_DEG = 8          # 2026-12-05: 쥔 직후보다 그리퍼가 이만큼 더 닫히면 '미끄러짐' (실물 P4 병 118 -> 134)
SLIP_RAISE = 40.0     # 미끄러지면 물체가 그만큼 아래로 처져 있으므로 놓고 내려놓는 높이를 올린다 (mm)


def _put_back(gx, gy, z, roll, slipped=False, from_here=False):
    """(2026-12-04) 쥔 물체를 놓을 곳이 없을 때 집은 자리에 도로 내려놓는다 (아무 데나 떨어뜨리지 않기).
    (2026-12-05) 위에서 한 번에 내리면 처진 병이 바닥을 먼저 세게 치고 밀려 쓰러짐 (실물 시험) ->
    바닥 30mm 위까지 온 뒤 천천히 3번에 나눠 내리고, 미끄러진 물체는 SLIP_RAISE 만큼 위에서 놓는다."""
    low = z + (SLIP_RAISE if slipped else 3.0)
    print("[놓기] (%.0f, %.0f) 에 도로 내려놓음 (놓는 높이 %.0f%s)" % (gx, gy, low, ", 미끄러짐" if slipped else ""))
    if not from_here:            # from_here: 어깨가 못 올라간 채(들기 높이) -> 더 들지 말고 그 자리에서 내림
        arm.move_xyz(gx, gy, z + sort_l2.LIFT, roll)
    arm.move_xyz(gx, gy, low + 30.0, roll)
    plan = arm.plan_xyz(gx, gy, low + 30.0, roll)[0]
    if plan is None or not arm.move_vertical(gx, gy, low + 30.0, low, plan[1], steps=3, roll=roll):
        arm.move_xyz(gx, gy, low, roll)
    arm.gripper(arm.GRIP_OPEN)
    time.sleep(1.0)
    arm.move_xyz(gx, gy, z + sort_l2.LIFT, roll)


class _ServoTrace(object):
    """(2026-12-05) 서보 2·3·4·6 을 약 25번/초 읽어 logs/trace/날짜_시각_종류.json 에 저장 (I2C 잠금을 지키므로 명령과 안 겹침).
    arm._send 도 감싸 보낸 명령과 시각을 함께 남긴다."""
    def __init__(self, cls):
        self.t0 = time.time(); self.rows = []; self.cmds = []; self.cls = cls; self.stop_ = False
        self._orig = arm._send
        def _send(s6, t_ms=None):
            self.cmds.append((round(time.time() - self.t0, 2), [int(round(v)) for v in s6], t_ms))
            return self._orig(s6, t_ms)
        arm._send = _send
        self.th = None
        if arm._arm is not None and arm.fcntl is not None:     # 실물(Jetson)만. sim 은 여러 스레드로 읽으면 멈춤
            self.th = threading.Thread(target=self._run); self.th.daemon = True; self.th.start()

    def _run(self):
        while not self.stop_:
            v = []
            for i in (2, 3, 4, 6):
                with arm._bus():
                    v.append(arm._arm.Arm_serial_servo_read(i))
            self.rows.append((round(time.time() - self.t0, 2), v))
            time.sleep(0.02)

    def stop(self):
        self.stop_ = True
        arm._send = self._orig
        if self.th is not None:
            self.th.join(1.0)
            try:
                d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "trace")
                if not os.path.isdir(d):
                    os.makedirs(d)
                f = os.path.join(d, "%s_%s.json" % (time.strftime("%Y%m%d_%H%M%S"), self.cls))
                json.dump(dict(cmds=self.cmds, rows=self.rows), open(f, "w"))
                print("[기록] 서보 각도 %d개 -> %s" % (len(self.rows), f))
            except Exception as e:
                print("[기록] 저장 실패:", e)


def pick_and_place_to_box(o, box, z_offset=0.0, real_cls=None):
    """sort_l2.pick_and_place 로직을 left/center/right 3개 구역으로 확장 실행."""
    if box not in DROP_ZONES:
        return False, "알 수 없는 목표 구역: %s" % box, None

    o_eff = dict(o)
    eff_real = real_cls or o.get("real_cls") or o.get("shape")
    if eff_real:
        o_eff["real_cls"] = eff_real
    use_normal_cup = sort_l2.is_cup_grasp(o_eff)
    if o_eff["cls"] == "defective" and eff_real in sort_l2.GRASP:
        if eff_real != "cup" or use_normal_cup:
            o_eff["cls"] = eff_real

    z, grip, rnd = sort_l2.grasp_of(o_eff)
    roll = sort_l2.roll_of(o_eff)
    gx, gy = o["x"], o["y"]
    if use_normal_cup and not o_eff.get("cup") and o_eff.get("box"):
        g_cup = detect_bridge.cup_geometry(detect_bridge.load_H(), o_eff["box"], detect_bridge.HEIGHT["cup"])
        if g_cup:
            vdeg = o_eff.get("view_deg")
            if vdeg and g_cup.get("rim_center"):
                va = math.radians(vdeg)
                vc, vs = math.cos(va), math.sin(va)
                rx, ry = g_cup["rim_center"]
                g_cup["rim_center"] = (round(rx * vc - ry * vs, 1), round(rx * vs + ry * vc, 1))
            o_eff["cup"] = g_cup
    cg = sort_l2.cup_grasp(o_eff) if use_normal_cup else None
    if cg:
        gx, gy, z, grip, roll = cg
    if z_offset:
        z = max(6.0, z + float(z_offset))
    if rnd:
        r = math.hypot(gx, gy) or 1.0
        gx = gx + gx / r * sort_l2.ROUND_FWD
        gy = gy + gy / r * sort_l2.ROUND_FWD
    elif sort_l2.effective_cls(o_eff) == "bita500" and sort_l2.BITA_FWD != 0.0:
        r = math.hypot(gx, gy) or 1.0
        gx = gx + gx / r * sort_l2.BITA_FWD
        gy = gy + gy / r * sort_l2.BITA_FWD
    elif (sort_l2.effective_cls(o_eff) == "AA" and getattr(sort_l2, "AA_HORIZ_FWD", 0.0) != 0.0
          and o_eff.get("width_mm") and o_eff.get("depth_mm")
          and o_eff["width_mm"] > 1.3 * o_eff["depth_mm"]):
        r = math.hypot(gx, gy) or 1.0
        gx = gx + gx / r * sort_l2.AA_HORIZ_FWD
        gy = gy + gy / r * sort_l2.AA_HORIZ_FWD

    open0 = arm.GRIP_OPEN
    pre = sort_l2.preshape_open(o_eff, roll)
    if pre is not None:
        arm.GRIP_OPEN = pre       # 기울어진 그리퍼로 손목을 돌릴 때 손가락 높이차를 줄이려고 덜 벌림
        print("[미리벌림] %s 손목 %.0f도 -> 그리퍼 %d 까지만 벌림" % (o_eff["cls"], roll, pre))
    tr = _ServoTrace(o_eff["cls"])          # 2026-12-05: 잡기~운반 동안 서보 각도 기록 (내려침 원인 찾기용, 동작은 그대로)
    try:
        picked = arm.pick(gx, gy, z_grasp=z, grip=grip, lift=sort_l2.LIFT, round_obj=rnd, roll=roll,
                          on_grasp=sort_l2.diag_grasp_photo(o_eff["cls"]))
    finally:
        arm.GRIP_OPEN = open0
        tr.stop()
    if not picked:
        sort_l2.diag_log(o_eff, box, z, grip, roll, rnd, False, "집기 이동 실패", src="agent")
        return False, "집기 이동 실패", None

    time.sleep(0.3)
    g = arm.read_servos()[5]
    margin = sort_l2.EMPTY_MARGIN_CLS.get(o_eff["cls"], sort_l2.EMPTY_MARGIN)
    if g is not None and g >= grip - margin:
        arm.gripper(arm.GRIP_OPEN)
        sort_l2.diag_log(o_eff, box, z, grip, roll, rnd, False, "빈손", g, src="agent")
        return False, "빈손 감지 (그리퍼 %d / 닫는 값 %d)" % (g, grip), None
    sort_l2.diag_log(o_eff, box, z, grip, roll, rnd, True, "들어 올림", g, src="agent")
    g0 = arm.LAST_PICK.get("g_close")
    slipped = g is not None and g0 is not None and g - g0 >= SLIP_DEG
    if slipped:
        print("[미끄러짐] 쥔 직후 그리퍼 %d -> 들어 올린 뒤 %d : 물체가 집게 안에서 처짐 -> 놓는 높이 +%.0f mm"
              % (g0, g, SLIP_RAISE))

    # 2026-12-04: 놓을 자리에 팔이 안 닿으면 (예: 병을 세 번째 자리 25,-215 에) 쥔 채로 실패를 돌려줘
    # 관측 자세로 가는 길에 아무 데나 떨어뜨렸다 (sim). -> 다음 자리, 조금 높게 순서로 닿는 자리를 찾고,
    # 그래도 없으면 집은 자리에 도로 내려놓는다.
    slots = DROP_ZONES[box]
    start = SLOT_COUNTS[box] % len(slots)
    drop_z0 = z + sort_l2.DROP_ABOVE + (SLIP_RAISE if slipped else 0.0)
    # 2026-12-04: 컵은 로봇 쪽 벽을 잡으므로 컵 가운데가 잡은 점보다 윗반지름만큼 바깥에 있다 (sim: 35mm 바깥에 떨어짐)
    # -> 놓는 점을 그만큼 로봇 쪽으로 당겨 컵 가운데가 자리에 오게 한다
    cup_r = float(o_eff["cup"].get("r_top", 0.0)) if cg and o_eff.get("cup") else 0.0

    def _slot_xy(i):
        sx, sy = slots[i]
        if cup_r:
            rr = math.hypot(sx, sy) or 1.0
            sx, sy = sx - sx / rr * cup_r, sy - sy / rr * cup_r
        return sx, sy
    chosen = None
    for dz in (0.0, 15.0, 30.0):
        for k in range(len(slots)):
            idx = (start + k) % len(slots)
            sx, sy = _slot_xy(idx)
            plan, _ = arm.plan_xyz(sx, sy, drop_z0 + dz, roll)
            if plan is not None:
                chosen = (idx, k, sx, sy, drop_z0 + dz, plan)
                break
        if chosen:
            break
    if chosen is None:
        _put_back(gx, gy, z, roll, slipped)
        return False, "놓을 자리(%s) 모두 팔이 닿지 않음 -> 집은 자리에 도로 놓음" % box, None
    slot_idx, skipped, dx, dy, drop_z, drop_plan = chosen
    if skipped or drop_z != drop_z0:
        print("[놓기] %s 슬롯#%d 대신 #%d, 높이 +%.0f mm" % (box, start, slot_idx, drop_z - drop_z0))
    SLOT_COUNTS[box] += skipped          # 건너뛴 자리만큼 번호를 넘긴다 (성공하면 호출한 쪽에서 +1)
    drop_s1 = drop_plan[0][0]
    cur_s1 = arm._last[0]
    if arm.LAST_PICK.get("carry_ok") is False:         # 2026-12-05: 어깨가 운반 높이로 못 올라감 -> 그 자리에서 내려놓기
        _put_back(gx, gy, z, roll, slipped, from_here=True)
        arm.move_pose_checked(arm.LOOK, 1500)
        return False, "운반 자세로 못 올라감 (어깨 힘 부족) -> 제자리에 내려놓음", None
    arm.move_pose([cur_s1, arm.CARRY_S2, 0, 55, 90])
    if not arm.ensure_pose([cur_s1, arm.CARRY_S2, 0, 55, 90]):     # 2026-12-04: 안 올라간 채 밑판을 돌리면 물체를 끌고 감
        _put_back(gx, gy, z, roll, slipped)
        arm.move_pose_checked(arm.LOOK, 1500)
        return False, "운반 자세로 못 올라감 (서보 도착 확인 실패) -> 제자리에 내려놓음", None
    arm.move_pose([drop_s1, arm.CARRY_S2, 0, 55, 90])
    if not arm.move_xyz(dx, dy, drop_z, roll):
        _put_back(gx, gy, z, roll, slipped)
        return False, "놓을 자리(%s: %d,%d) 이동 실패 -> 집은 자리에 도로 놓음" % (box, dx, dy), [dx, dy]

    arm.gripper(arm.GRIP_OPEN)
    # 2026-12-04: 놓은 뒤 바로 크레인 자세로 가면 손가락이 병을 쓸고 지나감 -> 대기(1.2초), 곧게 들기, 천천히 복귀
    time.sleep(1.2)   # 0.4 초는 손가락이 덜 열린 채 들어 올려 병을 끌고 감 (sim 라벨 병 0/3 -> 1.2 초 2/3)
    if not arm.move_vertical(dx, dy, drop_z, drop_z + 50, drop_plan[1], steps=3, roll=roll):
        arm.move_xyz(dx, dy, drop_z + 50, roll)     # 같은 기울기로 못 들면 기울기 자유로 위로
    arm.move_pose([drop_s1, arm.CARRY_S2, 0, 55, 90], 1500)
    if sort_l2.effective_cls(o_eff) == "cup" and o.get("x") is not None and o.get("y") is not None:
        # 종이컵(정상·불량)은 벽이 얇아 서보 각도로 빈손 판별이 부정확 -> LOOK 복귀 후 원래 자리에 컵이 남았는지 카메라로 확인
        arm.move_pose_checked(arm.LOOK, 1500)
        try:
            after_objs = detect_bridge.detect(settle=0.4, frames=2)
            still_there = any(
                a.get("x") is not None and a.get("y") is not None
                and a.get("cls") in ("cup", "defective")
                and math.hypot(a["x"] - o["x"], a["y"] - o["y"]) <= 60.0
                for a in after_objs
            )
            if still_there:
                sort_l2.diag_log(o_eff, box, z, grip, roll, rnd, False, "종이컵 제자리 잔류(파지 실패)", g, src="agent")
                return False, "종이컵 파지 실패 감지 (원래 자리에 그대로 남아있음)", None
        except Exception as e:
            print("[종이컵 확인] 재관측 오류(무시):", e)
    return True,"%s 슬롯#%d (%d, %d) 완료 (그리퍼 %s)" % (box, slot_idx, dx, dy, g), [dx, dy]


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


class AgentHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("[jetson_agent] " + (fmt % args), flush=True)

    def _send_json(self, status_code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path in ("/", "/health"):
            host_only = (self.headers.get("Host") or "127.0.0.1:5001").split(":")[0]
            self._send_json(200, {
                "ok": True,
                "service": "DOFBOT L3~L5 Jetson Control Agent",
                "camera_stream": "http://%s:5000" % host_only,
                "hardware_available": arm._arm is not None,
                "look_pose": arm.LOOK,
                "slot_counts": dict(SLOT_COUNTS),
                "boxes": list(DROP_ZONES.keys()),
            })
            return

        if parsed.path == "/fast_state":
            try:
                self._send_json(200, fast_state())
            except Exception as e:
                self._send_json(500, {"ok": False, "error": str(e)})
            return

        if parsed.path == "/observe":
            move_look = qs.get("look", ["0"])[0] == "1"
            want_img = qs.get("image", ["1"])[0] != "0"
            want_crops = qs.get("crops", ["1"])[0] != "0"
            want_top = TOP_CHECK and qs.get("topcheck", ["1"])[0] != "0"
            want_side = ("L", "R") if (SIDE_SCAN and qs.get("side", ["1"])[0] != "0") else ()
            try:
                with _ARM_LOCK:
                    objs, img_b64 = observe_scene(
                        move_to_look=move_look, include_image=want_img, include_crops=want_crops,
                        top_check=want_top, side_scan=want_side
                    )
                    if want_top:
                        _remember_judged(objs)
                    if move_look:
                        _POSE_KNOWN[0] = True
                if want_side:
                    _publish_agent_scene(objs, "관측")
                else:   # 옆 시선 없는 관측은 옆 물체를 못 보므로 직전 목록과 합친다 (번호 고정일 때)
                    _publish_agent_scene(_scene_after_execute(objs, None, False), "빠른 관측")
                self._send_json(200, {
                    "ok": True,
                    "objects": objs,
                    "image_b64": img_b64,
                    "slot_counts": dict(SLOT_COUNTS),
                })
            except Exception as e:
                self._send_json(500, {"ok": False, "error": str(e)})
            return

        if parsed.path == "/scene_state":
            # (12/5) 마지막 물체 목록. after=번호 & boot=부팅값 을 주면 바뀔 때까지 최대 wait 초 기다렸다 응답 (팔 잠금 안 씀)
            try:
                after = int(qs.get("after", ["-1"])[0])
            except ValueError:
                after = -1
            boot = qs.get("boot", [""])[0]
            try:
                wait = max(0.0, min(30.0, float(qs.get("wait", ["0"])[0])))
            except ValueError:
                wait = 0.0
            with _SCENE_COND:
                if wait > 0 and boot == _SCENE["boot"] and _SCENE["ver"] <= after:
                    _SCENE_COND.wait_for(lambda: _SCENE["ver"] > after, timeout=wait)
                snap = dict(_SCENE)
            self._send_json(200, dict(snap, ok=True, id_registry=bool(ID_REGISTRY and _REG is not None)))
            return

        if parsed.path == "/servos":
            # 웹 UI 수동 제어용 서보 각도 읽기. 팔이 움직이는 중이면 I2C 충돌을 피해 마지막 명령값만 돌려준다.
            if not _ARM_LOCK.acquire(timeout=0.3):
                self._send_json(200, {"ok": True, "busy": True, "angles": None, "commanded": list(arm._last)})
                return
            try:
                angles = arm.read_servos() if arm._arm is not None else None
            finally:
                _ARM_LOCK.release()
            self._send_json(200, {"ok": True, "busy": False, "angles": angles, "commanded": list(arm._last),
                                  "pose_known": _POSE_KNOWN[0],
                                  "min": list(arm.K.SERVO_MIN), "max": list(arm.K.SERVO_MAX),
                                  "look": list(arm.LOOK), "home": list(HOME_POSE),
                                  "grip_open": arm.GRIP_OPEN, "grip_close": arm.GRIP_CLOSE})
            return

        self._send_json(404, {"ok": False, "error": "Not found: %s" % parsed.path})

    def _manual(self, fn, partial=False):
        """웹 UI 수동 제어 공통: 팔 잠금(다른 동작 중이면 거부) -> 실행 -> 현재 명령 각도 반환.
        partial=True(관절 하나·그리퍼): 나머지 관절은 _last 값을 그대로 다시 보내므로, 먼저 실제 각도로 맞춘다.
        실제 각도를 못 읽은 관절이 있고 아직 전체 자세를 보낸 적이 없으면 거부한다
        (예: 시작 직후 3번 서보 None -> _last 기본값 90 으로 가정 -> 갑자기 0->90 으로 튀는 사고 방지)."""
        if not _ARM_LOCK.acquire(timeout=0.5):
            self._send_json(409, {"ok": False, "error": "로봇이 다른 동작 중입니다"})
            return
        try:
            if partial and arm._arm is not None:
                now = arm.read_servos()
                unknown = []
                for i in range(5):
                    if now[i] is not None:
                        arm._last[i] = now[i]
                    elif not _POSE_KNOWN[0]:
                        unknown.append(i + 1)
                if unknown:
                    raise ValueError("서보 %s 각도를 읽을 수 없어 위험합니다. 먼저 '관측 자세'나 '기본 자세' 버튼으로 전체 자세를 정해 주세요"
                                     % ",".join(str(u) for u in unknown))
            fn()
            self._send_json(200, {"ok": True, "commanded": list(arm._last)})
        except ValueError as e:
            self._send_json(400, {"ok": False, "error": str(e)})
        except Exception as e:
            self._send_json(500, {"ok": False, "error": str(e)})
        finally:
            _ARM_LOCK.release()

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            req = self._read_json()
        except Exception as e:
            self._send_json(400, {"ok": False, "error": "잘못된 JSON 요청: %s" % e})
            return

        # ---- 웹 UI 수동 제어 (2026-12-04 추가) ----
        if parsed.path == "/servo":
            # {"id": 1~6, "angle": deg} : 관절 하나만 이동 (나머지는 마지막 명령값 유지, dofbot_arm._send 의 범위 검사 사용)
            def _do():
                sid = int(req.get("id", 0))
                ang = float(req.get("angle"))
                if not 1 <= sid <= 6:
                    raise ValueError("서보 번호는 1~6")
                s6 = list(arm._last)
                s6[sid - 1] = ang
                arm._send(s6, 600 if sid == 6 else None)
            self._manual(_do, partial=True)
            return
        if parsed.path == "/gripper":
            # {"state": "open" | "close"}
            def _do():
                st = req.get("state")
                if st not in ("open", "close"):
                    raise ValueError("state 는 open 또는 close")
                arm.gripper(arm.GRIP_OPEN if st == "open" else arm.GRIP_CLOSE)
            self._manual(_do, partial=True)
            return
        if parsed.path == "/pose":
            # {"name": "look" | "home"}
            def _do():
                name = req.get("name")
                if name not in ("look", "home"):
                    raise ValueError("name 은 look 또는 home")
                arm.move_pose(arm.LOOK if name == "look" else HOME_POSE)
                _POSE_KNOWN[0] = True
            self._manual(_do)
            return

        if parsed.path == "/reset_slots":
            with _ARM_LOCK:
                for k in SLOT_COUNTS:
                    SLOT_COUNTS[k] = 0
                id_cleared = 0
                if _REG is not None:
                    id_cleared = len(_REG.snapshot())
                    _REG.reset()
                    _ID_SHAPE.clear()
            print("[ID] 새 판으로 초기화: 번호 기록 %d개 비움" % id_cleared)
            _publish_agent_scene([], "새 판으로 초기화", reset=True)
            self._send_json(200, {"ok": True, "slot_counts": dict(SLOT_COUNTS), "id_cleared": id_cleared,
                                  "id_registry": bool(ID_REGISTRY and _REG is not None)})
            return

        if parsed.path == "/execute_step":
            target_cls = req.get("cls")
            real_cls = req.get("real_cls")
            target_id = req.get("id")
            box = req.get("box")
            exp_x = req.get("x")
            exp_y = req.get("y")
            reobserve = bool(req.get("reobserve", True))
            z_offset = float(req.get("z_offset", 0.0) or 0.0)
            match_radius = float(req.get("match_radius", MAX_MATCH_DIST_MM) or MAX_MATCH_DIST_MM)

            if not target_cls or box not in DROP_ZONES:
                self._send_json(400, {"ok": False, "error": "cls 또는 box 파라미터 오류"})
                return

            try:
                with _ARM_LOCK:
                    arm.move_pose_checked(arm.LOOK)
                    _POSE_KNOWN[0] = True
                    if reobserve:
                        # (12/5 저녁) 번호로 찾기는 판정 방식과 따로: 번호 기록만 켜져 있어도 번호로 찾는다
                        by_id = bool(ID_REGISTRY and _REG is not None) and target_id is not None
                        first_new_id = _REG._next if by_id else 0
                        fresh_objs, _ = observe_scene(move_to_look=False, include_image=False, include_crops=False,
                                                      side_scan=_sides_for(exp_x, exp_y) if SIDE_SCAN else ())
                        if not _id_judge_on():
                            _apply_judged(fresh_objs)   # ID_JUDGE 면 판정 기록이 같은 일을 함
                        target = _find_by_id(fresh_objs, target_id) if by_id else None
                        if target is None and by_id:
                            target = _handover_target(fresh_objs, target_id, target_cls, real_cls, exp_x, exp_y, first_new_id)
                        # (12/7) 번호도 못 찾고 이어받을 새 물체도 없으면, 종류로 찾기 전에 좌우를 모두 본다
                        #   (옮겨진 물체가 정면 화면 밖이면 종류로 찾기가 화면 안의 같은 종류 다른 물체를 집음, sim 확인)
                        if target is None and by_id and ID_HANDOVER and SIDE_SCAN:
                            time.sleep(0.4)
                            fresh_objs, _ = observe_scene(move_to_look=False, include_image=False, include_crops=False,
                                                          side_scan=("L", "R"))
                            target = _find_by_id(fresh_objs, target_id)
                            if target is None:
                                target = _handover_target(fresh_objs, target_id, target_cls, real_cls, exp_x, exp_y,
                                                          first_new_id)
                        if target is None:
                            target = _find_nearest_reachable(
                                fresh_objs, target_cls, exp_x, exp_y, max_dist=match_radius, alt_cls=real_cls
                            )
                        if target is None:
                            time.sleep(0.4)
                            fresh_objs, _ = observe_scene(move_to_look=False, include_image=False, include_crops=False,
                                                          side_scan=("L", "R") if SIDE_SCAN else ())   # 못 찾으면 좌우 모두
                            if not _id_judge_on():
                                _apply_judged(fresh_objs)
                            target = _find_by_id(fresh_objs, target_id) if by_id else None
                            if target is None and by_id:
                                target = _handover_target(fresh_objs, target_id, target_cls, real_cls, exp_x, exp_y,
                                                          first_new_id)
                            if target is None:
                                target = _find_nearest_reachable(
                                    fresh_objs, target_cls, exp_x, exp_y, max_dist=match_radius, alt_cls=real_cls
                                )
                        if target is None:
                            self._send_json(200, {
                                "ok": False,
                                "note": "재관측 시 %s(예상 %.0f, %.0f) 물체를 찾지 못했거나 닿지 않음"
                                        % (target_cls, exp_x or 0, exp_y or 0),
                            })
                            return
                    else:
                        target = req.get("object")
                        if not target:
                            self._send_json(400, {"ok": False, "error": "reobserve=false 일 때 object 필요"})
                            return

                    if not reobserve:
                        fresh_objs = []
                    ok, note, drop_xy = pick_and_place_to_box(target, box, z_offset=z_offset, real_cls=real_cls)
                    arm.move_pose_checked(arm.LOOK, 1500)
                    _log_execution(target["cls"], target.get("score", 0.0), target["x"], target["y"], box, ok, note)
                    if ok:
                        SLOT_COUNTS[box] += 1
                        _forget_judged(target["x"], target["y"])
                        if ID_REGISTRY and _REG is not None:
                            try:
                                oid = target.get("id")
                                if oid is None or oid >= ID_TEMP_BASE or _REG.get(oid) is None:
                                    oid = _REG.find_near(target["x"], target["y"])
                                if oid is not None:
                                    _REG.mark_moved(oid)
                            except Exception as e:
                                print("[ID] 옮김 기록 오류:", e)

                    _publish_agent_scene(_scene_after_execute(fresh_objs, target, ok),
                                         ("집기 성공 #%s" % target.get("id")) if ok else ("집기 실패 #%s" % target.get("id")))
                    self._send_json(200, {
                        "ok": ok,
                        "note": note,
                        "matched_cls": target["cls"],
                        "matched_id": target.get("id"),
                        "matched_xy": [target["x"], target["y"]],
                        "drop_xy": drop_xy,
                        "slot_counts": dict(SLOT_COUNTS),
                    })
            except Exception as e:
                try:
                    arm.move_pose_checked(arm.LOOK)
                except Exception:
                    pass
                self._send_json(500, {"ok": False, "error": str(e)})
            return

        self._send_json(404, {"ok": False, "error": "Not found: %s" % parsed.path})


def main():
    ap = argparse.ArgumentParser(description="Jetson DOFBOT L3~L5 HTTP Control Agent")
    ap.add_argument("--host", default="0.0.0.0", help="바인딩 주소 (기본: 0.0.0.0)")
    ap.add_argument("--port", type=int, default=5001, help="포트 번호 (기본: 5001)")
    args = ap.parse_args()

    srv = ThreadingHTTPServer((args.host, args.port), AgentHandler)
    print("=" * 60)
    print("[Jetson Agent] DOFBOT L3~L5 제어 서버 시작: http://%s:%d" % (args.host, args.port))
    print("  - 하드웨어 연결 여부 : %s" % ("연결됨 (실제 구동 가능)" if arm._arm is not None else "DRY-RUN (Arm_Lib 없음)"))
    print("  - 관측 자세 (LOOK)   : %s" % (arm.LOOK,))
    print("  - 지원 구역 (BOXES)  : %s" % (list(DROP_ZONES.keys()),))
    print("  - 종료하려면 Ctrl+C")
    print("=" * 60, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[Jetson Agent] 종료합니다.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
