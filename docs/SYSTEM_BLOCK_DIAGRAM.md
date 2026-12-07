# DOFBOT VLA 시스템 전체 블록도

2026-12-07 기준 최신 제어(`vlm_control_v3`), 비전(`v4_3` + 고정 ID), 통합 웹 UI(`webui_v2`)가 반영된 시스템 블록도입니다.  
발표·보고서 용도에 따라 **버전 1(전체 통합 1장)** 또는 **버전 2(영역별 분리 3장)** 중 선택해서 사용할 수 있습니다.

---

## 버전 1. 전체 통합 블록도 (End-to-End)

```mermaid
flowchart TD
    subgraph USER["사용자 · 노트북 PC (두뇌 / UI)"]
        UI["사용자 입력 (웹 UI webui_v2 :8443 / CLI laptop_cmd.py)"]
        CLR["되묻기 상태 관리 (취소어·새 명령 자동 초기화)"]
        INSP["L5 외관 검사원 (inspector.py · 확대 Crop 불량 판정)"]
        PLAN["L3~L5 VLM 계획기 (planner.py + system_prompt.txt · shape→real_cls)"]
        VAL["계획 검증기 (validator.py · 스키마·도달성 검증)"]
        DEC{"판정 결과 (status)"}
        REF["거절 (refuse · 위험 동작/없는 물체/제외 후 0개)"]
        ASK["되묻기 (clarify · 박스 누락/정상·불량 혼합)"]
    end

    subgraph VISION["Jetson Nano — L1 비전 · 인식"]
        CAM["실시간 검출 (yolo_cam_web.py :5000 · YOLO11n TensorRT v4_3)"]
        DET["좌표·형상 변환 (detect_bridge.py · H.npy 호모그래피 · 옆 시선 ±17°)"]
        REG["고정 ID 출석부 (object_registry.py · C안 하이브리드 판정)"]
    end

    subgraph CTRL["Jetson Nano — L2 제어 · 파지 · 검증 (jetson_agent.py :5001)"]
        AGENT["제어 에이전트 (/observe · /execute_step)"]
        TYPE{"물체별 파지 분기 (sort_l2.py)"}
        CUPW["정상 컵 / 가로·끝잘림 불량 컵 (cup_grasp · roll=90° · grip=180 · 잘림 시 바닥중심 폴백)"]
        CUPN["세로 불량 컵 (몸통 파지 · roll=0° · z=30 · grip=170)"]
        ERA["지우개 (roll=0° 고정 · z=8 · grip=170)"]
        AA["건전지 (roll=0° 고정 · z=8 · grip=170 · 가로 시 -10mm 보정)"]
        ETC["비타500 / 공 / 큐브 (전용 파지 · BITA_FWD / ROUND_FWD / SQUARE_ROLL)"]
        ARM["로봇 팔 구동 (dofbot_arm.py + dofbot_kin.py · IK·크레인 운반)"]
        CHK{"파지 성공 검증"}
        RETRY["자동 재시도 (최대 3회)"]
        DONE["좌/우 박스 배치 완료 (205x110mm 실측 슬롯)"]
    end

    UI --> CLR --> AGENT
    CAM --> DET --> REG --> AGENT
    AGENT -- "장면 JSON + 이미지 + Crop" --> INSP --> PLAN --> VAL --> DEC
    DEC -- "refuse" --> REF
    DEC -- "clarify" --> ASK --> CLR
    DEC -- "ok (steps)" --> AGENT
    AGENT --> TYPE
    TYPE --> CUPW --> ARM
    TYPE --> CUPN --> ARM
    TYPE --> ERA --> ARM
    TYPE --> AA --> ARM
    TYPE --> ETC --> ARM
    ARM --> CHK
    CHK -- "실패 (서보 빈손 g>=167 / 컵 제자리 60mm 잔류)" --> RETRY --> AGENT
    CHK -- "성공" --> DONE
```

---

## 버전 2. 영역별 분리 블록도

### 2-1. 전체 시스템 아키텍처 (PC ↔ Jetson Nano)

