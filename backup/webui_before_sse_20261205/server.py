"""VLA 제어 웹 UI 서버 v2 (PC에서 실행, HTTPS, vlm_control_v3 + Jetson :5001 완전 연결).

- 카메라: Jetson MJPEG 스트림(:5000)을 이 서버가 대신 받아 HTTPS로 중계
- 장면(/api/scene): Jetson 에이전트(:5001/observe) 실시간 검출 (미연결 시 경진대회 가상 장면 자동 폴백)
- 계획(/api/chat): vlm_control_v3/planner.py (Gemini + L5 외관검사 + 검증기 + 1회 재계획 + Ollama/로컬 자동 폴백)
- 실행(/api/execute): Jetson 에이전트(:5001/execute_step) 실물 구동 (빈손 재시도 + R6-1 260mm 복구 + R5 결과 보고)
- 수동 제어(/api/control/*, /api/servo, /api/servos): Jetson :5001 /pose·/gripper·/servo·/servos (12/4 추가), 긴급 정지(E-STOP)

실행:  python webui_v2\\server.py --jetson http://<나노IP>:5000
접속:  https://localhost:8443  (또는 --http 옵션으로 http://localhost:8443)
"""
import argparse
import asyncio
import datetime as dt
import ipaddress
import json
import logging
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parent
VLM_DIR = REPO_ROOT / "vlm_control_v3"
if str(VLM_DIR) not in sys.path:
    sys.path.insert(0, str(VLM_DIR))

from gemini_client import load_env  # noqa: E402
from laptop_cmd import MOCK_COMP_OBJECTS  # noqa: E402
from planner import make_plan  # noqa: E402

# .env 자동 탐색 (webui_v2 -> vlm_control_v3 -> 모든 SSHFS 마운트 드라이브 Z:~D:\work\vla\ctrl\.env)
if (ROOT / ".env").is_file():
    load_env(str(ROOT / ".env"))
load_env()

CERT_DIR = ROOT / "certs"
LOG_DIR = ROOT / "logs"

app = FastAPI(title="VLA Web UI v2 (Connected)")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

DEFAULT_JETSON_URL = "http://192.168.0.27:5000"   # 설정의 [기본 주소] 버튼이 되돌리는 주소 (사용자 지정 12/5)

STATE = {
    "jetson_url": DEFAULT_JETSON_URL,           # 카메라 스트림 (:5000)
    "agent_port": 5001,                         # jetson_agent.py 제어 포트 (:5001)
    "dry_run": False,                           # 기본 = 실제 실행 (사용자 결정 12/4)
    "auto_run": True,                           # AI 계획이 나오면 [실행] 안 눌러도 바로 실행 (사용자 결정 12/5, 설정에서 끔)
    "estop": False,
    "provider": None,                           # None=auto (Gemini -> Ollama -> Local)
    "retries": 2,
    "pending_cmd": None,                        # clarify(되묻기) 이어 붙이기용
    "last_objects": [],                         # 직전 관측 원본 물체 목록 (execute에서 사용)
    "last_mock": True,
    "plan_scenes": {},                          # 계획 번호 -> 그 계획을 세울 때의 물체 목록 (실행은 이걸로, 12/4)
    "plan_seq": 0,
    "busy": None,                               # 실물 실행 중이면 "실행" (그동안 수동 명령·팔 움직이는 관측 거부, 12/4)
    "log": [],
    "metrics": [],
}
_log_id = 0

# (12/5) 모든 기기가 같은 물체 목록을 보도록 웹 서버가 '마지막 목록' 하나만 보관한다 (A안).
# 바뀌는 때: [관측 + 검출], 명령 관측, 집기 성공(그 물체 빠짐), [새 판으로 초기화].
# 브라우저는 /api/status 의 scene_ver 가 바뀌면 /api/scene 으로 다시 받아 그린다 (3초 주기). 페이지 열기는 관측하지 않음.
SHARED_SCENE = {"ver": 0, "objects": [], "mock": True, "t": None, "by": None, "board": 1, "reset": False}


def _publish_scene(ui_objects, mock, by, reset=False):
    """공유 목록 갱신. ui_objects = _to_ui_scene() 결과."""
    if reset:
        SHARED_SCENE["board"] += 1
    SHARED_SCENE.update(ver=SHARED_SCENE["ver"] + 1, objects=list(ui_objects), mock=bool(mock),
                        t=dt.datetime.now().strftime("%H:%M:%S"), by=by, reset=bool(reset))


def _shared_scene_payload():
    return {"ver": SHARED_SCENE["ver"], "objects": SHARED_SCENE["objects"], "mock": SHARED_SCENE["mock"],
            "t": SHARED_SCENE["t"], "by": SHARED_SCENE["by"], "board": SHARED_SCENE["board"],
            "reset": SHARED_SCENE["reset"]}


SETTINGS_FILE = ROOT / "settings.json"
BOX_KO = {"left": "왼쪽", "right": "오른쪽"}


def agent_base_url():
    """카메라 스트림 URL(:5000)의 호스트에 제어 에이전트 포트(:5001)를 붙여 반환한다."""
    parsed = httpx.URL(STATE["jetson_url"])
    scheme = parsed.scheme or "http"
    host = parsed.host or "127.0.0.1"
    return f"{scheme}://{host}:{STATE['agent_port']}"


def load_settings():
    try:
        s = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if s.get("jetson_url"):
            STATE["jetson_url"] = s["jetson_url"].rstrip("/")
        if "auto_run" in s:
            STATE["auto_run"] = bool(s["auto_run"])
    except Exception:
        pass
    # .env 의 JETSON_URL (예: http://IP:5001) 이 있고 settings.json 이 없으면 자동 반영
    if not SETTINGS_FILE.exists():
        env_url = (os.environ.get("JETSON_URL") or "").strip()
        if env_url:
            try:
                p = httpx.URL(env_url)
                if p.host:
                    STATE["jetson_url"] = f"{p.scheme or 'http'}://{p.host}:5000"
                    if p.port:
                        STATE["agent_port"] = p.port
            except Exception:
                pass


def save_settings():
    SETTINGS_FILE.write_text(
        json.dumps({"jetson_url": STATE["jetson_url"], "auto_run": STATE["auto_run"]}, ensure_ascii=False),
        encoding="utf-8",
    )


