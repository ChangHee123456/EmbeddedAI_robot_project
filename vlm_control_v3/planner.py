# -*- coding: utf-8 -*-
"""L3~L5 작업 계획기 (Planner): 장면(objects + 카메라 영상) + 자연어 명령 -> 검증된 JSON 계획.

- 명령에 외관/불량 조건이 있으면 inspector.py 를 자동 호출해 물체별 확대(Crop) 불량 상태 선행 판정
- validator.validate() 로 의미·도달 가능성 검증
- 검증 실패 시 오류 사유를 붙여 최대 1회 자동 재요청 (13주차 강의안 코드 5 원칙)
- 모든 호출 이력을 logs/l3_calls.jsonl 에 기록 (강의안 50p 평가/디버깅 표 작성용)
"""
import json
import os
import time

from domain_config import LABEL_KO, format_vocab_for_prompt
from gemini_client import ask_gemini, is_ollama_alive
from inspector import inspect_scene_objects, needs_visual_inspection
from planner_local import make_local_plan
from validator import validate

HERE = os.path.dirname(os.path.abspath(__file__))
SYSTEM_PROMPT_PATH = os.path.join(HERE, "system_prompt.txt")
SCHEMA_PATH = os.path.join(HERE, "plan_schema.json")
LOG_DIR = os.path.join(HERE, "logs")


def _load_resources():
    with open(SYSTEM_PROMPT_PATH, "r", encoding="utf-8") as f:
        system_prompt = f.read().strip() + "\n\n" + format_vocab_for_prompt()
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        schema = json.load(f)
    return system_prompt, schema


def slim_objects_for_prompt(objects):
    """LLM에 넘길 깔끔한 장면 요약 목록 (불필요한 픽셀 소수점 등을 제거해 토큰 절약 및 혼동 방지)."""
    out = []
    for o in objects:
        eff_real = o.get("real_cls") or o.get("shape")
        item = {
            "id": o["id"],
            "cls": o["cls"],
            "label_ko": (
                LABEL_KO.get(eff_real, o.get("label_ko") or LABEL_KO.get(o["cls"], o["cls"]))
                if o["cls"] == "defective" and eff_real
                else (o.get("label_ko") or LABEL_KO.get(o["cls"], o["cls"]))
            ),
            "x": o.get("x"),
            "y": o.get("y"),
            "pos_hint": o.get("pos_hint", ""),
            "reachable": bool(o.get("reachable", True)),
        }
        if eff_real:
            item["real_cls"] = eff_real
        if o.get("condition_ko"):
            item["condition_ko"] = o["condition_ko"]
        elif o["cls"] == "defective":
            item["condition_ko"] = "불량품"
        if o.get("defect_kinds"):
            item["defect_kinds"] = o["defect_kinds"]
        if "has_cap" in o and o["has_cap"] is not None:
            item["has_cap"] = bool(o["has_cap"])
        if "has_label" in o and o["has_label"] is not None:
            item["has_label"] = bool(o["has_label"])
        if o.get("inspect_reason"):
            item["inspect_reason"] = o["inspect_reason"]
        if not item["reachable"] and o.get("unreachable_reason"):
            item["unreachable_reason"] = o["unreachable_reason"]
        out.append(item)
    return out


def _call_once(prompt_command, slim_scene_str, image_b64, system_prompt, schema, provider=None, model=None):
    user_text = "장면(objects): %s\n명령: %s" % (slim_scene_str, prompt_command)
    raw_text, meta = ask_gemini(
        user_text=user_text,
        system_prompt=system_prompt,
        schema=schema,
        image_b64=image_b64,
        provider=provider,
        model=model,
        temperature=0.0,
    )
    try:
        plan = json.loads(raw_text)
    except ValueError as e:
        return None, ["JSON 파싱 실패: %s" % e], meta
    return plan, [], meta


def _append_log(record):
    try:
        if not os.path.isdir(LOG_DIR):
            os.makedirs(LOG_DIR)
        log_path = os.path.join(LOG_DIR, "l3_calls.jsonl")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass


def make_plan(command, objects, image_b64=None, provider=None, model=None, force_inspect=False):
    """자연어 명령과 장면 물체 목록을 받아 (plan, errs, meta)를 반환한다.
    - provider='local' 이면 즉시 0.01초 오프라인 규칙 계획기 사용
    - 클라우드 API 장애(타임아웃/네트워크/429/503) 발생 시 자동으로 Ollama -> 로컬 규칙 계획기로 폴백!
    """
    pref = (provider or os.environ.get("VLM_PROVIDER") or "auto").strip().lower()
    if pref == "local":
        plan, meta = make_local_plan(command, objects)
        errs = validate(plan, objects)
        _append_log({
            "t": round(time.time(), 3), "time_str": time.strftime("%Y-%m-%d %H:%M:%S"),
            "command": command, "has_image": False,
            "objects": slim_objects_for_prompt(objects), "plan": plan,
            "errors": errs, "retried": False, "meta": meta,
        })
        return plan, errs, meta

    already_inspected = any(o.get("inspected") or o.get("defect_kinds") for o in objects)
    has_crops = any(o.get("crop_b64") for o in objects)
    if pref != "ollama" and has_crops and not already_inspected and (force_inspect or needs_visual_inspection(command, objects)):
        print("  [L5 외관 검사원 실행] 물체별 확대(Crop) 사진으로 뚜껑·라벨·형상 상태를 판정합니다...", flush=True)
        try:
            inspect_scene_objects(objects, provider=provider, model=model)
            for o in objects:
                if o.get("inspected"):
                    print("    - id=%d: %s(%s) -> %s | %s" % (
                        o["id"], o.get("real_cls", o["cls"]), o.get("label_ko", ""),
                        o.get("condition_ko", ""), o.get("inspect_reason", "")
                    ), flush=True)
        except Exception as e:
            print("  [외관 검사 폴백] 클라우드 검사 실패(%s) -> YOLO defective+형상 정보로 계속 진행합니다." % e, flush=True)

    system_prompt, schema = _load_resources()
    slim_objs = slim_objects_for_prompt(objects)
    slim_scene_str = json.dumps(slim_objs, ensure_ascii=False)

    try:
        plan, parse_errs, meta = _call_once(
            command, slim_scene_str, image_b64, system_prompt, schema, provider=provider, model=model
        )
        errs = parse_errs if parse_errs else validate(plan, objects)
        retried = False

        if errs:
            retried = True
            retry_cmd = "%s\n[이전 계획의 검증 오류 - 반드시 수정해서 다시 계획할 것]: %s" % (
                command, "; ".join(errs)
            )
            plan2, parse_errs2, meta2 = _call_once(
                retry_cmd, slim_scene_str, image_b64, system_prompt, schema, provider=provider, model=model
            )
            errs2 = parse_errs2 if parse_errs2 else validate(plan2, objects)
            total_latency = round(meta["latency_s"] + meta2["latency_s"], 3)
            meta2["latency_s"] = total_latency
            meta2["retried"] = True
            meta2["first_errors"] = errs
            plan, errs, meta = plan2, errs2, meta2
        else:
            meta["retried"] = False
    except Exception as cloud_err:
        print("  [로컬 자동 폴백] 클라우드 API 장애(%s) -> 로컬 모드로 즉시 전환합니다!" % cloud_err, flush=True)
        plan, errs, meta, retried = None, ["fallback"], {}, False
        # 1순위: 0.00초 규칙 기반 로컬 계획기 (경진대회 검증 100%, Ollama보다 빠르고 정확)
        print("  [로컬 자동 폴백 1순위] 0.01초 규칙 기반 로컬 계획기(planner_local.py) 실행!", flush=True)
        plan, meta = make_local_plan(command, objects)
        errs = validate(plan, objects)
        meta["fallback_from"] = str(cloud_err)
        # 2순위: 규칙 계획기 검증 실패 시에만 Ollama 로컬 LLM 보조 시도
        if errs and pref != "ollama" and is_ollama_alive(timeout=1.0):
            try:
                print("  [로컬 자동 폴백 2순위] Ollama 로컬 모델 보조 호출 중...", flush=True)
                plan_o, pe_o, meta_o = _call_once(
                    command, slim_scene_str, None, system_prompt, schema, provider="ollama", model=None
                )
                errs_o = pe_o if pe_o else validate(plan_o, objects)
                if not errs_o:
                    meta_o["fallback_from"] = str(cloud_err)
                    meta_o["retried"] = False
                    plan, errs, meta = plan_o, errs_o, meta_o
            except Exception as ollama_err:
                print("  [Ollama 보조 폴백 실패] %s" % ollama_err, flush=True)

    _append_log({
        "t": round(time.time(), 3),
        "time_str": time.strftime("%Y-%m-%d %H:%M:%S"),
        "command": command,
        "has_image": bool(image_b64),
        "objects": slim_objs,
        "plan": plan,
        "errors": errs,
        "retried": retried,
        "meta": meta,
    })
    return plan, errs, meta