```mermaid
flowchart LR
    subgraph PC["노트북 PC (두뇌 · UI)"]
        UI["웹 UI (webui_v2 :8443) / CLI (laptop_cmd.py)"]
        VLM["VLM 계획·검증 (inspector.py → planner.py → validator.py)"]
    end

    subgraph JETSON["Jetson Nano (엣지 보드)"]
        L1["L1 비전 (:5000 · YOLO11n TRT v4_3 + detect_bridge + object_registry)"]
        L2["L2 제어 에이전트 (:5001 · jetson_agent + sort_l2 + dofbot_arm/kin)"]
        HW["DOFBOT 6축 로봇 팔 + USB 카메라"]
    end

    UI --> VLM
    VLM -- "HTTP /observe · /execute_step" --> L2
    L1 -- "실시간 스트림 + 검출 결과" --> L2
    L1 -- "MJPEG /video_feed" --> UI
    L2 <--> HW
```

---

### 2-2. L3~L5 VLM 계획 · 안전 거절 · 되묻기 흐름도

```mermaid
flowchart TD
    CMD["사용자 자연어 명령 입력"] --> NEW{"답변대기 중 새 명령/취소어?"}
    NEW -- "취소어 (아니/취소/그만)" --> CANCEL["대기 초기화"]
    NEW -- "완전한 새 명령 (15자+박스+동작어)" --> RESET["이전 대기 자동 해제"] --> OBS
    NEW -- "일반 명령 / 되묻기 답변" --> OBS["장면 조회 (/observe) + shape→real_cls 보강"]

    OBS --> COND{"불량·외관 키워드 포함?"}
    COND -- "예" --> INSP["L5 확대 Crop 외관 검사 (inspector.py)"] --> PLAN
    COND -- "아니오" --> PLAN["VLM 계획 생성 (planner.py + system_prompt.txt)"]

    PLAN --> VAL["검증기 (validator.py · 스키마/도달성/중복 ID)"]
    VAL --> ST{"status 분기"}
    ST -- "refuse" --> R1["실행 거절 (위험 동작 · 없는 물체 · 제외 후 0개)"]
    ST -- "clarify" --> C1["되묻기 (박스 누락 · 정상/불량 혼합 · 조건 분기 박스 누락)"] --> CMD
    ST -- "ok" --> EXEC["단계별 실행 (/execute_step)"]
```

---

### 2-3. L2 물체별 파지 · 실패 검증 흐름도

```mermaid
flowchart TD
    OBJ["파지 대상 선택 (고정 ID 기반 재관측)"] --> TYPE{"물체 형상 분류"}

    TYPE -- "정상 컵 / 가로·끝잘림 불량 컵 (width>=55mm)" --> CUPW["벽 파지 cup_grasp (roll=90° · grip=180 · z=h-15)"]
    CUPW --> CUPFB["상단·좌우 잘림 시 바닥중심 (x,y) + 실측 (r=34, h=75) 폴백"]
    TYPE -- "세로 불량 컵 (width<55mm)" --> CUPN["몸통 파지 (roll=0° · z=30 · grip=170)"]
    TYPE -- "지우개 (eraser)" --> ERA["수평 파지 (roll=0° 고정 · z=8 · grip=170)"]
    TYPE -- "건전지 (AA)" --> AA{"배치 방향"}
    AA -- "세로 배치" --> AAV["수평 파지 (roll=0° 고정 · z=8 · grip=170)"]
    AA -- "가로 배치 (width>1.3*depth)" --> AAH["로봇 쪽 -10mm 보정 (AA_HORIZ_FWD) + roll=0° · z=8 · grip=170"]
    TYPE -- "비타500 / 공 / 큐브" --> ETC["전용 파지 (bita500: z=60 grip=145 / ball: ROUND_FWD / square: SQUARE_ROLL)"]

    CUPFB --> VER_CUP["종이컵 전수 사후 검증 (LOOK 복귀 후 반경 60mm 제자리 잔류 확인)"]
    CUPN --> VER_CUP
    ERA --> VER_SRV["서보 빈손 판별 (EMPTY_MARGIN=3 · g>=167 이면 빈손)"]
    AAV --> VER_SRV
    AAH --> VER_SRV
    ETC --> VER_SRV

    VER_CUP --> RES{"성공 여부"}
    VER_SRV --> RES
    RES -- "실패" --> RETRY["자동 재시도 (최대 3회)"] --> OBJ
    RES -- "성공" --> BOX["좌/우 박스 슬롯 배치 완료"]
```
