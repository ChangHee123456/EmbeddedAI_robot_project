"""VLA 제어 웹 UI 서버 (PC에서 실행, HTTPS).

프로토타입 단계: 화면 뼈대 + 가짜(mock) 데이터.
- 카메라: Jetson MJPEG 스트림(:5000)을 이 서버가 대신 받아 HTTPS로 다시 내보냄
  (HTTPS 페이지 안에 http 영상을 직접 넣으면 브라우저가 막기 때문)
- 채팅/계획/실행/로봇 버튼: 아직 실제 연결 없음. 로그에만 기록하고 가짜 응답을 돌려줌
- 음성: 브라우저 음성 인식(글자로 입력창 채움) 또는 녹음 파일을 /api/audio 로 업로드
  (업로드된 음성을 글자로 바꾸는 Gemini 연결은 나중에)

실행:  .venv\\Scripts\\python.exe webui\\server.py
접속:  https://localhost:8443  (휴대폰: https://<PC_IP>:8443, 첫 접속 경고는 '계속' 누르기)
"""
import argparse
import asyncio
import datetime as dt
import ipaddress
import json
import socket
import time
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
CERT_DIR = ROOT / "certs"
LOG_DIR = ROOT / "logs"

app = FastAPI(title="VLA Web UI")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

STATE = {
    "jetson_url": "http://192.168.0.20:5000",  # main() 에서 --jetson 으로 바꿈
    "dry_run": True,
    "estop": False,
    "llm": None,  # 아직 미연결
    "log": [],  # {"id", "t", "level", "src", "msg"}
    "metrics": [],  # 명령별 측정값
}
_log_id = 0
SETTINGS_FILE = ROOT / "settings.json"  # Jetson 주소 등 (장소마다 IP가 바뀌므로 화면에서 바꾸고 저장)


def load_settings():
    try:
        s = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if s.get("jetson_url"):
            STATE["jetson_url"] = s["jetson_url"].rstrip("/")
    except Exception:
        pass


def save_settings():
    SETTINGS_FILE.write_text(json.dumps({"jetson_url": STATE["jetson_url"]}, ensure_ascii=False),
                             encoding="utf-8")


