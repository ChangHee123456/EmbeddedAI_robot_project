# -*- coding: utf-8 -*-
"""통합 클라우드 VLM 클라이언트 (Gemini / OpenAI / Claude 지원, 외부 패키지 불필요).

업체마다 호출 URL과 JSON 필드 모양이 조금씩 다르지만(13주차 강의안 40p),
이 파일이 차이를 흡수해 주므로 .env 에 API 키만 넣으면 동일한 코드로 동작한다.
Python 3.6 ~ 3.15 표준 라이브러리만 사용.
"""
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))

DEFAULT_MODELS = {
    "gemini": "gemini-3.5-flash-lite",
    "openai": "gpt-4o-mini",
    "claude": "claude-sonnet-4-5",
    "ollama": "qwen2.5:3b",
}


def _has_any_api_key():
    for k in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        val = os.environ.get(k, "").strip()
        if val and not val.startswith("여기에_"):
            return True
    return False


def _parse_env_text(text):
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        if k and (k not in os.environ or not os.environ[k]):
            os.environ[k] = v


def _load_env_file(p):
    if not p or not os.path.isfile(p):
        return False
    try:
        with open(p, "r", encoding="utf-8") as f:
            _parse_env_text(f.read())
        return True
    except Exception:
        return False


_SSH_ENV_TRIED = False


def _load_env_via_ssh(host=None):
    """Windows 드라이브 연결이 없는 팀원 PC에서 기존 SSH 설정(ssh nano)으로 Jetson .env를 메모리로 읽어온다."""
    global _SSH_ENV_TRIED
    if _SSH_ENV_TRIED:
        return False
    _SSH_ENV_TRIED = True
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=2", "-o", "StrictHostKeyChecking=accept-new"]
    if host:
        cmd += ["-o", "HostName=%s" % host]
    cmd += ["nano", "cat ~/work/vla/ctrl/.env"]
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3)
        if r.returncode == 0 and r.stdout:
            _parse_env_text(r.stdout.decode("utf-8", errors="ignore"))
            return _has_any_api_key()
    except Exception:
        pass
    return False


def load_env(env_path=None):
    """간단한 .env 로더 (python-dotenv 없이 동작).
    1) 로컬 .env -> 2) SSHFS 마운트 드라이브(Z:~D:) -> 3) SSH(ssh nano) 순으로 Jetson .env를 자동 탐색한다.
    """
    if env_path:
        _load_env_file(env_path)
        return

    for p in (os.path.join(os.getcwd(), ".env"), os.path.join(HERE, ".env")):
        _load_env_file(p)
    if _has_any_api_key():
        return

    # Windows SSHFS 네트워크 드라이브 자동 탐색 (Z: -> D:)
    if os.name == "nt":
        for code in range(ord("Z"), ord("C"), -1):
            cand = "%s:\\work\\vla\\ctrl\\.env" % chr(code)
            try:
                if os.path.isfile(cand):
                    _load_env_file(cand)
                    if _has_any_api_key():
                        return
            except Exception:
                continue
    else:
        _load_env_file(os.path.expanduser("~/work/vla/ctrl/.env"))
        if _has_any_api_key():
            return

    # 드라이브 연결 없이 VS Code / SSH만 쓰는 팀원 PC: ssh nano 로 Jetson .env 자동 로드 (최대 2초, 1회만 시도)
    jetson_host = None
    settings_p = os.path.join(os.path.dirname(HERE), "webui_v2", "settings.json")
    if os.path.isfile(settings_p):
        try:
            u = json.load(open(settings_p, "r", encoding="utf-8")).get("jetson_url", "")
            if "://" in u:
                jetson_host = u.split("://", 1)[1].split("/", 1)[0].split(":", 1)[0]
        except Exception:
            pass
    _load_env_via_ssh(host=jetson_host)


def _clean_key(env_name):
    val = os.environ.get(env_name, "").strip()
    if not val or val.startswith("여기에_"):
        return ""
    return val


