"""VLA 제어 웹 UI 서버 v2 (PC에서 실행, HTTPS, vlm_control_v3 + Jetson :5001 완전 연결).

- 카메라: Jetson MJPEG 스트림(:5000)을 이 서버가 대신 받아 HTTPS로 중계
- 장면(/api/scene): Jetson 에이전트(:5001/observe) 실시간 검출 (미연결 시 경진대회 가상 장면 자동 폴백)
- 계획(/api/chat): vlm_control_v3/planner.py (Gemini + L5 외관검사 + 검증기 + 1회 재계획 + Ollama/로컬 자동 폴백)
- 실행(/api/execute): Jetson 에이전트(:5001/execute_step) 실물 구동 (빈손 재시도 + R6-1 260mm 복구 + R5 결과 보고)
- 수동 제어(/api/control/*): 관측 자세(:5001/move_look), 슬롯 초기화(:5001/reset_slots), 긴급 정지(E-STOP)

실행:  python webui_v2\\server.py --jetson http://<나노IP>:5000
접속:  https://localhost:8443  (또는 --http 옵션으로 http://localhost:8443)
"""
import argparse
import asyncio
import datetime as dt
import ipaddress
import json
import os
import socket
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

# .env 자동 탐색 (webui_v2 -> vlm_control_v3 -> Z:\work\vla\ctrl)
for _env_candidate in (ROOT / ".env", VLM_DIR / ".env", Path(r"Z:\work\vla\ctrl\.env")):
    if _env_candidate.is_file():
        load_env(str(_env_candidate))

CERT_DIR = ROOT / "certs"
LOG_DIR = ROOT / "logs"

app = FastAPI(title="VLA Web UI v2 (Connected)")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

STATE = {
    "jetson_url": "http://192.168.0.20:5000",   # 카메라 스트림 (:5000)
    "agent_port": 5001,                         # jetson_agent.py 제어 포트 (:5001)
    "dry_run": True,
    "estop": False,
    "provider": None,                           # None=auto (Gemini -> Ollama -> Local)
    "retries": 2,
    "pending_cmd": None,                        # clarify(되묻기) 이어 붙이기용
    "last_objects": [],                         # 직전 관측 원본 물체 목록 (execute에서 사용)
    "last_mock": True,
    "log": [],
    "metrics": [],
}
_log_id = 0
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
        json.dumps({"jetson_url": STATE["jetson_url"]}, ensure_ascii=False),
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


async def fetch_live_scene(move_look=False, include_image=False, include_crops=False):
    """Jetson 에이전트(:5001/observe)에서 실시간 장면을 가져온다. 실패 시 실전형 가상 장면으로 폴백."""
    q = f"look={1 if move_look else 0}&image={1 if include_image else 0}&crops={1 if include_crops else 0}"
    url = f"{agent_base_url()}/observe?{q}"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.get(url)
            r.raise_for_status()
            data = r.json()
            if data.get("ok"):
                objs = data.get("objects") or []
                STATE["last_objects"] = objs
                STATE["last_mock"] = False
                return objs, data.get("image_b64"), False
    except Exception:
        pass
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
        "estop": STATE["estop"],
        "mock": not agent_ok,
        "jetson_url": STATE["jetson_url"],
    }


@app.get("/api/settings")
def get_settings():
    prov = STATE["provider"] or os.environ.get("VLM_PROVIDER") or "auto (Gemini -> Ollama -> Local)"
    return {
        "jetson_url": STATE["jetson_url"],
        "dry_run": STATE["dry_run"],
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
    return {"jetson_url": STATE["jetson_url"]}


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
    objs, _, is_mock = await fetch_live_scene(move_look=False, include_image=False, include_crops=False)
    return {"mock": is_mock, "objects": _to_ui_scene(objs)}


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

    full_cmd = text if not STATE["pending_cmd"] else f"{STATE['pending_cmd']} (추가 지정: {text})"
    log(f"명령 수신({'음성' if via == 'voice' else '텍스트'}): {text}", src="user")

    objs, image_b64, is_mock = await fetch_live_scene(move_look=False, include_image=True, include_crops=True)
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

    by_id = {o["id"]: o for o in STATE["last_objects"]}

    # 모의 실행이 켜져 있거나 Jetson 미연결이면 안전하게 시뮬레이션만 수행
    if STATE["dry_run"] or STATE["last_mock"]:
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
        "home": "기본 자세 + 슬롯 초기화",
        "look": "관측 자세",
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

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            if action == "look":
                r = await client.post(f"{agent_base_url()}/move_look", json={})
                r.raise_for_status()
                log("관측 자세(LOOK) 이동 완료", level="ok", src="control")
            elif action == "home":
                await client.post(f"{agent_base_url()}/reset_slots", json={})
                await client.post(f"{agent_base_url()}/move_look", json={})
                log("슬롯 카운터 초기화 + 관측 자세 이동 완료", level="ok", src="control")
            else:
                log(f"{names[action]}: 현재 jetson_agent.py에는 개별 그리퍼 엔드포인트 없음", level="warn", src="control")
    except Exception as e:
        log(f"{names[action]} 실패 (Jetson :5001 연결 확인): {e}", level="error", src="control")
        return JSONResponse({"error": f"Jetson 제어 에이전트 연결 실패: {e}"}, status_code=503)

    return {"ok": True, "estop": STATE["estop"]}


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
        uvicorn.run(app, host="0.0.0.0", port=a.port)
        return
    cert, key, ips = ensure_cert()
    print("\n접속 주소:")
    for ip in ips:
        print(f"  https://{'localhost' if ip == '127.0.0.1' else ip}:{a.port}")
    print("첫 접속 시 '안전하지 않음' 경고 → 고급 → 계속 진행\n", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=a.port, ssl_certfile=str(cert), ssl_keyfile=str(key))


if __name__ == "__main__":
    main()