def log(msg, level="info", src="system"):
    global _log_id
    _log_id += 1
    item = {"id": _log_id, "t": dt.datetime.now().strftime("%H:%M:%S"),
            "level": level, "src": src, "msg": msg}
    STATE["log"].append(item)
    STATE["log"] = STATE["log"][-500:]
    LOG_DIR.mkdir(exist_ok=True)
    with open(LOG_DIR / f"ui_{dt.date.today():%Y%m%d}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
    return item


# ---------------- 가짜 장면 (Jetson 연결 전까지) ----------------
MOCK_SCENE = [
    {"id": 0, "name": "ball", "ko": "탁구공", "alias": ["탁구공", "공", "ball"], "x": 182, "y": -40, "conf": 0.91},
    {"id": 1, "name": "bita500", "ko": "비타500", "alias": ["비타", "병"], "x": 215, "y": 35, "conf": 0.88},
    {"id": 2, "name": "AA", "ko": "AA 건전지", "alias": ["건전지", "배터리", "AA"], "x": 240, "y": -5, "conf": 0.84},
    {"id": 3, "name": "square", "ko": "원목 큐브", "alias": ["큐브", "원목", "나무"], "x": 200, "y": 80, "conf": 0.93},
    {"id": 4, "name": "defective", "ko": "불량품", "alias": ["불량"], "x": 260, "y": -70, "conf": 0.77},
]
BOX_KO = {"left": "왼쪽", "center": "가운데", "right": "오른쪽"}


def mock_plan(text):
    """LLM 대신 쓰는 아주 단순한 규칙. 화면 흐름 확인용일 뿐 실제 계획기가 아님."""
    if any(k in text for k in ["춤", "던져", "부숴", "때려"]):
        return {"status": "refuse", "steps": [],
                "message": "그 동작은 할 수 없습니다. 물체를 박스로 옮기는 작업만 가능합니다."}
    box = next((b for k, b in [("왼", "left"), ("가운", "center"), ("중앙", "center"),
                               ("오른", "right")] if k in text), None)
    obj = next((o for o in MOCK_SCENE if any(a.lower() in text.lower() for a in o["alias"])), None)
    if obj is None:
        return {"status": "clarify", "steps": [],
                "message": "어떤 물체를 옮길까요? 화면의 물체 목록에서 골라 주세요."}
    if box is None:
        return {"status": "clarify", "steps": [],
                "message": f"{obj['ko']}을(를) 어느 박스(왼쪽/가운데/오른쪽)에 넣을까요?"}
    return {"status": "ok", "steps": [{"object_id": obj["id"], "box": box}],
            "message": f"{obj['ko']}(#{obj['id']})을 {BOX_KO[box]} 박스로 옮기는 계획입니다."}


# ---------------- 페이지 / 상태 ----------------
@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/status")
async def status():
    jetson_ok = False
    try:
        host = httpx.URL(STATE["jetson_url"]).host
        port = httpx.URL(STATE["jetson_url"]).port or 80
        fut = asyncio.open_connection(host, port)
        r, w = await asyncio.wait_for(fut, timeout=0.8)
        w.close()
        jetson_ok = True
    except Exception:
        pass
    return {
        "jetson": jetson_ok,
        "camera": jetson_ok,  # 지금은 스트림 포트가 열리면 카메라도 정상으로 간주
        "llm": STATE["llm"] is not None,
        "servo": False,  # 로봇 연결 전
        "dry_run": STATE["dry_run"],
        "estop": STATE["estop"],
        "mock": True,
        "jetson_url": STATE["jetson_url"],
    }


@app.get("/api/settings")
def get_settings():
    return {"jetson_url": STATE["jetson_url"], "dry_run": STATE["dry_run"],
            "llm_backend": "mock (미연결)", "stt_backend": "브라우저 음성 인식 / 녹음 업로드"}


@app.post("/api/settings")
async def set_settings(req: Request):
    body = await req.json()
    url = (body.get("jetson_url") or "").strip().rstrip("/")
    if url:
        if not url.startswith("http"):
            url = "http://" + url
        if url.count(":") < 2:  # 포트 생략 시 5000
            url += ":5000"
        STATE["jetson_url"] = url
        save_settings()
        log(f"Jetson 주소 변경: {url}", src="settings")
    return {"jetson_url": STATE["jetson_url"]}


@app.post("/api/dry_run")
async def set_dry_run(req: Request):
    body = await req.json()
    STATE["dry_run"] = bool(body.get("on", True))
    log(f"모의 실행 {'켜짐' if STATE['dry_run'] else '꺼짐'}", src="ui")
    return {"dry_run": STATE["dry_run"]}


@app.get("/api/log")
def get_log(since: int = 0):
    if STATE["log"] and since > STATE["log"][-1]["id"]:  # 서버가 재시작됨 → 처음부터
        since = 0
    return [x for x in STATE["log"] if x["id"] > since]


@app.get("/api/scene")
def scene():
    return {"mock": True, "objects": MOCK_SCENE}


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
    log(f"명령 수신({'음성' if via == 'voice' else '텍스트'}): {text}", src="user")
    t0 = time.perf_counter()
    await asyncio.sleep(0.4)  # 가짜 지연
    plan = mock_plan(text)
    latency = time.perf_counter() - t0
    log(f"계획 [{plan['status']}] {plan['message']} (mock, {latency:.2f}s)", src="planner")
    if plan["status"] == "ok":
        log(f"검증 통과: {len(plan['steps'])}단계", src="validator")
    STATE["metrics"].append({"t": dt.datetime.now().strftime("%H:%M:%S"), "command": text,
                             "status": plan["status"], "latency_s": round(latency, 2),
                             "result": "대기", "backend": "mock"})
    return {"plan": plan, "latency_s": round(latency, 2), "backend": "mock",
            "scene": MOCK_SCENE}


@app.post("/api/execute")
async def execute(req: Request):
    body = await req.json()
    plan = body.get("plan") or {}
    if STATE["estop"]:
        log("긴급 정지 상태라 실행하지 않음", level="warn", src="safety")
        return JSONResponse({"error": "긴급 정지 상태입니다. 해제 후 다시 시도하세요."}, status_code=409)
    mode = "모의 실행" if STATE["dry_run"] else "실행(로봇 미연결이라 모의로 처리)"
    log(f"{mode} 시작: {len(plan.get('steps', []))}단계", src="executor")
    for i, s in enumerate(plan.get("steps", []), 1):
        obj = next((o for o in MOCK_SCENE if o["id"] == s.get("object_id")), {"ko": "?"})
        await asyncio.sleep(0.3)
        log(f"[{i}] pick #{s.get('object_id')} {obj['ko']}", src="robot")
        await asyncio.sleep(0.3)
        log(f"[{i}] place {BOX_KO.get(s.get('box'), s.get('box'))} 박스", src="robot")
    log("완료 (mock)", level="ok", src="executor")
    if STATE["metrics"]:
        STATE["metrics"][-1]["result"] = "성공(mock)"
    return {"ok": True}


@app.post("/api/control/{action}")
def control(action: str):
    names = {"home": "기본 자세", "look": "관측 자세", "grip_open": "그리퍼 열기",
             "grip_close": "그리퍼 닫기"}
    if action == "estop":
        STATE["estop"] = True
        log("긴급 정지 요청 (로봇 미연결: 실제 정지 신호 없음)", level="error", src="safety")
    elif action == "estop_release":
        STATE["estop"] = False
        log("긴급 정지 해제", level="warn", src="safety")
    elif action in names:
        if STATE["estop"]:
            log(f"{names[action]}: 긴급 정지 상태라 무시", level="warn", src="safety")
        else:
            log(f"{names[action]} 요청 (로봇 미연결: 동작 없음)", src="control")
    else:
        return JSONResponse({"error": "알 수 없는 동작"}, status_code=400)
    return {"ok": True, "estop": STATE["estop"]}


@app.post("/api/audio")
async def audio(file: UploadFile = File(...)):
    LOG_DIR.mkdir(exist_ok=True)
    data = await file.read()
    ext = (file.filename or "rec.webm").rsplit(".", 1)[-1]
    path = LOG_DIR / f"audio_{dt.datetime.now():%Y%m%d_%H%M%S}.{ext}"
    path.write_bytes(data)
    log(f"음성 파일 수신 {len(data)/1024:.0f} KB → {path.name} (음성→글자 변환 미연결)", src="voice")
    return {"text": None, "saved": path.name,
            "message": "음성 파일은 받았지만 글자 변환(Gemini 등)이 아직 연결되지 않았습니다."}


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
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "vla-webui")])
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
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8443)
    ap.add_argument("--jetson", default=None,
                    help="Jetson 스트리밍 주소 (예: http://165.229.126.92:5000). 생략 시 마지막 저장값")
    ap.add_argument("--http", action="store_true", help="HTTPS 없이 실행 (localhost 전용 시험)")
    a = ap.parse_args()
    load_settings()
    if a.jetson:
        STATE["jetson_url"] = a.jetson.rstrip("/")
        save_settings()
    log(f"서버 시작 (Jetson 스트림: {STATE['jetson_url']}, 모의 데이터 모드)")
    if a.http:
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