def resolve_provider(provider=None):
    """사용할 업체(gemini/openai/claude)와 API 키를 결정한다."""
    load_env()
    pref = (provider or os.environ.get("VLM_PROVIDER") or "auto").strip().lower()
    key_map = {
        "gemini": _clean_key("GEMINI_API_KEY"),
        "openai": _clean_key("OPENAI_API_KEY"),
        "claude": _clean_key("ANTHROPIC_API_KEY"),
    }
    if pref == "ollama":
        return "ollama", "ollama"
    if pref in ("gemini", "openai", "claude"):
        if not key_map[pref]:
            raise RuntimeError(
                "%s 선택됨 -> z:\\work\\vla\\ctrl\\.env 파일에 해당 API 키를 입력해 주세요." % pref.upper()
            )
        return pref, key_map[pref]

    for p in ("gemini", "openai", "claude"):
        if key_map[p]:
            return p, key_map[p]

    raise RuntimeError(
        "설정된 API 키가 없습니다!\n"
        "  z:\\work\\vla\\ctrl\\.env 파일을 열어 아래 중 하나에 키를 붙여넣고 저장(Ctrl+S)하세요:\n"
        "    GEMINI_API_KEY=...\n"
        "    OPENAI_API_KEY=...\n"
        "    ANTHROPIC_API_KEY=..."
    )


def _to_standard_json_schema(schema):
    """Gemini 대문자 타입(OBJECT, STRING 등) 스키마를 OpenAI/Claude 호환 표준 JSON Schema로 변환."""
    if not isinstance(schema, dict):
        return schema
    out = {}
    for k, v in schema.items():
        if k == "type" and isinstance(v, str):
            out[k] = v.lower()
        elif k == "properties" and isinstance(v, dict):
            out[k] = {pk: _to_standard_json_schema(pv) for pk, pv in v.items()}
        elif k == "items":
            out[k] = _to_standard_json_schema(v)
        else:
            out[k] = v
    if out.get("type") == "object":
        out["additionalProperties"] = False
    return out


def _post_json(url, body, headers, timeout, label, retries=1):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    t0 = time.time()
    last_err = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
            return json.loads(raw), round(time.time() - t0, 3)
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            last_err = RuntimeError("%s HTTP %d 오류: %s" % (label, e.code, err_body[:500]))
            last_err.http_code = e.code
            last_err.retriable = e.code in (404, 408, 429, 500, 502, 503, 504)
            if e.code in (502, 503, 504) and attempt < retries:
                wait_s = 1.0 * (attempt + 1)
                print("  [대기] %s 서버 혼잡(%d) -> %.1f초 후 재시도..." % (label, e.code, wait_s), flush=True)
                time.sleep(wait_s)
                continue
            raise last_err
        except (socket.timeout, TimeoutError) as e:
            last_err = RuntimeError("%s 응답 시간 초과 (%s초 timeout)" % (label, timeout))
            last_err.http_code = 408
            last_err.retriable = True
            raise last_err
        except urllib.error.URLError as e:
            is_to = isinstance(getattr(e, "reason", None), (socket.timeout, TimeoutError))
            last_err = RuntimeError("%s 연결 실패/시간초과: %s" % (label, e.reason))
            last_err.http_code = 408 if is_to else None
            last_err.retriable = True
            if not is_to and attempt < retries:
                time.sleep(0.8)
                continue
            raise last_err
    raise last_err


_CACHED_GEMINI_MODELS = None


