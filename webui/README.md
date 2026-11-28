# webui — VLA 제조 셀 웹 화면 (프로토타입)

PC(노트북)에서 띄우는 HTTPS 웹 서버입니다. PC 브라우저나 같은 Wi-Fi의 휴대폰에서 접속합니다.

## 실행

```powershell
cd C:\Users\js033\EmbeddedAI_robot_project
.venv\Scripts\python.exe -m pip install fastapi "uvicorn[standard]" python-multipart cryptography httpx   # 처음 한 번
.venv\Scripts\python.exe webui\server.py                      # Jetson 주소 기본값 http://192.168.0.20:5000
.venv\Scripts\python.exe webui\server.py --jetson http://<나노IP>:5000   # 주소가 다를 때
```

- PC: `https://localhost:8443`
- 휴대폰: `https://<PC의 IP>:8443` (서버 시작 때 주소 목록 출력). 첫 접속 경고 → 고급 → 계속
- 인증서는 `webui/certs/`에 자동 생성됩니다(자체 서명, git 제외). PC IP가 바뀌면 다시 만듭니다.

## 화면 구성

| 위치 | 내용 | 현재 상태 |
|---|---|---|
| 상단 바 | Jetson·카메라·LLM·서보 연결 표시, 모의 실행, 명령 타이머(3분), 긴급 정지 | 연결 표시는 Jetson 스트림 포트만 실제 확인 |
| 좌측 위 | 카메라 스트림 (Jetson `yolo_cam_web.py`를 서버가 중계) | 실제 연결 |
| 좌측 가운데 | 기본 자세·관측 자세·그리퍼 버튼 | 로그만 남김 (로봇 미연결) |
| 좌측 아래 | 행동 로그 / 물체 목록 / 측정값 탭 | 물체 목록은 가짜 장면 |
| 우측 | AI 명령 창구: 텍스트·음성 입력, 계획 카드 [실행]/[취소] | 계획기는 키워드 규칙(mock) |

음성 🎤: Chrome·Edge·안드로이드는 브라우저 음성 인식으로 입력창을 채웁니다. 그 외 브라우저는 녹음 파일을
`/api/audio`로 올리고 `webui/logs/`에 저장합니다(글자 변환은 Gemini 연결 후).

로그는 `webui/logs/ui_YYYYMMDD.jsonl`에도 저장됩니다.

## 나중에 연결할 곳 (server.py)

- `mock_plan()` → 실제 LLM 계획기 + 검증기
- `/api/scene` → Jetson `/dev/shm/yolo_dets.json` + 호모그래피
- `/api/execute`, `/api/control/*` → Jetson 로봇 실행 (안전 계층 통과)
- `/api/audio` → Gemini 음성→글자 변환