def log(msg, level="info", src="system"):
    global _log_id
    _log_id += 1
    item = {
        "id": _log_id,
        "t": dt.datetime.now().strftime("%H:%M:%S"),
        "level": level,
        "src": src,
        "msg": msg,
    }
    STATE["log"].append(item)
    STATE["log"] = STATE["log"][-500:]
    LOG_DIR.mkdir(exist_ok=True)
    with open(LOG_DIR / f"ui_{dt.date.today():%Y%m%d}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
    return item


def _to_ui_scene(objects):
    """vlm_control_v3 물체 dict 목록을 webui app.js 표시 형식으로 변환한다."""
    ui_list = []
    for o in objects:
        ko = o.get("label_ko") or o.get("cls") or "?"
        if o.get("condition_ko") and o.get("condition_ko") != "정상품":
            ko = f"{ko} ({o['condition_ko']})"
        ui_list.append({
            "id": o["id"],
            "name": o.get("cls", "unknown"),
            "ko": ko,
            "x": round(float(o.get("x") or 0.0), 1),
            "y": round(float(o.get("y") or 0.0), 1),
            "conf": round(float(o.get("score") or 0.0), 2),
        })
    return ui_list


class SceneError(Exception):
    """Jetson 에이전트에 연결은 됐는데 관측이 실패하거나 너무 오래 걸림 (가상 장면으로 바꾸면 안 되는 경우)."""


async def fetch_live_scene(move_look=False, include_image=False, include_crops=False, quiet=False, timeout=15.0):
    """Jetson 에이전트(:5001/observe)에서 실시간 장면을 가져온다.
    quiet=True: 팔을 움직이지 않는 관측 (좌우 옆 시선·뚜껑 확인 끔) — 페이지 열기·장면 새로 고침용.
    에이전트에 연결 자체가 안 될 때만 경진대회 가상 장면으로 폴백하고, 연결은 됐는데 실패·시간 초과면 SceneError.
    (12/4: 예전엔 15초 넘으면 몰래 가상 장면으로 바꿔 계획했다)"""
    q = f"look={1 if move_look else 0}&image={1 if include_image else 0}&crops={1 if include_crops else 0}"
    if quiet:
        q += "&side=0&topcheck=0"
    url = f"{agent_base_url()}/observe?{q}"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.get(url)
    except (httpx.ConnectError, httpx.ConnectTimeout):
        r = None
    except httpx.TimeoutException:
        raise SceneError(f"Jetson 관측이 {timeout:.0f}초 안에 끝나지 않았습니다")
    except Exception as e:
        raise SceneError(f"Jetson 관측 실패: {e}")
    if r is not None:
        try:
            data = r.json()
        except Exception:
            data = {}
        if r.status_code >= 400 or not data.get("ok"):
            raise SceneError(f"Jetson 관측 실패: {data.get('error') or r.status_code}")
        objs = data.get("objects") or []
        STATE["last_objects"] = objs
        STATE["last_mock"] = False
        return objs, data.get("image_b64"), False
    objs = [dict(o) for o in MOCK_COMP_OBJECTS]
    STATE["last_objects"] = objs
    STATE["last_mock"] = True
    return objs, None, True


# ---------------- 페이지 / 상태 ----------------
@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/status")
async def status():
    cam_ok = False
    try:
        parsed = httpx.URL(STATE["jetson_url"])
        fut = asyncio.open_connection(parsed.host, parsed.port or 80)
        _, w = await asyncio.wait_for(fut, timeout=0.8)
        w.close()
        cam_ok = True
    except Exception:
        pass

    agent_ok = False
    servo_ok = False
    try:
        async with httpx.AsyncClient(timeout=1.0) as client:
            r = await client.get(f"{agent_base_url()}/health")
            if r.status_code == 200:
                h = r.json()
                agent_ok = bool(h.get("ok"))
                servo_ok = bool(h.get("hardware_available"))
    except Exception:
        pass

    return {
        "jetson": agent_ok or cam_ok,
        "camera": cam_ok,
        "llm": True,  # Gemini + Ollama + 0.01초 로컬 규칙 폴백 상시 준비됨
        "servo": servo_ok,
        "dry_run": STATE["dry_run"],
        "auto_run": STATE["auto_run"],
        "estop": STATE["estop"],
        "mock": not agent_ok,
        "jetson_url": STATE["jetson_url"],
        "scene_ver": SHARED_SCENE["ver"],   # (12/5) 공유 물체 목록 번호 -> 바뀌면 브라우저가 /api/scene 다시 받음
    }


@app.get("/api/settings")
def get_settings():
    prov = STATE["provider"] or os.environ.get("VLM_PROVIDER") or "auto (Gemini -> Ollama -> Local)"
    return {
        "jetson_url": STATE["jetson_url"],
        "default_jetson_url": DEFAULT_JETSON_URL,
        "api_keys": {p: _mask_key(os.environ.get(v, "")) for p, v in API_KEY_ENV.items()},
        "dry_run": STATE["dry_run"],
        "auto_run": STATE["auto_run"],
        "llm_backend": f"vlm_control_v3 ({prov})",
        "stt_backend": "브라우저 음성 인식 / 녹음 업로드",
    }


@app.post("/api/settings")
async def set_settings(req: Request):
    body = await req.json()
    url = (body.get("jetson_url") or "").strip().rstrip("/")
    if url:
        if not url.startswith("http"):
            url = "http://" + url
        if url.count(":") < 2:
            url += ":5000"
        STATE["jetson_url"] = url
        save_settings()
        log(f"Jetson 주소 변경: {url} (제어 에이전트: {agent_base_url()})", src="settings")
    if "auto_run" in body:
        STATE["auto_run"] = bool(body["auto_run"])
        save_settings()
        log("AI 명령 실행 방식: " + ("자동 (계획이 나오면 바로 실행)" if STATE["auto_run"] else "수동 ([실행]을 눌러야 실행)"),
            level="warn" if STATE["auto_run"] else "info", src="settings")
    return {"jetson_url": STATE["jetson_url"], "auto_run": STATE["auto_run"]}


# ---------------- API 키 (12/5) ----------------
# 설정 화면에서 넣은 키는 이 서버 PC 의 vlm_control_v3/.env 에 저장된다 (git 제외 파일).
# 어느 기기(휴대폰 등)에서 넣어도 이 서버가 쓰는 키가 바뀌고, 저장 즉시 다음 명령부터 적용된다 (재시작 불필요).
# 화면에는 끝 4자리만 보여 주고, 키 전체를 돌려주는 API 는 만들지 않는다.
API_KEY_ENV = {"gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY"}
API_KEY_NAME = {"gemini": "Gemini", "openai": "OpenAI", "claude": "Claude"}
ENV_FILE = VLM_DIR / ".env"


def _mask_key(v):
    v = (v or "").strip()
    if not v or v.startswith("여기에_"):
        return None
    return "…" + v[-4:] if len(v) > 8 else "설정됨"


def _write_env_key(name, value):
    """vlm_control_v3/.env 에서 name 줄만 바꾸거나 지운다 (다른 줄은 그대로)."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.is_file() else []
    out, done = [], False
    for ln in lines:
        if ln.split("=", 1)[0].strip() == name:
            if value and not done:
                out.append(f"{name}={value}")
                done = True
            continue
        out.append(ln)
    if value and not done:
        out.append(f"{name}={value}")
    ENV_FILE.write_text("\n".join(out) + ("\n" if out else ""), encoding="utf-8")


@app.post("/api/settings/api_key")
async def set_api_key(req: Request):
    body = await req.json()
    prov = body.get("provider", "gemini")
    if prov not in API_KEY_ENV:
        return JSONResponse({"error": "알 수 없는 업체"}, status_code=400)
    key = (body.get("key") or "").strip()
    if key and (any(c.isspace() for c in key) or "=" in key or len(key) < 10):
        return JSONResponse({"error": "키 형식이 이상합니다 (공백·줄바꿈 없이 키만 붙여 넣으세요)"}, status_code=400)
    env = API_KEY_ENV[prov]
    try:
        _write_env_key(env, key)
    except Exception as e:
        return JSONResponse({"error": f".env 저장 실패: {e}"}, status_code=500)
    if key:
        os.environ[env] = key
        log(f"{API_KEY_NAME[prov]} API 키 저장 ({_mask_key(key)}) -> 다음 명령부터 사용", level="ok", src="settings")
    else:
        os.environ.pop(env, None)
        log(f"{API_KEY_NAME[prov]} API 키 삭제 -> Ollama·규칙 계획기로 대체", level="warn", src="settings")
    return {"ok": True, "masked": _mask_key(key)}


@app.post("/api/settings/api_key/test")
async def test_api_key(req: Request):
    """Gemini 키 확인: 모델 목록만 조회 (토큰을 쓰지 않음)."""
    body = await req.json()
    prov = body.get("provider", "gemini")
    key = os.environ.get(API_KEY_ENV.get(prov, ""), "").strip()
    if not key:
        return JSONResponse({"error": "저장된 키가 없습니다"}, status_code=400)
    if prov != "gemini":
        return {"ok": True, "message": "저장됨 (Gemini 외 업체는 확인 기능 없음)"}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get("https://generativelanguage.googleapis.com/v1beta/models",
                                 params={"pageSize": 1}, headers={"x-goog-api-key": key})
    except Exception as e:
        return JSONResponse({"error": f"Google 서버 연결 실패 (인터넷 확인): {e}"}, status_code=503)
    if r.status_code == 200:
        log("Gemini API 키 확인 성공", level="ok", src="settings")
        return {"ok": True, "message": "키 확인 성공"}
    try:
        msg = r.json().get("error", {}).get("message", "")
    except Exception:
        msg = r.text[:200]
    log(f"Gemini API 키 확인 실패: {r.status_code} {msg}", level="error", src="settings")
    return JSONResponse({"error": f"키 확인 실패 ({r.status_code}): {msg}"}, status_code=400)


_CONNECT_LOCK = asyncio.Lock()

# Jetson 에서 실행할 시작 스크립트: 이미 켜져 있으면 건드리지 않고, 꺼진 것만 켠다.
# (jetson_agent.py 는 켜질 때 로봇을 움직이지 않음)
JETSON_START_SH = r"""
if pgrep -f '[y]olo_cam_web' >/dev/null; then echo CAM_RUNNING; else
  if [ -x ~/start_srv.sh ] || [ -f ~/start_srv.sh ]; then (nohup bash ~/start_srv.sh >/tmp/start_srv_ui.log 2>&1 &); echo CAM_STARTED; else echo CAM_NO_SCRIPT; fi
fi
sleep 2
if pgrep -f '[j]etson_agent.py' >/dev/null; then echo AGENT_RUNNING; else
  if [ -f ~/work/vla/ctrl/jetson_agent.py ]; then cd ~/work/vla/ctrl && (nohup python3 jetson_agent.py --port 5001 >/tmp/jetson_agent.log 2>&1 &); echo AGENT_STARTED; else echo AGENT_NO_FILE; fi
fi
"""


async def _port_open(host, port, timeout=0.8):
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=timeout)
        w.close()
        return True
    except Exception:
        return False


# SSH 실패 메시지 중 "그 주소에 Jetson 이 없다"는 뜻인 것 (이때만 자동 찾기. 키 거부 등은 Jetson 은 있는 것)
_UNREACHABLE_HINTS = ("timed out", "no route", "unreachable", "refused", "could not resolve", "name or service")


@app.post("/api/jetson/connect")
async def jetson_connect():
    """SSH 로 Jetson 에 접속해 카메라 서버(:5000)와 제어 에이전트(:5001)를 켠다.
    (12/5) 설정 주소에 Jetson 이 없으면 같은 Wi-Fi 에서 자동으로 찾아 설정 주소를 고친 뒤 다시 연결한다."""
    if _CONNECT_LOCK.locked():
        return JSONResponse({"error": "이미 연결 중입니다."}, status_code=409)
    async with _CONNECT_LOCK:
        host = httpx.URL(STATE["jetson_url"]).host
        res, unreachable = await _connect_to(host)
        if not unreachable:
            return res
        log(f"설정 주소({host})에 Jetson 이 없음 -> 같은 네트워크에서 자동으로 찾는 중 (최대 30초 정도)", level="warn", src="jetson")
        found = await discover_jetson(skip=host)
        if not found:
            log("Jetson 을 찾지 못함 (전원·Wi-Fi 확인, 또는 설정에 주소 직접 입력)", level="error", src="jetson")
            return JSONResponse({"error": f"설정 주소({host})에 Jetson 이 없고, 같은 네트워크에서도 찾지 못했습니다. "
                                          "Jetson 전원과 Wi-Fi를 확인하거나 설정에 주소를 직접 넣어 주세요."}, status_code=504)
        cam_port = httpx.URL(STATE["jetson_url"]).port or 5000
        STATE["jetson_url"] = f"http://{found}:{cam_port}"
        save_settings()
        log(f"Jetson 을 {found} 에서 찾음 -> 설정 주소를 {STATE['jetson_url']} 로 바꿈", level="ok", src="jetson")
        res, _ = await _connect_to(found)
        if isinstance(res, dict):
            res["moved_to"] = found
        return res


async def _connect_to(host):
    """host 에 SSH 로 접속해 꺼진 프로그램만 켠다. 반환 (응답, 그 주소에 Jetson 이 없어 보이는지)."""
    cam_port = httpx.URL(STATE["jetson_url"]).port or 5000
    log(f"Jetson 연결 시도: ssh nano@{host}", src="jetson")
    if await _port_open(host, cam_port) and await _port_open(host, STATE["agent_port"]):
        log("카메라 서버·제어 에이전트가 이미 켜져 있음", level="ok", src="jetson")
        return {"ok": True, "camera": True, "agent": True, "already": True}, False
    try:
        proc = await asyncio.to_thread(
            subprocess.run,
            ["ssh", "-o", f"HostName={host}", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
             "-o", "StrictHostKeyChecking=accept-new", "nano", "bash -s"],
            input=JETSON_START_SH.replace("\r\n", "\n").encode(), capture_output=True, timeout=25,
        )
        out, err = proc.stdout, proc.stderr
    except FileNotFoundError:
        log("PC에 ssh 명령이 없습니다", level="error", src="jetson")
        return JSONResponse({"error": "PC에 ssh 명령이 없습니다."}, status_code=500), False
    except subprocess.TimeoutExpired:
        log("SSH 응답 시간 초과", level="error", src="jetson")
        return JSONResponse({"error": "SSH 응답 시간 초과 (Jetson 전원·IP 확인)"}, status_code=504), True
    if proc.returncode != 0:
        msg = err.decode("utf-8", "replace").strip().splitlines()[-1:] or ["알 수 없는 오류"]
        log(f"SSH 접속 실패: {msg[0]}", level="error", src="jetson")
        unreachable = any(h in msg[0].lower() for h in _UNREACHABLE_HINTS)
        return JSONResponse({"error": f"SSH 접속 실패: {msg[0]} (Jetson 전원·IP 확인)"}, status_code=502), unreachable

    marks = out.decode("utf-8", "replace").split()
    ko = {"CAM_RUNNING": "카메라 서버 이미 실행 중", "CAM_STARTED": "카메라 서버 시작",
          "CAM_NO_SCRIPT": "~/start_srv.sh 없음 (카메라 서버 못 켬)",
          "AGENT_RUNNING": "제어 에이전트 이미 실행 중", "AGENT_STARTED": "제어 에이전트 시작",
          "AGENT_NO_FILE": "~/work/vla/ctrl/jetson_agent.py 없음 (에이전트 못 켬)"}
    for m in marks:
        if m in ko:
            log(ko[m], level="warn" if "NO_" in m else "info", src="jetson")

    # 켜질 때까지 최대 30초 대기 (카메라 서버는 TensorRT 엔진 로딩에 시간이 걸림)
    cam_ok = agent_ok = False
    for _ in range(30):
        cam_ok = await _port_open(host, cam_port)
        agent_ok = await _port_open(host, STATE["agent_port"])
        if cam_ok and agent_ok:
            break
        await asyncio.sleep(1)
    log(f"연결 결과: 카메라 {'OK' if cam_ok else '안 켜짐'}, 제어 에이전트 {'OK' if agent_ok else '안 켜짐'}",
        level="ok" if cam_ok and agent_ok else "warn", src="jetson")
    if not cam_ok:
        log("카메라 로그: Jetson /tmp/start_srv_ui.log", src="jetson")
    if not agent_ok:
        log("에이전트 로그: Jetson /tmp/jetson_agent.log", src="jetson")
    return {"ok": cam_ok and agent_ok, "camera": cam_ok, "agent": agent_ok}, False


# ---------------- Jetson 자동 찾기 (12/5) ----------------
# 같은 반에 Jetson Nano(기본 이름 nano-desktop)가 여러 대일 수 있으므로, 이름이나 포트만으로 정하지 않고
# **우리 SSH 키로 nano 계정에 들어가지고, 우리 제어 폴더가 있는 기기**만 우리 Jetson 으로 인정한다.
JETSON_PROBE_CMD = "test -f ~/work/vla/ctrl/jetson_agent.py && echo VLA_JETSON_OK"
_PROBE_KNOWN_HOSTS = ROOT / "certs" / "probe_known_hosts"   # 찾는 중에 만난 기기 키는 본 known_hosts 에 안 섞음


def _ssh_probe(host):
    try:
        _PROBE_KNOWN_HOSTS.parent.mkdir(exist_ok=True)
        p = subprocess.run(
            ["ssh", "-o", f"HostName={host}", "-o", "BatchMode=yes", "-o", "ConnectTimeout=4",
             "-o", "PasswordAuthentication=no", "-o", "StrictHostKeyChecking=no",
             "-o", f"UserKnownHostsFile={_PROBE_KNOWN_HOSTS.as_posix()}", "nano", JETSON_PROBE_CMD],
            capture_output=True, timeout=10,
        )
        return b"VLA_JETSON_OK" in p.stdout
    except Exception:
        return False


async def discover_jetson(skip=None):
    """같은 네트워크(/24)에서 우리 Jetson 의 IP 를 찾는다. 못 찾으면 None.
    1) 제어 에이전트(:5001)가 켜진 기기 2) SSH(:22)가 열린 기기 순서로, SSH 키 확인을 통과한 첫 기기."""
    my_ip = main_lan_ip()
    if not my_ip:
        return None
    net = ipaddress.ip_network(f"{my_ip}/24", strict=False)
    hosts = [str(h) for h in net.hosts() if str(h) not in (my_ip, skip)]
    sem = asyncio.Semaphore(200)

    async def check(h, port):
        async with sem:
            return h if await _port_open(h, port, timeout=0.6) else None

    agent_hosts = [h for h in await asyncio.gather(*(check(h, STATE["agent_port"]) for h in hosts)) if h]
    ssh_hosts = [h for h in await asyncio.gather(*(check(h, 22) for h in hosts)) if h]
    cands = agent_hosts + [h for h in ssh_hosts if h not in agent_hosts]
    log(f"자동 찾기: {net} 에서 후보 {len(cands)}대 (에이전트 켜짐 {len(agent_hosts)}, SSH 열림 {len(ssh_hosts)})", src="jetson")
    cands = cands[:40]
    for i in range(0, len(cands), 8):
        batch = cands[i:i + 8]
        oks = await asyncio.gather(*(asyncio.to_thread(_ssh_probe, h) for h in batch))
        for h, ok in zip(batch, oks):
            if ok:
                return h
    return None


# ---------------- 데이터 수집 (Jetson yolo_cam_web.py 의 /api/collection 중계) ----------------
async def _collection_call(method, path, payload=None):
    url = f"{STATE['jetson_url']}{path}"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await (client.get(url) if method == "GET" else client.post(url, json=payload or {}))
        data = r.json()
    except Exception as e:
        return JSONResponse({"error": f"Jetson 카메라 서버(:5000) 연결 실패: {e}"}, status_code=503)
    if r.status_code >= 400:
        return JSONResponse({"error": data.get("error", r.text)}, status_code=r.status_code)
    return data


@app.get("/api/collect")
async def collect_status():
    return await _collection_call("GET", "/api/collection")


@app.post("/api/collect/start")
async def collect_start(req: Request):
    body = await req.json()
    res = await _collection_call("POST", "/api/collection/start",
                                 {"interval": body.get("interval"), "limit": body.get("limit")})
    if isinstance(res, dict):
        log(f"사진 수집 시작: {body.get('interval')}초 간격, 최대 {body.get('limit')}장 → Jetson {res.get('folder')}",
            src="collect")
    return res


@app.post("/api/collect/stop")
async def collect_stop():
    res = await _collection_call("POST", "/api/collection/stop")
    if isinstance(res, dict):
        log(f"사진 수집 정지: {res.get('count')}장 저장 ({res.get('folder')})", level="ok", src="collect")
    return res


@app.get("/api/collect/sessions")
async def collect_sessions():
    """Jetson ~/datasets/raw 아래 수집 폴더 목록과 장수 (SSH, 읽기 전용)."""
    host = httpx.URL(STATE["jetson_url"]).host
    sh = "cd ~/datasets/raw 2>/dev/null && for d in $(ls -1t | head -20); do [ -d \"$d\" ] && echo \"$d $(ls -1 \"$d\" | wc -l)\"; done"
    try:
        proc = await asyncio.to_thread(
            subprocess.run,
            ["ssh", "-o", f"HostName={host}", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "nano", sh],
            capture_output=True, timeout=15,
        )
    except Exception as e:
        return JSONResponse({"error": f"SSH 실패: {e}"}, status_code=503)
    if proc.returncode != 0:
        return JSONResponse({"error": "SSH 실패: " + proc.stderr.decode("utf-8", "replace").strip()[-200:]},
                            status_code=503)
    rows = []
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            rows.append({"name": parts[0], "count": int(parts[1])})
    return {"root": "~/datasets/raw", "sessions": rows}


@app.post("/api/dry_run")
async def set_dry_run(req: Request):
    body = await req.json()
    STATE["dry_run"] = bool(body.get("on", True))
    log(f"모의 실행 {'켜짐 (안전)' if STATE['dry_run'] else '꺼짐 (실제 모터 구동!)'}",
        level="info" if STATE["dry_run"] else "warn", src="ui")
    return {"dry_run": STATE["dry_run"]}


@app.get("/api/log")
def get_log(since: int = 0):
    if STATE["log"] and since > STATE["log"][-1]["id"]:
        since = 0
    return [x for x in STATE["log"] if x["id"] > since]


@app.get("/api/scene")
async def scene():
    # (12/5) 모든 기기 공용 '마지막 목록'을 준다. Jetson 에 새로 관측시키지 않는다 (기기마다 목록이 달라지고
    # ID 기록이 기기 수만큼 갱신되던 문제). 서버를 켠 뒤 아직 목록이 없을 때만 팔을 안 움직이는 관측을 한 번 한다.
    if SHARED_SCENE["ver"] == 0 and not STATE["busy"]:
        try:
            objs, _, is_mock = await fetch_live_scene(quiet=True)
            if SHARED_SCENE["ver"] == 0:
                _publish_scene(_to_ui_scene(objs), is_mock, "처음 열기")
        except SceneError as e:
            return JSONResponse({"error": str(e)}, status_code=503)
    return _shared_scene_payload()


@app.get("/api/metrics")
def metrics():
    return STATE["metrics"]


# ---------------- 채팅 / 계획 / 실행 ----------------
@app.post("/api/chat")
async def chat(req: Request):
    body = await req.json()
    text = (body.get("text") or "").strip()
    via = body.get("via", "text")
    if not text:
        return JSONResponse({"error": "빈 명령"}, status_code=400)
    if STATE["busy"]:
        return JSONResponse({"error": "로봇이 실행 중입니다. 끝난 뒤에 명령하세요."}, status_code=409)

    full_cmd = text if not STATE["pending_cmd"] else f"{STATE['pending_cmd']} (추가 지정: {text})"
    log(f"명령 수신({'음성' if via == 'voice' else '텍스트'}): {text}", src="user")

    try:
        # 명령 관측은 옆 시선·뚜껑 확인까지 하므로 오래 걸릴 수 있다 (15초 -> 60초)
        objs, image_b64, is_mock = await fetch_live_scene(include_image=True, include_crops=True, timeout=60.0)
    except SceneError as e:
        log(f"장면 관측 실패 -> 계획 안 함: {e}", level="error", src="system")
        return JSONResponse({"error": f"{e}. 다시 시도하세요."}, status_code=503)
    if is_mock:
        log("Jetson 에이전트(:5001) 미연결 -> 경진대회 가상 장면(P1~P6)으로 계획 생성", level="warn", src="system")

    t0 = time.perf_counter()
    plan, errs, meta = await asyncio.to_thread(
        make_plan,
        full_cmd,
        objs,
        image_b64=image_b64,
        provider=STATE["provider"],
    )
    latency = round(meta.get("latency_s") or (time.perf_counter() - t0), 2)
    backend = f"{meta.get('provider', 'vlm')}/{meta.get('model', '')}"
    if meta.get("fallback_from"):
        backend += " (로컬 폴백)"
        log("클라우드 API 장애 감지 -> 로컬 모드로 자동 전환됨", level="warn", src="planner")

    if errs:
        STATE["pending_cmd"] = None
        err_msg = "; ".join(errs)
        log(f"검증 차단: {err_msg}", level="error", src="validator")
        plan = {"status": "refuse", "steps": [], "message": f"검증 실패로 차단됨: {err_msg}"}
    else:
        status_val = plan.get("status", "refuse")
        STATE["pending_cmd"] = full_cmd if status_val == "clarify" else None
        log(f"계획 [{status_val}] {plan.get('message', '')} ({backend}, {latency:.2f}s)", src="planner")
        if status_val == "ok":
            log(f"검증 통과: {len(plan.get('steps', []))}단계", level="ok", src="validator")

    # 이 계획을 세울 때의 물체 목록을 번호와 함께 보관 -> 실행은 이 목록으로 (그 사이 장면이 새로 고쳐져도 번호가 안 바뀜)
    STATE["plan_seq"] += 1
    plan = dict(plan, scene_id=STATE["plan_seq"])
    STATE["plan_scenes"][STATE["plan_seq"]] = {"objects": objs, "mock": is_mock}
    for k in [k for k in STATE["plan_scenes"] if k <= STATE["plan_seq"] - 20]:
        del STATE["plan_scenes"][k]

    _publish_scene(_to_ui_scene(objs), is_mock, "명령 관측")
    STATE["metrics"].append({
        "t": dt.datetime.now().strftime("%H:%M:%S"),
        "command": text,
        "status": plan["status"],
        "latency_s": latency,
        "result": "대기" if plan["status"] == "ok" else plan["status"],
        "backend": backend,
    })
    return {
        "plan": plan,
        "latency_s": latency,
        "backend": backend,
        "scene": _to_ui_scene(objs),
    }


@app.post("/api/execute")
async def execute(req: Request):
    body = await req.json()
    plan = body.get("plan") or {}
    steps = plan.get("steps") or []
    if STATE["estop"]:
        log("긴급 정지 상태라 실행하지 않음", level="warn", src="safety")
        return JSONResponse({"error": "긴급 정지 상태입니다. 해제 후 다시 시도하세요."}, status_code=409)

    if STATE["busy"]:
        return JSONResponse({"error": "이미 실행 중입니다."}, status_code=409)
    snap = STATE["plan_scenes"].get(plan.get("scene_id"))
    if snap is None:
        return JSONResponse({"error": "이 계획의 장면 정보가 없습니다 (서버 재시작 등). 명령을 다시 보내 주세요."}, status_code=409)
    by_id = {o["id"]: o for o in snap["objects"]}

    # 모의 실행이 켜져 있거나 계획이 가상 장면(Jetson 미연결)으로 세워졌으면 시뮬레이션만 수행
    if STATE["dry_run"] or snap["mock"]:
        mode = "모의 실행" if STATE["dry_run"] else "실행(Jetson 미연결로 모의 처리)"
        log(f"{mode} 시작: {len(steps)}단계", src="executor")
        records = []
        for i, s in enumerate(steps, 1):
            if STATE["estop"]:
                log("긴급 정지로 실행 중단", level="error", src="safety")
                return JSONResponse({"error": "긴급 정지로 중단되었습니다."}, status_code=409)
            o = by_id.get(s.get("object_id"), {"label_ko": "?", "cls": "?"})
            ko = o.get("label_ko") or o.get("cls")
            box = s.get("box")
            await asyncio.sleep(0.25)
            log(f"[{i}/{len(steps)}] (모의) #{s.get('object_id')} {ko} -> {BOX_KO.get(box, box)} 박스", src="robot")
            records.append(f"{ko} -> {BOX_KO.get(box, box)} 박스")
        summary = ("[결과 보고(모의)] " + ", ".join(records) + "으로 옮겼습니다.") if records else "[결과 보고(모의)] 옮긴 물체가 없습니다."
        log(summary, level="ok", src="executor")
        if STATE["metrics"]:
            STATE["metrics"][-1]["result"] = "성공(모의)"
        return {"ok": True, "summary": summary}

    # 실제 Jetson 로봇 구동 (L5 빈손 재시도 + R6-1 260mm 매트 전체 복구 + 170초 타이머)
    max_attempts = max(1, 1 + int(STATE["retries"]))
    time_limit_s = 170.0
    t_start = time.time()
    log(f"실제 로봇 구동 시작: {len(steps)}단계 (단계당 최대 {max_attempts}회)", level="warn", src="executor")

    STATE["busy"] = "실행"
    try:
        return await _execute_real(steps, by_id, max_attempts, time_limit_s, t_start)
    finally:
        STATE["busy"] = None


async def _execute_real(steps, by_id, max_attempts, time_limit_s, t_start):
    completed = []
    fail_count = 0
    async with httpx.AsyncClient(timeout=95.0) as client:
        for i, s in enumerate(steps, 1):
            if STATE["estop"]:
                log("긴급 정지로 실물 실행 중단", level="error", src="safety")
                return JSONResponse({"error": "긴급 정지로 중단되었습니다."}, status_code=409)
            if time.time() - t_start > time_limit_s:
                log("3분 제한 시간 안전 마진(170초) 도달 -> 안전 종료", level="warn", src="safety")
                fail_count += (len(steps) - i + 1)
                break

            o = by_id.get(s.get("object_id"))
            if not o:
                log(f"[{i}/{len(steps)}] 물체 id={s.get('object_id')} 정보 없음 -> 건너뜀", level="error", src="executor")
                fail_count += 1
                continue

            box = s.get("box")
            cur_x, cur_y = o.get("x"), o.get("y")
            ko = o.get("label_ko") or o.get("cls")
            step_ok = False

            for attempt in range(1, max_attempts + 1):
                if STATE["estop"]:
                    return JSONResponse({"error": "긴급 정지로 중단되었습니다."}, status_code=409)
                log(f"[{i}/{len(steps)}] {ko} -> {BOX_KO.get(box, box)} 박스 이동 중 (시도 {attempt}/{max_attempts})", src="robot")
                try:
                    r = await client.post(
                        f"{agent_base_url()}/execute_step",
                        json={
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
                    )
                    res = r.json()
                except Exception as e:
                    res = {"ok": False, "error": str(e)}

                if res.get("matched_xy"):
                    cur_x, cur_y = res["matched_xy"]
                if res.get("ok"):
                    log(f"[{i}/{len(steps)}] 확인 완료: {res.get('note')}", level="ok", src="robot")
                    step_ok = True
                    gone = res.get("matched_id", o.get("id"))   # (12/5) 옮긴 물체를 공유 목록에서 뺀다
                    left = [u for u in SHARED_SCENE["objects"] if u.get("id") != gone]
                    if len(left) != len(SHARED_SCENE["objects"]):
                        _publish_scene(left, SHARED_SCENE["mock"], f"집기 성공 #{gone}")
                    cond = f"({o['condition_ko']})" if o.get("condition_ko") else ""
                    completed.append(f"{ko}{cond} -> {BOX_KO.get(box, box)} 박스")
                    break

                reason = res.get("note") or res.get("error") or "실패"
                if attempt < max_attempts:
                    log(f"[{i}/{len(steps)}] 복구 재시도 ({reason}) -> 매트 전체 재탐색", level="warn", src="robot")
                else:
                    log(f"[{i}/{len(steps)}] 최종 실패 ({reason}) -> 다음 단계 진행", level="error", src="robot")

            if not step_ok:
                fail_count += 1

    elapsed = time.time() - t_start
    if completed:
        summary = f"[결과 보고] {', '.join(completed)}으로 옮겼습니다. (성공 {len(completed)}/{len(steps)}, {elapsed:.1f}초)"
    else:
        summary = f"[결과 보고] 옮긴 물체가 없습니다. (0/{len(steps)}, {elapsed:.1f}초)"
    log(summary, level="ok" if fail_count == 0 else "warn", src="executor")
    if STATE["metrics"]:
        STATE["metrics"][-1]["result"] = "성공" if fail_count == 0 else (f"부분성공({len(completed)}/{len(steps)})" if completed else "실패")
    return {"ok": fail_count == 0, "summary": summary, "elapsed_s": round(elapsed, 1)}


@app.post("/api/control/{action}")
async def control(action: str):
    names = {
        "scan": "관측 + 검출",
        "look": "관측 자세",
        "reset": "새 판으로 초기화",
        "grip_open": "그리퍼 열기",
        "grip_close": "그리퍼 닫기",
    }
    if action == "estop":
        STATE["estop"] = True
        log("긴급 정지 활성화! 이후 모든 로봇 명령이 차단됩니다.", level="error", src="safety")
        return {"ok": True, "estop": True}
    if action == "estop_release":
        STATE["estop"] = False
        log("긴급 정지 해제", level="warn", src="safety")
        return {"ok": True, "estop": False}
    if action not in names:
        return JSONResponse({"error": "알 수 없는 동작"}, status_code=400)
    if STATE["estop"]:
        log(f"{names[action]}: 긴급 정지 상태라 무시", level="warn", src="safety")
        return {"ok": False, "estop": True}
    if STATE["busy"]:
        return JSONResponse({"error": "로봇이 명령을 실행 중입니다. 끝난 뒤에 누르세요."}, status_code=409)

    if action == "scan":
        return await _control_scan()
    if action == "reset":
        return await _control_reset()

    # jetson_agent.py 12/4 추가 엔드포인트: /pose {name}, /gripper {state}, /servo {id, angle}
    # (12/5 기본 자세 버튼 삭제 — 사용자 결정. 에이전트의 home 자세는 남아 있음)
    calls = {
        "look": ("/pose", {"name": "look"}),
        "grip_open": ("/gripper", {"state": "open"}),
        "grip_close": ("/gripper", {"state": "close"}),
    }
    path, payload = calls[action]
    return await _agent_post(path, payload, names[action])


async def _control_scan():
    """[관측 + 검출] (12/5): 관측 자세로 가서 AI 명령 때와 같은 관측(좌우 옆 시선·뚜껑 확인 포함)을 하고 검출 목록을 돌려준다.
    물체 ID 는 지우지 않는다 (에이전트 ID_REGISTRY 가 켜져 있으면 번호 목록이 갱신됨)."""
    log("관측 + 검출 시작 (관측 자세 이동 -> 좌우·뚜껑 확인)", src="control")
    STATE["busy"] = "관측"
    try:
        objs, _, is_mock = await fetch_live_scene(move_look=True, timeout=60.0)
    except SceneError as e:
        log(f"관측 + 검출 실패: {e}", level="error", src="control")
        return JSONResponse({"error": str(e)}, status_code=503)
    finally:
        STATE["busy"] = None
    if is_mock:
        log("관측 + 검출 실패: Jetson 제어 에이전트(:5001) 연결 안 됨", level="error", src="control")
        return JSONResponse({"error": "Jetson 제어 에이전트(:5001)에 연결되지 않았습니다"}, status_code=503)
    ui = _to_ui_scene(objs)
    desc = ", ".join(f"#{o['id']} {o['ko']}" for o in ui) or "없음"
    log(f"관측 + 검출 완료: {len(ui)}개 ({desc})", level="ok", src="control")
    _publish_scene(ui, False, "관측 + 검출")
    return {"ok": True, "scene": _shared_scene_payload()}


async def _control_reset():
    """[새 판으로 초기화] (12/5): 에이전트 /reset_slots(박스 개수 + ID 목록) + 웹 서버의 되묻기·계획 기록. 팔은 안 움직인다."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(f"{agent_base_url()}/reset_slots", json={})
        data = r.json()
        if r.status_code >= 400 or not data.get("ok"):
            raise RuntimeError(data.get("error") or r.status_code)
    except Exception as e:
        log(f"새 판으로 초기화 실패 (Jetson :5001): {e}", level="error", src="control")
        return JSONResponse({"error": f"Jetson 제어 에이전트 초기화 실패: {e}"}, status_code=503)
    STATE["pending_cmd"] = None
    STATE["plan_scenes"].clear()
    STATE["last_objects"] = []          # (12/5) 예전 검출 목록이 화면에 남아 초기화가 안 된 것처럼 보이지 않게
    if "id_cleared" in data:            # (12/5) 비운 번호 개수 (새 에이전트만 알려 줌)
        id_txt = f"ID {data['id_cleared']}개 비움" + ("" if data.get("id_registry") else " (고정 번호 기능 꺼짐)")
    else:
        id_txt = "ID 목록 비움"
    log(f"새 판 시작: {id_txt}, 박스 개수 {data.get('slot_counts')}·되묻기·계획 기록 초기화", level="ok", src="control")
    _publish_scene([], False, "새 판으로 초기화", reset=True)
    return {"ok": True, "slot_counts": data.get("slot_counts"), "id_cleared": data.get("id_cleared"),
            "scene": _shared_scene_payload()}