def list_gemini_models(api_key=None):
    """계정에서 generateContent 를 지원하는 Gemini 모델 목록을 조회한다."""
    global _CACHED_GEMINI_MODELS
    if _CACHED_GEMINI_MODELS is not None:
        return list(_CACHED_GEMINI_MODELS)
    if not api_key:
        _, api_key = resolve_provider("gemini")
    url = "https://generativelanguage.googleapis.com/v1beta/models"
    req = urllib.request.Request(url, headers={"x-goog-api-key": api_key}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        names = []
        skip_tokens = ("tts", "image", "imagen", "veo", "embedding", "aqa", "audio",
                       "live", "computer-use", "robotics", "1.5", "2.0", "2.5", "preview")
        for m in data.get("models") or []:
            methods = m.get("supportedGenerationMethods") or []
            raw_name = m.get("name", "")
            if "generateContent" not in methods or not raw_name.startswith("models/gemini-"):
                continue
            short = raw_name.split("/", 1)[1]
            if any(tok in short.lower() for tok in skip_tokens):
                continue
            names.append(short)
        _CACHED_GEMINI_MODELS = names
    except Exception:
        _CACHED_GEMINI_MODELS = ["gemini-3.1-flash-lite", "gemini-3.8-flash"]
    return list(_CACHED_GEMINI_MODELS)


def _list_gemini_fallback_models(api_key, exclude):
    """계정에서 사용 가능한 다른 Gemini 모델(최신 flash-lite -> flash -> pro 순)을 정렬해 돌려준다."""
    all_models = list_gemini_models(api_key)

    def _rank(m):
        low = m.lower()
        if "flash-lite" in low or "lite" in low:
            tier = 0
        elif "flash" in low:
            tier = 1
        elif "pro" in low:
            tier = 2
        else:
            tier = 3
        return (tier, tuple(-ord(c) for c in m))

    cands = [m for m in all_models if m not in exclude]
    cands.sort(key=_rank)
    return cands


def _call_single_gemini_model(api_key, model_name, body, timeout, retries=0):
    url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model_name
    print("  -> Gemini 모델 호출 중: %s (최대 %d초 대기)..." % (model_name, timeout), flush=True)
    parsed, latency_s = _post_json(
        url, body,
        {"Content-Type": "application/json; charset=utf-8", "x-goog-api-key": api_key},
        timeout, "Gemini(%s)" % model_name, retries=retries,
    )
    candidates = parsed.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini 응답 후보 없음: %s" % json.dumps(parsed.get("promptFeedback", {}), ensure_ascii=False))
    cand = candidates[0]
    finish = cand.get("finishReason", "UNKNOWN")
    if finish not in ("STOP", "MAX_TOKENS"):
        raise RuntimeError("Gemini 비정상 종료 (finishReason=%s)" % finish)
    c_parts = (cand.get("content") or {}).get("parts") or []
    texts = [p["text"] for p in c_parts if "text" in p and not p.get("thought")]
    if not texts:
        texts = [p["text"] for p in c_parts if "text" in p]
    if not texts:
        raise RuntimeError("Gemini 응답 텍스트 없음")
    usage = parsed.get("usageMetadata") or {}
    return texts[-1], {
        "provider": "gemini",
        "model": model_name,
        "latency_s": latency_s,
        "finish_reason": finish,
        "prompt_tokens": usage.get("promptTokenCount"),
        "output_tokens": usage.get("candidatesTokenCount"),
    }


def _ask_gemini_impl(api_key, user_text, system_prompt, schema, image_b64, model, temperature, timeout, extra_parts=None):
    explicit_model = model or os.environ.get("GEMINI_MODEL")
    model_name = (explicit_model or DEFAULT_MODELS["gemini"]).strip()
    parts = []
    if extra_parts:
        for ep in extra_parts:
            if ep.get("type") == "image_b64" and ep.get("data"):
                parts.append({"inline_data": {"mime_type": "image/jpeg", "data": ep["data"]}})
            elif ep.get("type") == "text" and ep.get("text"):
                parts.append({"text": ep["text"]})
    if image_b64:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": image_b64}})
    parts.append({"text": user_text})

    # 주의: 혼잡 시간대에 responseSchema(제약 디코딩 문법 컴파일)를 함께 보내면
    # 구글 서버 큐에서 30~45초간 타임아웃이 걸리는 현상이 잦으므로,
    # 빠른 JSON 모드(responseMimeType="application/json") + 프롬프트 지시 + 파이썬 검증을 사용한다.
    sys_full = system_prompt or ""
    if schema is not None:
        props = schema.get("properties") or {}
        if "steps" in props and "status" in props:
            sys_full += (
                "\n\n[필수 JSON 출력 형식]\n"
                '반드시 {"status": "ok"|"clarify"|"refuse", '
                '"steps": [{"object_id": 정수, "box": "left"|"right"}], '
                '"message": "한국어 안내문"} 형태의 순수 JSON 객체 하나만 출력하라.'
            )
        else:
            sys_full += (
                "\n\n[필수 JSON 출력 스키마]\n"
                "반드시 아래 JSON 스키마를 정확히 만족하는 순수 JSON 객체 하나만 출력하라:\n"
                + json.dumps(_to_standard_json_schema(schema), ensure_ascii=False)
            )

    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": float(temperature),
            "responseMimeType": "application/json",
        },
    }
    if sys_full:
        body["systemInstruction"] = {"parts": [{"text": sys_full}]}

    per_try_timeout = min(int(timeout), 15) if not explicit_model else int(timeout)
    try:
        return _call_single_gemini_model(api_key, model_name, body, per_try_timeout, retries=0)
    except RuntimeError as primary_err:
        if explicit_model or not getattr(primary_err, "retriable", False):
            raise
        tried = {model_name}
        fallbacks = _list_gemini_fallback_models(api_key, exclude=tried)
        if fallbacks:
            print("  [안내] 계정 내 사용 가능 대체 모델 후보: %s" % (", ".join(fallbacks[:4]),), flush=True)
        for alt in fallbacks[:3]:
            tried.add(alt)
            print("  [자동 전환] %s 응답 지연/혼잡 -> '%s' 모델로 전환합니다..." % (model_name, alt), flush=True)
            try:
                text, meta = _call_single_gemini_model(api_key, alt, body, 20, retries=0)
                meta["fallback_from"] = model_name
                return text, meta
            except RuntimeError as alt_err:
                print("  [실패] %s: %s" % (alt, alt_err), flush=True)
                continue
        raise primary_err


