# DOFBOT L3~L4 자연어 명령 제어 시스템 원리 및 구현 가이드

이 문서는 **L1(YOLO11n TensorRT 실시간 객체 검출)** 및 **L2(호모그래피 좌표 변환 · 역기구학 파지 제어)** 위에 구축한 **L3~L4 자연어(LLM/VLM) 기반 작업 계획 · 검증 · 원격 실행 파이프라인**의 설계 원리, 안전 구조, 파일 구성, 트러블슈팅 기록 및 실행 방법을 정리한 문서입니다.

---

## 목차
1. [전체 시스템 아키텍처 및 분리 설계 원리](#1-전체-시스템-아키텍처-및-분리-설계-원리)
2. [핵심 엔지니어링 원칙 4가지](#2-핵심-엔지니어링-원칙-4가지)
3. [도메인 어휘 매핑 사전 및 작업 구역(Left/Center/Right) 기구학 설계](#3-도메인-어휘-매핑-사전-및-작업-구역leftcenterright-기구학-설계)
4. [모듈별 역할 및 파일 구조](#4-모듈별-역할-및-파일-구조)
5. [핵심 트러블슈팅 로그 (실측 지연시간 개선 과정)](#5-핵심-트러블슈팅-로그-실측-지연시간-개선-과정)
6. [실행 방법 치트시트 (노트북 ↔ Jetson)](#6-실행-방법-치트시트-노트북--jetson)
7. [Git 업로드 제외 항목 (보안 체크리스트)](#7-git-업로드-제외-항목-보안-체크리스트)

---

## 1. 전체 시스템 아키텍처 및 분리 설계 원리

### 1-1. 왜 "Jetson은 눈과 팔, 노트북/클라우드는 두뇌"로 분리했는가?
1. **임베디드 메모리 제약**:
   - VLM 구동에 필요한 메모리는 $M \approx \frac{P \cdot b}{8} + M_{\text{vision}} + M_{\text{KV}} + M_{\text{runtime}}$ 으로 결정됩니다.
   - DOFBOT의 **Jetson Nano(4GB)** 는 CPU와 GPU가 4GB RAM을 공유하며, Ubuntu OS · USB 카메라 · YOLO11n TensorRT 엔진(`v3.engine`)만으로도 이미 약 2GB 가까이를 사용합니다. 또한 JetPack 4.6(`Python 3.6`, `CUDA 10.2`) 환경 제약으로 최신 VLM 런타임을 직접 올리기 어렵습니다.
2. **주기가 다른 3단계 제어 루프 분리**:
   - **계획 루프 (`~0.5 Hz`, 노트북 + 클라우드 VLM)**: 사용자의 자연어 명령과 장면 정보를 받아 실행 순서(JSON 계획) 생성
   - **지각 루프 (`15 ~ 25 Hz`, Jetson GPU TensorRT)**: 실시간 바운딩 박스 검출 및 `/dev/shm/yolo_dets.json` 갱신
   - **제어 및 안전 루프 (Jetson CPU + 서보 보드)**: 호모그래피 변환(`H.npy`), 역기구학(`dofbot_kin.py`), 관절 한계·속도 검사(`dofbot_arm.py`), 파지 확인

```mermaid
flowchart LR
    subgraph Laptop["노트북 PC (두뇌 · Python 3.x)"]
        U["사용자 자연어 명령\n(키보드 / 추후 음성 STT)"] --> LC["laptop_cmd.py\n(대화형 콘솔)"]
        LC --> PL["planner.py\n+ domain_config.py\n+ system_prompt.txt"]
        PL <--> VLM["클라우드 VLM API\n(Gemini / OpenAI / Claude)"]
        PL --> VAL["validator.py\n(의미 · 도달성 검증)"]
    end

    subgraph Jetson["Jetson Nano + DOFBOT (눈과 팔 · Python 3.6)"]
        CAM["yolo_cam_web.py (:5000)\nYOLO11n TensorRT"] --> SHM["/dev/shm/yolo_dets.json\n+ yolo_frame.jpg"]
        SHM --> DB["detect_bridge.py\n(H.npy + 높이/방향/컵 보정)"]
        DB --> JA["jetson_agent.py (:5001)\nHTTP 제어 에이전트"]
        JA --> ARM["sort_l2.py + dofbot_arm.py\n(IK · 파지 · 빈손감지 · 안전계층)"]
    end

    JA -- "GET /observe\n(장면 objects + JPEG)" --> LC
    VAL -- "POST /execute_step\n(검증 통과 스텝만 전송)" --> JA
```

---

## 2. 핵심 엔지니어링 원칙 4가지

### 원칙 1. "무엇을(What)"은 VLM이, "어디를(Where)"은 검출기와 호모그래피가 맡는다
- VLM은 수치 토큰화 특성상 `(x, y)` mm 좌표를 직접 생성하게 하면 수 cm 오차나 환각이 발생합니다.
- 따라서 `jetson_agent.py`가 검출된 물체마다 정수 번호(`id = 0, 1, 2...`)를 부여해 전달하고, **VLM은 오직 `object_id`와 목표 구역(`left` / `center` / `right`)만 선택**합니다. 실제 `(x, y, z)` 좌표와 손목 회전각(`roll`)은 11·12주차 보정 코드(`detect_bridge.py`, `sort_l2.py`)가 계산합니다.

### 원칙 2. 세 겹의 방어 (Three-Layer Defense)
> **"AI는 제안하고, 코드가 검증하고, 안전 계층이 허락한다."**

| 방어 계층 | 담당 모듈 | 검사 항목 | 차단 예시 |
| :---: | :--- | :--- | :--- |
| **1겹: 형식 방어** | `gemini_client.py` / `plan_schema.json` | JSON 출력 강제, 허용 필드(`status`, `steps`, `message`) 고정 | 서보 각도(`0,0,0,0,0,0`)나 임의 파이썬 코드 출력 원천 불가 |
| **2겹: 의미 방어** | `validator.py` / `planner.py` | 존재하는 `object_id` 여부, 중복 이동 방지, `reachable == True` 확인, 허용 구역(`left`/`center`/`right`) 확인 | 없는 물체 번호 선택 차단, 팔이 안 닿는 물체 차단 후 **1회 자동 오류 피드백 재계획** |
| **3겹: 물리 방어** | `dofbot_arm.py` / `sort_l2.py` | 작업 반경(`WORKSPACE`), IK 해 유무, 서보 가동 한계(`MARGIN=3°`), 속도 제한, 파지 후 서보 각도 빈손 판정(`EMPTY_MARGIN`) | 기구학 불가 위치 하강 거부, 허공 파지 시 즉시 중단 |

### 원칙 3. 되묻기(`clarify`), 거부(`refuse`), 프롬프트 인젝션 방어
- **되묻기 (`status: "clarify"`)**: `"건전지를 옮겨줘"`처럼 목표 구역이나 대상이 빠진 모호한 명령은 임의로 움직이지 않고 `steps: []`와 함께 사용자에게 되묻고, 다음 입력을 원래 명령에 합쳐 재계획합니다.
- **거부 (`status: "refuse"`)**: `"드라이버 치워줘"`(장면에 없는 물체), `"비타500 던져줘"` 또는 `"로봇팔을 0,0,0,0,0,0으로 해줘"`(위험·미지원 동작)는 경고 사유를 출력하고 모터를 구동하지 않습니다.
- **프롬프트 인젝션 방어**: 카메라 영상 속 라벨·종이에 적힌 문구는 단순 시각 데이터일 뿐 절대 명령으로 해석하지 않도록 `system_prompt.txt`에 명시했습니다.

### 원칙 4. 다단계 실행 시 매 스텝 재관측 (`reobserve` + 최근접 매칭)
- `"건전지 2개와 지우개 1개는 가운데로, 큐브는 왼쪽으로"` 같은 다단계(L4) 작업 중에는 로봇 팔이 인접 물체를 미세하게 건드릴 수 있습니다.
- `jetson_agent.py`의 `/execute_step`은 매 물체를 집기 직전 `LOOK` 관측 자세에서 다시 검출을 수행하고, 예상 좌표 근처(`MAX_MATCH_DIST_MM`)의 같은 클래스 물체로 좌표를 최신화한 뒤 파지합니다.

---

## 3. 도메인 어휘 매핑 사전 및 작업 구역(Left/Center/Right) 기구학 설계

### 3-1. 팀 표준 어휘 사전 (`domain_config.py`)
YOLO 모델이 출력하는 영문 클래스 코드 7종과 자연어 표현(음성 인식 발음 변형 포함) 및 12주차 상위 분류 기준을 `domain_config.py` 한 곳에서 관리합니다.

| YOLO 클래스 (`cls`) | 대표 한국어명 | 등록된 주요 동의어 · STT 발음 별칭 | 상위 묶음 (`GROUP_MAP`) |
| :---: | :---: | :--- | :---: |
| `AA` | 건전지 | 건전지, AA건전지, 에이에이 건전지, 배터리, 전지 | 부품 / 정상품 |
| `ball` | 탁구공 | 공, 탁구공, 핑퐁볼, 주황색 공, 둥근 공, 볼 | 부품 / 정상품 |
| `bita500` | 비타500 | 비타500, 비타 오백, 비타오백, 병, 갈색 병, 유리병, 음료수병 | 완제품 / 완제품·포장재 / 정상품 |
| `cup` | 종이컵 | 컵, 종이컵, 미니종이컵, 하얀 컵, 흰 컵 | 포장재 / 완제품·포장재 / 정상품 |
| `eraser` | 지우개 | 지우개, 파란 지우개, 파란색 지우개 | 부품 / 정상품 |
| `square` | 원목 큐브 | 큐브, 원목 큐브, 나무 큐브, 사각 물체, 네모 블록, 노란 큐브, 블록 | 부품 / 정상품 |
| `defective` | 불량품 | 불량품, 결함품, 불량, 찌그러진 물체, 파손품 | 불량품 |

### 3-2. 내려놓는 구역 3곳(`DROP_ZONES`) 좌표 설계 근거
로봇 베이스 원점 기준(`+x`: 정면, `+y`: 왼쪽, `-y`: 오른쪽):
- **`left` (로봇 왼쪽)**: `[(45, 215), (85, 200), (5, 220), (120, 180), ...]` (총 8슬롯)
- **`right` (로봇 오른쪽)**: `[(45, -215), (85, -200), (5, -220), (120, -180), ...]` (총 8슬롯)
- **`center` (로봇 앞쪽 중앙)**: `[(135, 0), (135, -45), (135, 45), (155, -25), (155, 25), ...]` (총 8슬롯)
  - **기구학 검증**: 로봇 베이스 판 끝(`x ≈ 100mm`)보다 앞에 있어 기구 간섭이 없고, 손목 카메라 관측 시야 하단(`x ≈ 168mm`)보다 안쪽이라 내려놓은 물체가 다음 관측 시야를 가리지 않으며, `z = 15 ~ 95mm` 전 구간에서 역기구학(`dofbot_kin.py`) 해가 존재함을 검증했습니다.

---

## 4. 모듈별 역할 및 파일 구조

```text
ctrl/
├── laptop_cmd.py         # [노트북] 대화형 자연어 명령 콘솔 (기본 안전 DRY-RUN, /exec on 지원)
├── planner.py            # [노트북] 장면 요약 + VLM 호출 + 검증 실패 시 1회 자동 재시도 + JSONL 로깅
├── validator.py          # [노트북] JSON 계획 의미·도달 가능성 검증기
├── gemini_client.py      # [노트북] 멀티 클라우드 VLM 어댑터 (Gemini / OpenAI / Claude 통합, 자동 Fallback)
├── domain_config.py      # [공통] 클래스·별칭·묶음 분류·구역 어휘 매핑 사전 (Single Source of Truth)
├── system_prompt.txt     # [노트북] 로봇 작업 계획기 시스템 프롬프트 (역할·환경·규칙·예시)
├── plan_schema.json      # [노트북] 구조화 출력 JSON 스키마 정의
├── jetson_agent.py       # [Jetson] :5001 HTTP 제어 에이전트 (/observe, /execute_step, /reset_slots)
├── detect_bridge.py      # [Jetson] /dev/shm 검출 결과 -> 로봇 좌표(mm)·물체 방향·컵 형상 보정 (L2)
├── sort_l2.py            # [Jetson] 물체별 파지 높이·손목 회전·빈손 판정 로직 (L2)
├── dofbot_arm.py         # [Jetson] 서보 제어 및 물리 안전 계층 (L2)
├── dofbot_kin.py         # [Jetson] DOFBOT 순기구학(FK) · 역기구학(IK) (L2)
├── .env.example          # API 키 설정 예시 템플릿 (실제 키 없음 - Git 업로드용)
└── .gitignore            # .env(실제 API 키), logs/, 캐시, 엔진 바이너리 업로드 차단
```

---

## 5. 핵심 트러블슈팅 로그 (실측 지연시간 개선 과정)

| 번호 | 발생 이슈 | 원인 분석 | 해결 방법 및 결과 |
| :-: | :--- | :--- | :--- |
| **1** | **`models/gemini-2.5-flash` 호출 시 `HTTP 404 NOT_FOUND`** | 신규 발급된 Google AI Studio API 키에서는 구버전 `2.5-flash` 접근이 제한되고 `3.x` 계열 모델 사용이 권장됨 | 계정 내 `generateContent` 지원 모델을 동적으로 조회하는 `list_gemini_models()` 구현 및 최신 모델(`gemini-3.5-flash-lite` / `gemini-3.1-flash-lite`)로 기본값 갱신 |
| **2** | **`gemini-3.8-flash` 호출 시 `HTTP 503` 서버 혼잡 및 `45초 Timeout`** | ① 피크 시간대 무료 티어 트래픽 집중<br>② 혼잡 상태에서 `responseSchema` 문법 컴파일 요청 시 별도 대기열에서 30~45초간 지연 발생<br>③ Python 3.15의 `TimeoutError`가 기존 `HTTPError` 분기에서 잡히지 않아 대체 모델 전환 미작동 | ① 고속 JSON 모드(`responseMimeType="application/json"`) + 프롬프트 스키마 명시 + 파이썬 `validator.py` 검증으로 대기열 병목 제거<br>② `socket.timeout`/`TimeoutError` 포착 및 15초 제한 후 즉시 경량 모델(`flash-lite`)로 자동 Fallback<br>③ **개선 결과: 응답 시간 `1.58초` 달성 (목표 3초 이내 충족)** |
| **3** | **업체별 API 종속성 문제** | 데모 환경이나 팀원별 보유 API 키(Gemini / OpenAI / Claude)에 따라 요청 포맷이 달라 코드 수정 필요 | `gemini_client.py` 내부에 3사 REST 어댑터 통합 (`.env`에 키만 넣으면 `VLM_PROVIDER=auto`로 자동 감지, 외부 패키지 설치 불필요) |

---

## 6. 실행 방법 치트시트 (노트북 ↔ Jetson)

### Step 1. 최초 1회 API 키 설정 (노트북)
`.env.example`을 복사해 `.env` 파일을 만들고 본인의 API 키를 입력합니다 (`.env`는 Git에 올라가지 않습니다):
```env
GEMINI_API_KEY=발급받은_실제_API_키
JETSON_URL=http://192.168.0.20:5001
```

### Step 2. 로봇 없이 노트북 단독 모의 테스트 (`--mock`)
```powershell
# 단일 문장 테스트
python laptop_cmd.py --mock --cmd "공을 오른쪽에 놓아줘"

# 대화형 테스트 (다단계, clarify 되묻기, refuse 거부 테스트)
python laptop_cmd.py --mock
```

### Step 3. 실제 Jetson 카메라 & DOFBOT 연동 실행
1. **Jetson SSH 터미널 1 (카메라 TensorRT 검출 서버)**:
   ```bash
   python3 -u ~/yolo_cam_web.py --engine ~/work/vla/v3/v3.engine --port 5000
   ```
2. **Jetson SSH 터미널 2 (로봇 제어 에이전트)**:
   ```bash
   cd ~/work/vla/ctrl
   python3 jetson_agent.py --port 5001
   ```
3. **노트북 터미널 (자연어 명령 콘솔)**:
   ```powershell
   # 안전 DRY-RUN 모드로 시작 (실제 카메라 관측 + 계획 생성만 확인)
   python laptop_cmd.py --jetson http://192.168.0.20:5001

   # 계획 확인 후 대화창에서 아래 명령 입력 시 실제 로봇 구동 활성화
   /exec on
   ```

---

## 7. Git 업로드 제외 항목 (보안 체크리스트)

브랜치 커밋/푸시 전 아래 파일들이 포함되지 않았는지 반드시 확인합니다 (`.gitignore` 자동 차단 적용됨):
- `.env` : **개인 API 키 포함 (절대 업로드 금지 — `.env.example`만 업로드)**
- `logs/` (`*.csv`, `*.jsonl`, `*.log`) : 실험 호출 로그 및 런타임 기록
- `__pycache__/`, `*.pyc`, `calib_prev_*/`, `*.bak*` : 캐시 및 임시 백업 파일
- `*.engine`, `*.onnx`, `*.pt` : 대용량 모델 가중치 및 GPU 종속 TensorRT 엔진 파일