async def _agent_post(path, payload, label):
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(f"{agent_base_url()}{path}", json=payload)
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    except Exception as e:
        log(f"{label} 실패 (Jetson :5001 연결 확인): {e}", level="error", src="control")
        return JSONResponse({"error": f"Jetson 제어 에이전트 연결 실패: {e}"}, status_code=503)
    if r.status_code == 404:
        log(f"{label} 실패: Jetson 에이전트가 이 기능이 없는 옛 버전", level="error", src="control")
        return JSONResponse({"error": "Jetson 제어 에이전트가 옛 버전입니다 (수동 제어 기능 없음). 새 jetson_agent.py 배포 필요"},
                            status_code=502)
    if r.status_code >= 400 or not data.get("ok", False):
        err = data.get("error") or r.text
        log(f"{label} 실패: {err}", level="error", src="control")
        return JSONResponse({"error": f"{label} 실패: {err}"}, status_code=r.status_code if r.status_code >= 400 else 500)
    log(f"{label} 완료 → 명령 각도 {data.get('commanded')}", level="ok", src="control")
    return {"ok": True, "commanded": data.get("commanded"), "estop": STATE["estop"]}


@app.get("/api/servos")
async def servos():
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{agent_base_url()}/servos")
        if r.status_code == 404:
            return JSONResponse({"error": "Jetson 제어 에이전트가 옛 버전입니다 (서보 읽기 기능 없음)"}, status_code=502)
        return r.json()
    except Exception as e:
        return JSONResponse({"error": f"Jetson 제어 에이전트 연결 실패: {e}"}, status_code=503)