def _ask_openai_impl(api_key, user_text, system_prompt, schema, image_b64, model, temperature, timeout, extra_parts=None):
    model_name = (model or os.environ.get("OPENAI_MODEL") or DEFAULT_MODELS["openai"]).strip()
    url = "https://api.openai.com/v1/chat/completions"
    msgs = []
    if system_prompt:
        msgs.append({"role": "system", "content": system_prompt})
    if extra_parts or image_b64:
        content = []
        for ep in (extra_parts or []):
            if ep.get("type") == "image_b64" and ep.get("data"):
                content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + ep["data"]}})
            elif ep.get("type") == "text" and ep.get("text"):
                content.append({"type": "text", "text": ep["text"]})
        if image_b64:
            content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image_b64}})
        content.append({"type": "text", "text": user_text})
    else:
        content = user_text
    msgs.append({"role": "user", "content": content})

    body = {"model": model_name, "messages": msgs, "temperature": float(temperature)}
    if schema is not None:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "robot_plan",
                "strict": True,
                "schema": _to_standard_json_schema(schema),
            },
        }
    else:
        body["response_format"] = {"type": "json_object"}

    parsed, latency_s = _post_json(
        url, body,
        {"Content-Type": "application/json; charset=utf-8", "Authorization": "Bearer " + api_key},
        timeout, "OpenAI",
    )
    choices = parsed.get("choices") or []
    if not choices:
        raise RuntimeError("OpenAI 응답 choices 없음")
    msg = choices[0].get("message") or {}
    if msg.get("refusal"):
        return json.dumps({"status": "refuse", "steps": [], "message": msg["refusal"]}, ensure_ascii=False), {
            "provider": "openai", "model": model_name, "latency_s": latency_s
        }
    usage = parsed.get("usage") or {}
    return msg.get("content", ""), {
        "provider": "openai",
        "model": model_name,
        "latency_s": latency_s,
        "finish_reason": choices[0].get("finish_reason"),
        "prompt_tokens": usage.get("prompt_tokens"),
        "output_tokens": usage.get("completion_tokens"),
    }


