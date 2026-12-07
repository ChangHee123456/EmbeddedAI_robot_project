# DOFBOT 프로젝트 전체 시스템 블록도 (비전 · 제어 · VLA 통합)

2026-12-07 기준 **비전(Vision) · 제어(Control) · VLA(언어·웹 UI)** 3개 파트를 모두 포함한 시스템 블록도입니다.  
발표 자료나 보고서 용도에 따라 **버전 1(비전+제어+VLA 전체 통합 1장)** 또는 **버전 2(비전 / 제어 / VLA 파트별 분리 3장)** 중 골라 쓰실 수 있습니다.

---

## 버전 1. 전체 통합 블록도 (비전 + 제어 + VLA)

```mermaid
flowchart TD
    subgraph TRAIN["오프라인 학습 · 경량화 파이프라인"]
        DATA["데이터 수집 · Roboflow 라벨링 (7클래스: AA/ball/bita500/cup/defective/eraser/square)"]
        COLAB["Google Colab YOLO11n 학습 (v1~v4_3 best.pt → ONNX opset=12)"]
        TRT["Jetson Nano TensorRT FP16 변환 (v4_3.engine · ~30ms)"]
        DATA --> COLAB --> TRT
    end

    subgraph VISION["1. 비전 파트 (Jetson Nano — 눈)"]
        USB["USB 카메라 (640x480)"]
        YCAM["실시간 검출 · 스트리밍 (yolo_cam_web.py :5000 · 박스 ID #N 표시)"]
        CAL["호모그래피 · 형상 추정 (detect_bridge.py · 6마커 H.npy RMS 0.20mm · 불량 4종 형상)"]
        SCAN["다중 시선 보강 (옆 시선 ±17° 회전 복원 · 상단 잘림 손목 +18° 뚜껑 재확인)"]
        IDREG["고정 ID 출석부 (object_registry.py · 3프레임 잡음 제거 · C안 하이브리드 판정)"]
        USB --> YCAM --> CAL --> SCAN --> IDREG
    end

    subgraph VLA["2. VLA · 언어 · 웹 UI 파트 (노트북 PC — 두뇌)"]
        UI["통합 웹 UI (webui_v2 :8443 HTTPS · 음성/텍스트 · SSE 실시간 공유) / CLI (laptop_cmd.py)"]
        INSP["L5 외관 검사원 (inspector.py · 확대 Crop 불량 판정 · NORMAL_ONLY_CLS)"]
        PLAN["L3~L5 VLM 계획기 (planner.py + system_prompt.txt · Gemini → Ollama → 로컬 폴백)"]
        VAL["계획 검증기 (validator.py · 스키마/도달성/중복 ID 검증)"]
        DEC{"판정 결과 (status)"}
        REF["안전 거절 (refuse · 위험 동작/없는 물체/제외 후 0개)"]
        ASK["되묻기 (clarify · 박스 누락/정상·불량 혼합/자동 초기화)"]
        UI --> INSP --> PLAN --> VAL --> DEC
        DEC -- "refuse" --> REF
        DEC -- "clarify" --> ASK --> UI
    end

    subgraph CTRL["3. 제어 파트 (Jetson Nano — 팔 · 안전 계층)"]
        AGENT["제어 에이전트 API (jetson_agent.py :5001 · /observe · /execute_step)"]
        SORT["물체별 파지 전략 (sort_l2.py · 컵 벽/몸통 전환 · AA/eraser roll=0° · 가로 AA -10mm)"]
        KIN["기구학 · 보정 (dofbot_kin.py + dofbot_arm.py · S1_ZERO=85° · CORR 17.5,0,8.5 · I2C 잠금)"]
        MOVE["안전 구동 (수직 하강 · 둥근 물체 옆 접근 · 크레인 운반 s3=0 · 도착 확인)"]
        CHK{"파지 성공 검증"}
        RETRY["자동 재시도 (최대 3회)"]
        BOX["좌/우 실측 박스 배치 완료 (205x110mm 5슬롯)"]
        AGENT --> SORT --> KIN --> MOVE --> CHK
        CHK -- "실패 (서보 빈손 g>=167 / 컵 제자리 60mm 잔류)" --> RETRY --> AGENT
        CHK -- "성공" --> BOX
    end

    TRT --> YCAM
    IDREG --> AGENT
    YCAM -- "MJPEG /video_feed" --> UI
    AGENT -- "장면 JSON + 이미지 + Crop" --> UI
    DEC -- "ok (steps)" --> AGENT
```

---

## 버전 2. 파트별 분리 블록도 (비전 / 제어 / VLA)

### 2-1. 비전(Vision) 파트 블록도

```mermaid
flowchart TD
    subgraph OFF["모델 학습 · 변환 (오프라인)"]
        C1["이미지 수집 (collect.py / collection_web.py)"]
        C2["Roboflow 라벨링 · 증강 (7종: AA, ball, bita500, cup, defective, eraser, square)"]
        C3["Colab YOLO11n 학습 (v4_3 best.pt → ONNX opset=12)"]
        C4["Jetson TensorRT FP16 빌드 (v4_3.engine · 25~35ms)"]
        C1 --> C2 --> C3 --> C4
    end

    subgraph LIVE["실시간 검출 · 좌표화 (Jetson Nano)"]
        V1["USB 카메라 640x480 입력"]
        V2["yolo_cam_web.py (:5000) · TRT 추론 · /dev/shm/yolo_dets.json · #ID 오버레이"]
        V3["detect_bridge.py · 6마커 ArUco 캘리브레이션 H.npy (RMS 0.20mm) → 로봇 좌표 (x,y)"]
        V4["형상 · 컵 기하 추정 (infer_defective_shape 불량 4종 · cup_geometry)"]
        V5["다중 시선 보정 (화면 끝 옆 시선 ±17° · 상단 잘림 손목 +18° 뚜껑 확인)"]
        V6["object_registry.py · 위치 기반 고정 ID · 3프레임 오검출 제거 · C안 하이브리드 판정"]
        V7["jetson_agent.py /observe 출력 (고정 ID · 좌표 · Crop · 주석 이미지)"]
        V1 --> V2 --> V3 --> V4 --> V5 --> V6 --> V7
    end

    C4 --> V2
```