@app.post("/api/servo")
async def servo(req: Request):
    body = await req.json()
    sid, ang = body.get("id"), body.get("angle")
    if STATE["estop"]:
        log(f"서보 {sid}: 긴급 정지 상태라 무시", level="warn", src="safety")
        return JSONResponse({"error": "긴급 정지 상태입니다"}, status_code=409)
    if STATE["busy"]:
        return JSONResponse({"error": "로봇이 명령을 실행 중입니다. 끝난 뒤에 움직이세요."}, status_code=409)
    return await _agent_post("/servo", {"id": sid, "angle": ang}, f"서보 {sid} → {ang}°")


@app.post("/api/audio")
async def audio(file: UploadFile = File(...)):
    LOG_DIR.mkdir(exist_ok=True)
    data = await file.read()
    ext = (file.filename or "rec.webm").rsplit(".", 1)[-1]
    path = LOG_DIR / f"audio_{dt.datetime.now():%Y%m%d_%H%M%S}.{ext}"
    path.write_bytes(data)
    log(f"음성 파일 수신 {len(data)/1024:.0f} KB → {path.name}", src="voice")
    return {
        "text": None,
        "saved": path.name,
        "message": "Chrome/Edge 브라우저 마이크 버튼을 쓰면 바로 한글 텍스트로 입력됩니다.",
    }