def _ask_claude_impl(api_key, user_text, system_prompt, schema, image_b64, model, temperature, timeout, extra_parts=None):
    model_name = (model or os.environ.get("ANTHROPIC_MODEL") or DEFAULT_MODELS["claude"]).strip()
    url = "https://api.anthropic.com/v1/messages"
    content = []
    for ep in (extra_parts or []):
        if ep.get("type") == "image_b64" and ep.get("data"):
            content.append({
                "type": "image",
                "source": {"type": "base64", "media_type": "image/jpeg", "data": ep["data"]},
            })
        elif ep.get("type") == "text" and ep.get("text"):
            content.append({"type": "text", "text": ep["text"]})
    if image_b64:
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64},
        })
    content.append({"type": "text", "text": user_text})

    body = {
        "model": model_name,
        "max_tokens": 1024,
        "temperature": float(temperature),
        "messages": [{"role": "user", "content": content}],
    }
    if system_prompt:
        body["system"] = system_prompt
    if schema is not None:
        body["tools"] = [{
            "name": "submit_plan",
            "description": "로봇 작업 계획을 지정된 JSON 스키마로 제출한다.",
            "input_schema": _to_standard_json_schema(schema),
        }]
        body["tool_choice"] = {"type": "tool", "name": "submit_plan"}

    parsed, latency_s = _post_json(
        url, body,
        {
            "Content-Type": "application/json; charset=utf-8",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        timeout, "Claude",
    )
    blocks = parsed.get("content") or []
    usage = parsed.get("usage") or {}
    meta = {
        "provider": "claude",
        "model": model_name,
        "latency_s": latency_s,
        "finish_reason": parsed.get("stop_reason"),
        "prompt_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
    }
    for b in blocks:
        if b.get("type") == "tool_use" and "input" in b:
            return json.dumps(b["input"], ensure_ascii=False), meta
    texts = [b.get("text", "") for b in blocks if b.get("type") == "text"]
    if not texts:
        raise RuntimeError("Claude 응답 내용 없음")
    return texts[-1], meta


def is_ollama_alive(timeout=1.0):
    """노트북에 Ollama 로컬 서버가 켜져 있는지 1초 이내로 빠르게 확인한다."""
    base = (os.environ.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
    req = urllib.request.Request(base + "/api/tags", method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _strip_json_fences(text):
    """LLM 답에 붙은 ```json ... ``` 표시를 떼고 글자만 돌려준다 (JSON 변환은 planner.py 가 함)."""
    s = (text or "").strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else ""
        s = s.rsplit("```", 1)[0]
    return s.strip()


def _ask_ollama_impl(user_text, system_prompt, schema, image_b64, model, temperature, timeout, extra_parts=None):
    base = (os.environ.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
    model_name = (model or os.environ.get("OLLAMA_MODEL") or DEFAULT_MODELS["ollama"]).strip()
    url = base + "/v1/chat/completions"

    sys_txt = (system_prompt or "").strip()
    if schema is not None:
        sys_txt += (
            '\n\n[출력 형식] 반드시 순수 JSON 객체만 출력하라: '
            '{"status":"ok"|"clarify"|"refuse","steps":[{"object_id":정수,"box":"left"|"right"}],"message":"한국어 한 문장"}'
        )

    msgs = []
    if sys_txt:
        msgs.append({"role": "system", "content": sys_txt})
    if image_b64 and ("vl" in model_name.lower() or "llava" in model_name.lower()):
        msgs.append({
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image_b64}},
                {"type": "text", "text": user_text},
            ],
        })
    else:
        msgs.append({"role": "user", "content": user_text})

    body = {
        "model": model_name,
        "messages": msgs,
        "temperature": float(temperature),
        "response_format": {"type": "json_object"},
    }
    parsed, latency_s = _post_json(
        url, body, {"Content-Type": "application/json; charset=utf-8"},
        min(timeout, 30), "Ollama", retries=0,
    )
    choices = parsed.get("choices") or []
    if not choices:
        raise RuntimeError("Ollama 응답 choices 없음")
    msg = choices[0].get("message") or {}
    usage = parsed.get("usage") or {}
    return _strip_json_fences(msg.get("content", "")), {
        "provider": "ollama",
        "model": model_name,
        "latency_s": latency_s,
        "finish_reason": choices[0].get("finish_reason"),
        "prompt_tokens": usage.get("prompt_tokens"),
        "output_tokens": usage.get("completion_tokens"),
    }


def ask_vlm(user_text, system_prompt=None, schema=None, image_b64=None,
            provider=None, model=None, temperature=0.0, timeout=45, extra_parts=None):
    """선택된 업체(gemini / openai / claude / ollama)로 VLM을 호출한다."""
    prov, api_key = resolve_provider(provider)
    if prov == "gemini":
        return _ask_gemini_impl(api_key, user_text, system_prompt, schema, image_b64, model, temperature, timeout, extra_parts=extra_parts)
    if prov == "openai":
        return _ask_openai_impl(api_key, user_text, system_prompt, schema, image_b64, model, temperature, timeout, extra_parts=extra_parts)
    if prov == "claude":
        return _ask_claude_impl(api_key, user_text, system_prompt, schema, image_b64, model, temperature, timeout, extra_parts=extra_parts)
    if prov == "ollama":
        return _ask_ollama_impl(user_text, system_prompt, schema, image_b64, model, temperature, timeout, extra_parts=extra_parts)
    raise ValueError("지원하지 않는 provider: %r" % (prov,))


# 하위 호환 별칭
ask_gemini = ask_vlm