---

### 2-2. 제어(Control) 파트 블록도

```mermaid
flowchart TD
    IN["실행 요청 (/execute_step · object_id + target box)"] --> REOBS["고정 ID 기반 재관측 (최신 좌표·옆 시선 반영)"]
    REOBS --> PLAN{"물체별 파지 전략 선택 (sort_l2.py)"}

    PLAN -- "정상 컵 / 가로·끝잘림 불량 컵 (width>=55mm)" --> P1["벽 파지 cup_grasp (roll=90° · grip=180 · 잘림 시 바닥중심 r=34 h=75 폴백)"]
    PLAN -- "세로 불량 컵 (width<55mm)" --> P2["몸통 파지 (roll=0° · z=30 · grip=170)"]
    PLAN -- "지우개 (eraser)" --> P3["수평 파지 (roll=0° 고정 · z=8 · grip=170)"]
    PLAN -- "건전지 (AA)" --> P4["수평 파지 (roll=0° 고정 · z=8 · grip=170 · 가로 시 -10mm 보정)"]
    PLAN -- "비타500 / 공 / 큐브" --> P5["전용 파지 (bita500: z=60 grip=145 / ball: ROUND_FWD+5 / square: SQUARE_ROLL)"]

    P1 --> KIN
    P2 --> KIN
    P3 --> KIN
    P4 --> KIN
    P5 --> KIN

    subgraph ARM_LAYER["기구학 · 구동 · 안전 계층 (dofbot_kin.py + dofbot_arm.py)"]
        KIN["5축 IK 계산 (S1_ZERO=85° · CORR 17.5,0,8.5 · 작업영역/서보 한계 검사)"]
        BUS["I2C 파일 락 (_BusLock) + 서보 명령 전송 · _check_grip 누락 방지"]
        PICK["하강·파지 (수직 하강 move_vertical / 둥근 물체 옆 접근 pick_side)"]
        CRANE["크레인 운반 ([s1, 135, 0, 55, 90] · ensure_pose 어깨 도착 확인)"]
        KIN --> BUS --> PICK --> CRANE
    end

    CRANE --> DROP["좌/우 실측 박스 배치 (205x110mm · 5슬롯 순환 · 놓기 후 1.2초 대기)"]
    DROP --> VER{"파지 성공 검증"}
    VER -- "일반 물체: 서보 빈손 판별 (EMPTY_MARGIN=3 · g>=167)" --> RES
    VER -- "종이컵 전수: LOOK 복귀 후 60mm 카메라 잔류 확인" --> RES
    RES{"성공?"}
    RES -- "실패" --> RETRY["자동 재시도 (최대 3회)"] --> REOBS
    RES -- "성공" --> OK["완료 보고 및 슬롯 카운트 증가"]
```

---

### 2-3. VLA · 언어 · 웹 UI 파트 블록도

```mermaid
flowchart TD
    subgraph FRONT["사용자 인터페이스"]
        WUI["통합 웹 UI (webui_v2 :8443 HTTPS · 음성 STT/텍스트 · SSE 실시간 목록 동기화 · 긴급정지)"]
        CLI["콘솔 CLI (laptop_cmd.py · UTF-8/CP949 안전 입력 · MOCK/EXECUTE 모드)"]
    end

    subgraph STATE["대화 상태 관리"]
        CHK_IN{"되묻기 답변대기 중?"}
        CANC["취소어 (아니/취소/그만) → 대기 초기화"]
        AUTO["새 전체 명령 (15자+박스+동작어) → 자동 초기화"]
        COMB["기존 명령 + (추가 지정: 답변) 결합"]
        CHK_IN -- "취소어" --> CANC
        CHK_IN -- "새 명령" --> AUTO --> SCENE
        CHK_IN -- "답변 / 일반 명령" --> COMB --> SCENE
    end

    subgraph BRAIN["L3~L5 추론 · 검증 파이프라인"]
        SCENE["장면 수집 (/observe) + shape→real_cls 자동 보강"]
        KWD{"외관/불량 키워드 포함?"}
        INSP["L5 외관 검사원 (inspector.py · 확대 Crop + 정상 기준 비교 · NORMAL_ONLY_CLS)"]
        LLM["VLM 계획기 (planner.py + system_prompt.txt · Gemini → Ollama → planner_local.py 폴백)"]
        VAL["계획 검증기 (validator.py · JSON 스키마/도달성/중복 ID 검사 · 실패 시 1회 재요청)"]
        ST{"status 분기"}
        REF["거절 (refuse · 던지기/파손/서보조작/없는 물체/제외 후 0개)"]
        ASK["되묻기 (clarify · 박스 누락/조건 분기 박스 누락/정상·불량 혼합)"]
        EXEC["실행 요청 (/execute_step 순차 호출 + 결과 보고)"]
        SCENE --> KWD
        KWD -- "예" --> INSP --> LLM
        KWD -- "아니오" --> LLM
        LLM --> VAL --> ST
        ST -- "refuse" --> REF
        ST -- "clarify" --> ASK --> CHK_IN
        ST -- "ok" --> EXEC
    end

    WUI --> CHK_IN
    CLI --> CHK_IN
```