# ---------------- 카메라 스트림 중계 ----------------
@app.get("/stream")
async def stream():
    url = STATE["jetson_url"]

    async def gen(resp, client):
        try:
            async for chunk in resp.aiter_raw():
                yield chunk
        finally:
            await resp.aclose()
            await client.aclose()

    client = httpx.AsyncClient(timeout=httpx.Timeout(3.0, read=10.0))
    try:
        req = client.build_request("GET", url + "/video_feed")
        resp = await client.send(req, stream=True)
    except Exception:
        await client.aclose()
        return Response(status_code=503)
    ctype = resp.headers.get("content-type", "multipart/x-mixed-replace; boundary=frame")
    return StreamingResponse(gen(resp, client), media_type=ctype)


# ---------------- HTTPS 인증서 ----------------
def lan_ips():
    ips = {"127.0.0.1"}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    return sorted(ips)


def main_lan_ip():
    """다른 기기(휴대폰 등)가 접속할 PC 주소 하나를 고른다 (12/5).
    PC에는 가상 랜카드(WSL·VMware·VPN 등) 주소가 여럿이라, 실제로 Jetson 쪽으로 나가는 랜카드의 주소를 쓴다.
    (UDP connect 는 패킷을 보내지 않고 경로만 정한다.) 안 되면 인터넷 쪽 경로, 그것도 안 되면 None."""
    targets = []
    try:
        host = httpx.URL(STATE["jetson_url"]).host
        if host:
            targets.append(host)
    except Exception:
        pass
    targets.append("8.8.8.8")
    for t in targets:
        try:
            sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sk.connect((t, 80))
            ip = sk.getsockname()[0]
            sk.close()
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            pass
    return None


def ensure_cert():
    """자체 서명 인증서. LAN IP가 바뀌면 다시 만든다."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    CERT_DIR.mkdir(exist_ok=True)
    cert_p, key_p, ip_p = CERT_DIR / "cert.pem", CERT_DIR / "key.pem", CERT_DIR / "ips.txt"
    ips = lan_ips()
    if cert_p.exists() and key_p.exists() and ip_p.exists() and ip_p.read_text() == ",".join(ips):
        return cert_p, key_p, ips
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "vla-webui-v2")])
    san = [x509.DNSName("localhost")] + [x509.IPAddress(ipaddress.ip_address(i)) for i in ips]
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=365))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .sign(key, hashes.SHA256()))
    key_p.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                        serialization.PrivateFormat.TraditionalOpenSSL,
                                        serialization.NoEncryption()))
    cert_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    ip_p.write_text(",".join(ips))
    return cert_p, key_p, ips


# 화면이 1~3초마다 같은 내용을 묻는 요청(서보 각도·로그·상태·촬영 진행)은
# 성공하면 서버 창에 안 찍는다. 실패(4xx·5xx)와 버튼 동작(POST)은 그대로 찍힌다.
_QUIET_GET = ("/api/servos", "/api/log", "/api/status", "/api/collect")


class _QuietPollFilter(logging.Filter):
    def filter(self, record):
        try:
            _, method, path, _, status = record.args
            if method == "GET" and int(status) < 400 and path.split("?")[0] in _QUIET_GET:
                return False
        except Exception:
            pass
        return True


def _log_config():
    """uvicorn 은 시작할 때 로그 설정을 새로 깔아서, 필터를 설정 안에 넣어 준다."""
    import copy
    from uvicorn.config import LOGGING_CONFIG
    cfg = copy.deepcopy(LOGGING_CONFIG)
    cfg.setdefault("filters", {})["quiet_poll"] = {"()": _QuietPollFilter}
    cfg["handlers"]["access"].setdefault("filters", []).append("quiet_poll")
    return cfg


def main():
    ap = argparse.ArgumentParser(description="VLA Web UI v2 (vlm_control_v3 + Jetson :5001)")
    ap.add_argument("--port", type=int, default=8443)
    ap.add_argument("--jetson", default=None, help="Jetson 카메라 스트림 주소 (예: http://<IP>:5000)")
    ap.add_argument("--agent-port", type=int, default=5001, help="Jetson jetson_agent.py 포트 (기본: 5001)")
    ap.add_argument("--provider", choices=["auto", "gemini", "openai", "claude", "ollama", "local"], default=None,
                    help="VLM 공급자 (기본: auto = Gemini -> Ollama -> Local 자동 폴백)")
    ap.add_argument("--http", action="store_true", help="HTTPS 없이 실행 (localhost 전용 시험)")
    a = ap.parse_args()
    load_settings()
    if a.jetson:
        STATE["jetson_url"] = a.jetson.rstrip("/")
        save_settings()
    STATE["agent_port"] = a.agent_port
    STATE["provider"] = a.provider
    log(f"서버 v2 시작 (카메라: {STATE['jetson_url']} | 제어: {agent_base_url()} | 엔진: vlm_control_v3)")
    if a.http:
        print(f"\n접속 주소: http://localhost:{a.port}\n", flush=True)
        uvicorn.run(app, host="0.0.0.0", port=a.port, log_config=_log_config())
        return
    cert, key, ips = ensure_cert()
    main_ip = main_lan_ip()
    print("\n접속 주소")
    print(f"  이 PC        : https://localhost:{a.port}")
    if main_ip:
        print(f"  다른 기기    : https://{main_ip}:{a.port}   (PC와 같은 Wi-Fi에 연결한 휴대폰·노트북)")
    else:
        print("  다른 기기    : 주소를 못 찾음. 아래 중 PC와 같은 Wi-Fi 대역의 주소로 접속")
        for ip in ips:
            if ip != "127.0.0.1":
                print(f"                 https://{ip}:{a.port}")
    print("  첫 접속 때 '안전하지 않음' 경고가 뜨면 → 고급 → 계속 진행\n", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=a.port, ssl_certfile=str(cert), ssl_keyfile=str(key), log_config=_log_config())


if __name__ == "__main__":
    main()
