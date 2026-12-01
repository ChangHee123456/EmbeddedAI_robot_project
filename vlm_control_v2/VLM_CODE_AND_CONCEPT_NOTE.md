# DOFBOT 자연어·비전 제어 시스템 완벽 해설서 (전자공학과 4학년 눈높이 정리)

> **문서 목적:** 이번 프로젝트에서 우리가 만든 **`자연어 명령 → VLM 판단 → 불량 외관 검사 → 안전 검증 → DOFBOT 로봇팔 구동 및 자동 재시도`** 전체 시스템이 **"왜 이렇게 설계되었고, 각 핵심 파이썬 코드가 정확히 어떻게 돌아가는지"** 전공생(대학교 4학년 캡스톤/임베디드 시스템 수준)이 한 번 읽고 완벽히 이해·발표·질의응답까지 할 수 있도록 쉽게 풀어 쓴 해설서입니다.

---

## 목차
1. [큰 그림부터 잡기: 왜 시스템을 이렇게 나눴을까?](#1-큰-그림부터-잡기-왜-시스템을-이렇게-나눴을까)
2. [배경 원리 5분 요약: YOLO와 VLM은 무엇이 다르고 어떻게 힘을 합치나?](#2-배경-원리-5분-요약-yolo와-vlm은-무엇이-다르고-어떻게-힘을-합치나)
3. [실제 동작 시나리오 추적: 명령 한 줄이 모터 각도가 되기까지](#3-실제-동작-시나리오-추적-명령-한-줄이-모터-각도가-되기까지)
4. [핵심 파이썬 코드 7선 해부 (코드 + 줄별 해설)](#4-핵심-파이썬-코드-7선-해부-코드--줄별-해설)
5. [실전 개발 중 겪은 5가지 문제와 공학적 해결 (트러블슈팅)](#5-실전-개발-중-겪은-5가지-문제와-공학적-해결-트러블슈팅)
6. [발표 대비 교수님 예상 질문 & 모범 답변 5선](#6-발표-대비-교수님-예상-질문--모범-답변-5선)

---

## 1. 큰 그림부터 잡기: 왜 시스템을 이렇게 나눴을까?

로봇 시스템을 설계할 때 가장 먼저 부딪히는 현실적인 문제는 **하드웨어 메모리와 연산 속도의 한계**입니다.

### 1-1. 하드웨어 역할 분담 ("빠른 반사신경은 보드에, 무거운 두뇌는 외부에")
우리가 쓰는 **DOFBOT의 Jetson Nano**는 메모리가 **4GB(CPU·GPU 공유)** 뿐이고, 구형 환경(`Ubuntu 18.04`, `Python 3.6`, `CUDA 10.2`)입니다.
- 이미 OS + USB 카메라 + 실시간 객체 검출기(`YOLO11n TensorRT`)만으로도 약 **2GB**를 쓰고 있습니다.
- 반면 최신 언어·비전 모델(VLM)은 작게 압축(4-bit 양자화)해도 최소 수 GB의 여유 메모리와 최신 라이브러리가 필요합니다:
  $$M_{\text{필요}} \approx \frac{\text{파라미터 수 } P \times \text{비트 수 } b}{8} + M_{\text{비전 인코더}} + M_{\text{KV 캐시}}$$

그래서 실제 산업용 로봇(NVIDIA GR00T, Figure Helix 등)과 똑같이 **주기가 다른 제어 루프를 물리적으로 분리**했습니다:

| 계층 | 비유 | 실행 위치 | 동작 속도(주기) | 담당 역할 |
| :---: | :---: | :---: | :---: | :--- |
| **상위 계획 루프** | 대뇌 (생각·판단) | 노트북 PC + 클라우드 VLM | 명령당 1회 (`~0.5 Hz`) | 한국어 명령 이해, 병뚜껑/라벨 불량 판정, 작업 순서 JSON 작성 |
| **중간 지각 루프** | 눈 (실시간 감시) | Jetson Nano GPU (`TensorRT`) | 초당 15~25장 (`20 Hz`) | 카메라 영상에서 7종 물체 바운딩 박스 실시간 검출 |
| **하위 제어 루프** | 척수·근육 (반사·안전) | Jetson Nano CPU + 서보 보드 | 실시간 (`I2C 시리얼`) | 호모그래피 좌표 변환, 역기구학(IK), 관절 한계 검사, 모터 구동 |

이렇게 나누면 **클라우드 통신이 잠깐 느려지거나 끊기더라도 로봇 팔의 물리 안전 계층은 Jetson 안에서 독립적으로 안전하게 유지**됩니다.

---

## 2. 배경 원리 5분 요약: YOLO와 VLM은 무엇이 다르고 어떻게 힘을 합치나?

### 2-1. 왜 YOLO만으로도 안 되고, VLM만으로도 안 될까?
- **YOLO(`YOLO11n`)의 강점과 한계**:
  - **강점**: `30ms` 만에 물체의 픽셀 네모 박스 `[x1, y1, x2, y2]`를 **수 픽셀 오차 이내로 아주 정확하게** 찾아냅니다.
  - **한계 (닫힌 집합, Closed-set)**: 학습시킨 7개 이름(`AA`, `ball`, `bita500`, `cup`, `defective`, `eraser`, `square`)밖에 모릅니다. *"뚜껑 없는 비타500은 왼쪽에 버리고, 건전지 2개는 가운데 모아줘"* 같은 **복합 조건, 수량, 외관 상태**는 스스로 해석할 수 없습니다.
- **생성형 VLM(`Gemini` 등)의 강점과 한계**:
  - **강점 (열린 어휘 + 추론)**: 영상을 패치(작은 조각) 토큰으로 잘라(`ViT`), 프로젝터(번역기)를 거쳐 거대언어모델(`LLM`)에 넣기 때문에 **사람의 복잡한 한국어 조건문과 미세 외관("뚜껑이 열려 있음", "라벨이 찢어짐")을 재학습 없이 이해**합니다.
  - **한계**: 추론하는 데 **1~2초**가 걸리고, `"x=185.3mm, y=-35.1mm"` 같은 **정밀 숫자를 직접 말하게 하면 토큰 쪼개짐 현상 때문에 수 cm씩 틀리거나 없는 물체를 지어내는 환각(Hallucination)** 이 생깁니다.

### 2-2. 핵심 해법: "번호표(`id`)로 대화하기"
두 모델의 장점만 합치기 위해 **인터페이스를 정수 `id`로 설계**했습니다:
1. **Jetson(YOLO + 호모그래피)** 이 물체들의 정확한 `(x, y)` mm 좌표를 다 계산한 뒤 **`id=0`, `id=1`, `id=2` 번호표**를 붙여 노트북으로 보냅니다.
2. **VLM**은 좌표를 계산할 필요 없이 **"몇 번 `id` 물체를 어느 구역(`left` / `center` / `right`)으로 옮길지"** 만 JSON으로 대답합니다!

---

## 3. 실제 동작 시나리오 추적: 명령 한 줄이 모터 각도가 되기까지

사용자가 노트북에 **`"뚜껑 없는 비타오백은 왼쪽에 버리고, 정상 비타오백은 오른쪽으로 옮겨줘"`** 라고 입력했을 때 내부에서 일어나는 6단계 과정입니다.

```mermaid
sequenceDiagram
    participant User as 사용자 (노트북)
    participant Laptop as laptop_cmd / planner / inspector
    participant VLM as Gemini VLM API
    participant Jetson as jetson_agent (:5001)
    participant Arm as DOFBOT 로봇팔

    User->>Laptop: "뚜껑 없는 비타오백은 왼쪽, 정상은 오른쪽으로"
    Laptop->>Jetson: GET /observe (현재 장면 요청)
    Jetson-->>Laptop: 물체 목록(id=0,1) + 하단 번호표 사진 + 물체별 확대(Crop) 사진
    Note over Laptop: 명령어에 '뚜껑', '정상' 감지 -> L5 외관 검사 자동 실행!
    Laptop->>VLM: [inspector.py] 물체별 확대(Crop) 사진 전송
    VLM-->>Laptop: id=0은 "no_cap(뚜껑 없음)", id=1은 "none(정상품)" 판정
    Laptop->>VLM: [planner.py] 상태가 추가된 장면 JSON + 사용자 명령 전송
    VLM-->>Laptop: {"status":"ok", "steps":[{"object_id":0,"box":"left"}, {"object_id":1,"box":"right"}]}
    Note over Laptop: [validator.py] id 존재·중복·팔 도달 가능(reachable) 코드 검증 통과!
    Laptop->>Jetson: POST /execute_step (id=0 -> left)
    Jetson->>Arm: LOOK 자세 재관측 -> 45mm 높이 파지 -> 빈손 검사(실패 시 재시도) -> left 이동
    Jetson-->>Laptop: 1단계 성공!
    Laptop->>Jetson: POST /execute_step (id=1 -> right)
    Jetson->>Arm: LOOK 자세 재관측 -> 45mm 높이 파지 -> right 이동
    Jetson-->>Laptop: 2단계 성공! 전체 완료
```

---

## 4. 핵심 파이썬 코드 7선 해부 (코드 + 줄별 해설)

실제 우리 브랜치(`vlm_control/`)에 들어 있는 핵심 코드 조각들과 각각의 설계 의도입니다.

---

### ① 도메인 어휘 매핑 사전 — `domain_config.py`
YOLO 모델은 `"AA"`, `"bita500"`, `"square"`라는 영문 코드만 출력하지만, 사람은 `"에이에이 건전지"`, `"비타 오백"`, `"원목 큐브"`, `"완제품"`처럼 다양하게 부릅니다. 하드코딩을 피하고 **단 한 파일(`Single Source of Truth`)** 에서 모든 매핑을 관리하도록 설계했습니다.

```python
# domain_config.py 핵심 발췌
OBJECT_MAP = {
    "AA": {
        "ko": "건전지",
        "aliases": ["건전지", "AA건전지", "AA 건전지", "에이에이 건전지", "배터리", "전지"],
        "group": "부품",
    },
    "bita500": {
        "ko": "비타500",
        "aliases": ["비타500", "비타 500", "비타오백", "비타 오백", "병", "갈색 병", "유리병"],
        "group": "완제품",
    },
    "square": {
        "ko": "원목 큐브",
        "aliases": ["큐브", "원목 큐브", "나무 큐브", "사각 물체", "노란 큐브", "블록"],
        "group": "부품",
    },
    # ... (ball, cup, eraser, defective)
}

GROUP_MAP = {
    "완제품": ["bita500"],
    "포장재": ["cup"],
    "완제품·포장재": ["bita500", "cup"],
    "부품": ["AA", "ball", "eraser", "square"],
    "불량품": ["defective"],
}
```
* **코드 설명**:
  * `aliases`에 음성 인식(STT) 오타 형태(`"비타 오백"`, `"에이에이 건전지"`)까지 미리 등록해 두어, 추후 마이크 입력을 붙여도 수정 없이 매칭됩니다.
  * `GROUP_MAP`을 정의해 두었기 때문에 `"완제품은 오른쪽, 부품은 왼쪽에 분류해줘"` 같은 **상위 개념 명령**도 정확히 해석합니다.

---

### ② 이종 클래스 중복 박스 병합 & 비가림 Crop 생성 — `jetson_agent.py`
실물 테스트에서 **불량 비타500 병 1개**를 놓았는데 YOLO가 `bita500` 박스와 `defective` 박스를 **동시에 겹쳐서 2개로 내보내는 현상**을 해결한 핵심 코드입니다.

```python
# jetson_agent.py 핵심 발췌 1: 겹치는 이종 클래스 박스 하나로 합치기
def _dedupe_overlapping_objects(raw_objs, iou_thres=0.45):
    ordered = sorted(raw_objs, key=lambda o: -o.get("score", 0.0))  # 신뢰도 높은 순 정렬
    kept = []
    for cand in ordered:
        cbox = cand.get("box")
        merged = False
        for prev in kept:
            # 두 박스의 겹침 비율(IoU)이 45% 이상이면 '같은 물체 1개'로 판단!
            if _box_iou(cbox, prev.get("box")) >= iou_thres:
                # defective(기본 높이 40mm)와 bita500(실제 높이 128mm)이 겹쳤다면,
                # bita500으로 계산된 정확한 바닥 (x, y) 좌표와 원래 종류(real_cls)를 살린다!
                if prev["cls"] == "defective" and cand["cls"] != "defective":
                    prev["real_cls"] = cand["cls"]
                    if cand.get("x") is not None and cand.get("y") is not None:
                        prev["x"], prev["y"] = cand["x"], cand["y"]
                merged = True
                break
        if not merged:
            kept.append(cand)
    return kept
```
* **코드 설명**:
  * 기존 `yolo_cam_web.py`는 같은 클래스끼리만 NMS(중복 제거)를 수행합니다. 위 함수는 클래스가 달라도 화면 같은 위치(`IoU >= 0.45`)에 박스가 2개 뜨면 1개로 합쳐 **같은 병을 두 번 집으러 가는 오류를 원천 차단**합니다.
  * 특히 호모그래피 높이 보정 식 $k = \frac{z_{\text{cam}} - h/2}{z_{\text{cam}}}$ 에서 물체 높이 $h$가 틀리면(`40mm` vs `128mm`) 계산된 `(x, y)` 좌표가 `2.6cm`나 밀리는데, 병합 과정에서 `bita500` 쪽 좌표를 보존해 정밀도를 지켰습니다.

```python
# jetson_agent.py 핵심 발췌 2: 병뚜껑이 안 잘리는 상단 35% 확대 Crop & 하단 id 태그
bw, bh = max(1, x2 - x1), max(1, y2 - y1)
pad_x = max(14, int(bw * 0.22))
pad_top = max(24, int(bh * 0.35))   # 중요: 병 입구/뚜껑 유무가 잘리지 않게 위쪽 여백을 35%로 넉넉히 줌
pad_bot = max(12, int(bh * 0.15))
crop = raw_img[max(0, y1 - pad_top):min(h, y2 + pad_bot),
               max(0, x1 - pad_x):min(w, x2 + pad_x)]

# 전체 사진에 id 번호표를 그릴 때는 병뚜껑(y1)을 가리지 않도록 반드시 박스 하단(y2 아래)에 표시!
ty = y2 + th + 6 if (y2 + th + 8 < h) else max(th + 4, y2 - 4)
cv2.putText(annot, "id=%d" % item["id"], (tx + 3, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
```

---

### ③ L5 물체 확대 외관 검사원 — `inspector.py`
전체 `640×480` 사진에서는 병뚜껑이 너무 작아 구분이 어렵기 때문에, 위에서 잘라낸 확대 사진(`crop_b64`)들을 모아 세부 불량(`뚜껑 없음`, `라벨 없음`, `라벨 손상`, `찌그러짐`, `오염`)을 판정합니다.

```python
# inspector.py 핵심 발췌: 스키마에서 'reason(관찰 근거)'을 맨 앞 필드로 배치!
SINGLE_DEFECT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "reason": {"type": "STRING", "description": "뚜껑, 라벨, 형상, 표면을 차례로 관찰한 근거"},
        "real_cls": {"type": "STRING", "enum": ["AA", "ball", "bita500", "cup", "eraser", "square"]},
        "has_cap": {"type": "BOOLEAN"},
        "has_label": {"type": "BOOLEAN"},
        "defect": {"type": "BOOLEAN"},
        "defect_kinds": {
            "type": "ARRAY",
            "items": {"type": "STRING", "enum": ["none", "no_cap", "no_label", "label_damage", "dent", "stain"]},
        },
    },
    "required": ["reason", "real_cls", "has_cap", "has_label", "defect", "defect_kinds"],
}
```
* **왜 `reason`을 맨 위에 두었는가? (자기회귀 모델의 특성 활용)**:
  * LLM/VLM은 앞 토큰부터 한 글자씩 순서대로 생성(`Autoregressive`)합니다.
  * 만약 `defect: true/false`부터 먼저 내뱉게 하면 대충 찍고 나서 그 답에 끼워 맞춘 변명을 쓰지만, **`reason`("병 입구에 주황색 뚜껑이 없고 몸통 라벨은 붙어 있음")을 먼저 출력하게 만들면 그 문장을 근거로 `has_cap: false`, `defect_kinds: ["no_cap"]`을 훨씬 정확하게 추론**합니다.

---

### ④ 작업 계획기 & 오류 피드백 자가 수정 — `planner.py`
검사 결과가 반영된 장면 목록을 VLM에 넘겨 JSON 계획을 받고, 혹시 검증에 걸리면 **오류 이유를 알려주고 딱 1번 스스로 고치게 하는 코드**입니다.

```python
# planner.py 핵심 발췌
plan, parse_errs, meta = _call_once(
    command, slim_scene_str, image_b64, system_prompt, schema, provider=provider, model=model
)
errs = parse_errs if parse_errs else validate(plan, objects)

if errs:
    # 검증기(validator.py)가 잡아낸 오류 사유를 프롬프트에 그대로 덧붙여 1회 재요청
    retry_cmd = "%s\n[이전 계획의 검증 오류 - 반드시 수정해서 다시 계획할 것]: %s" % (
        command, "; ".join(errs)
    )
    plan2, parse_errs2, meta2 = _call_once(
        retry_cmd, slim_scene_str, image_b64, system_prompt, schema, provider=provider, model=model
    )
    errs2 = parse_errs2 if parse_errs2 else validate(plan2, objects)
    plan, errs, meta = plan2, errs2, meta2
```

---

### ⑤ 의미 · 안전 검증기 (세 겹의 방어 중 2겹) — `validator.py`
**"AI의 출력은 명령이 아니라 제안일 뿐이다"** 라는 원칙을 구현한 방화벽 코드입니다.

```python
# validator.py 핵심 발췌
def _is_int(v):
    # 파이썬에서는 bool이 int의 자식 클래스라 isinstance(True, int)가 True가 되는 함정이 있음!
    return isinstance(v, int) and not isinstance(v, bool)

def validate(plan, objects):
    if plan.get("status") not in ("ok", "clarify", "refuse"):
        return ["status 값 오류"]
    if plan["status"] != "ok":
        # 되묻기(clarify)나 거부(refuse)인데 실수로 steps에 동작을 넣었으면 차단!
        return [] if len(plan.get("steps", [])) == 0 else ["비실행 상태에서 steps가 비어있지 않음"]

    by_id = {o["id"]: o for o in objects if _is_int(o.get("id"))}
    errs, used = [], set()
    for idx, st in enumerate(plan.get("steps", [])):
        oid, box = st.get("object_id"), st.get("box")
        if not _is_int(oid) or oid not in by_id:
            errs.append("%d단계: 장면에 없는 object_id=%r" % (idx + 1, oid))
        elif oid in used:
            errs.append("%d단계: 같은 물체(id=%d) 중복 이동" % (idx + 1, oid))
        elif not by_id[oid].get("reachable", True):
            errs.append("%d단계: id=%d 물체는 로봇 팔이 닿지 않음" % (idx + 1, oid))
        used.add(oid)
        if box not in ("left", "center", "right"):
            errs.append("%d단계: 허용되지 않은 구역 %r" % (idx + 1, box))
    return errs
```
* **안전 효과**: 사용자가 `"로봇팔 서보를 0,0,0,0,0,0으로 꺾어줘"` 같은 위험 명령을 내려도 VLM이 `refuse`로 거절할 뿐 아니라, 설령 AI가 오작동해도 JSON 안에 각도나 좌표를 넣을 칸 자체가 없고 `validator.py`가 모두 차단합니다.

---

### ⑥ 피크 시간대 503/타임아웃 자동 우회 어댑터 — `gemini_client.py`
클라우드 API를 로봇에 연결할 때 가장 무서운 **서버 혼잡(`503`)과 무한 대기(`Timeout`)** 를 해결한 통신 코드입니다.

```python
# gemini_client.py 핵심 발췌
per_try_timeout = min(int(timeout), 15) if not explicit_model else int(timeout)
try:
    # 1차 시도: 빠른 기본 모델(gemini-3.5-flash-lite) + 고속 JSON 모드 호출 (temperature=0)
    return _call_single_gemini_model(api_key, model_name, body, per_try_timeout, retries=0)
except RuntimeError as primary_err:
    if explicit_model or not getattr(primary_err, "retriable", False):
        raise
    # 503 혼잡이나 15초 Timeout 발생 시, 계정 내 다른 가용 모델 목록을 조회해 즉시 자동 전환!
    fallbacks = _list_gemini_fallback_models(api_key, exclude={model_name})
    for alt in fallbacks[:3]:
        print("  [자동 전환] %s 응답 지연/혼잡 -> '%s' 모델로 전환합니다..." % (model_name, alt))
        try:
            text, meta = _call_single_gemini_model(api_key, alt, body, 20, retries=0)
            meta["fallback_from"] = model_name
            return text, meta
        except RuntimeError:
            continue
    raise primary_err
```
* **핵심 포인트**: 외부 라이브러리(`pip install`) 없이 파이썬 내장 `urllib.request`만으로 **Gemini · OpenAI · Claude 3사를 모두 지원**하도록 구현해, 어떤 PC나 Python 버전(`3.6 ~ 3.15`)에서도 설치 오류 없이 즉시 돌아갑니다.

---

### ⑦ 서보 피드백 빈손 감지 & 물리 보정 재시도 — `laptop_cmd.py` & `jetson_agent.py`
별도의 힘(Force) 센서나 촉각 센서 없이도 **DOFBOT의 6번 그리퍼 서보 각도 읽기 기능**을 이용해 파지 성공 여부를 판단하고 재시도합니다.

```python
# 1) jetson_agent.py: 서보 6번 각도로 빈손 감지
arm.pick(gx, gy, z_grasp=z, grip=grip, lift=sort_l2.LIFT, round_obj=rnd, roll=roll)
time.sleep(0.3)
g = arm.read_servos()[5]  # 현재 그리퍼(6번 서보)의 실제 닫힌 각도 읽기
# 목표 닫힘값(170도)까지 끝까지 다 닫혔다면(>= 168도) 사이에 물체가 없는 '빈손' 상태!
# (실측값: 물체를 제대로 쥐면 부피 때문에 116~164도에서 멈춤)
if g is not None and g >= grip - margin:
    arm.gripper(arm.GRIP_OPEN)
    return False, "빈손 감지 (그리퍼 %d / 닫는 값 %d)" % (g, grip), None
```

```python
# 2) laptop_cmd.py: 실패 시 중단하지 않고 재관측 + 물리 보정 재시도
for attempt in range(1, max_attempts + 1):
    res = _http_json("%s/execute_step" % jetson_url.rstrip("/"), method="POST", payload={
        "cls": o["cls"],
        "real_cls": o.get("real_cls"),            # 불량 병도 원래 bita500이면 45mm 높이로 파지!
        "x": cur_x, "y": cur_y, "box": box,
        "reobserve": True,                         # 매 시도마다 LOOK 자세에서 새 좌표 재측정
        "z_offset": -2.0 if attempt > 1 else 0.0,  # 재시도 시 2mm 더 낮게 내려가 확실히 파지
        "match_radius": 140.0 if attempt > 1 else 95.0, # 그리퍼에 밀려 굴러간 물체까지 추적
    })
    if res.get("matched_xy"):
        cur_x, cur_y = res["matched_xy"]           # 밀려난 최신 좌표로 추격 기준점 갱신
    if res.get("ok"):
        break
```

---

## 5. 실전 개발 중 겪은 5가지 문제와 공학적 해결 (트러블슈팅)

1. **`responseSchema` 대기열 45초 타임아웃 → `1.58초`로 단축**
   * **원인**: 피크 시간대에 복잡한 스키마 컴파일 옵션을 켜서 호출하면 클라우드 서버 별도 큐에서 45초간 멈추는 현상 발생.
   * **해결**: 서버 컴파일 병목이 없는 고속 JSON 모드(`responseMimeType="application/json"`)로 바꾸고 파이썬 `validator.py`에서 엄격히 검증하도록 역할을 옮겨 응답 속도를 **1.58~2.80초**로 단축.
2. **불량 비타500 병 1개가 2개 물체로 중복 인식되던 문제 해결**
   * **원인**: YOLO NMS가 같은 클래스끼리만 박스를 합쳐서, 불량 병 1개 위에 `bita500` 박스와 `defective` 박스가 동시에 생성됨.
   * **해결**: `IoU >= 0.45` 교차 클래스 병합 함수를 추가하고, 병합 시 `bita500`의 높이(`128mm`) 보정 좌표를 채택해 위치 오차(`2.6cm`)까지 해결.
3. **실물 파지 실패(빈손) 시 작업 중단 → 2차 재시도 자동 성공 입증**
   * **결과**: 실제 비타500 실험 로그(`13:37:14`)에서 1차 시도 빈손(`168°`) 발생 후, 자동으로 `LOOK` 복귀 → 재관측(`175.3→172.6mm`) → `-2mm` 깊이 보정 재시도를 거쳐 16초 뒤(`13:37:30`) 정밀 파지(`124°`)에 성공함.
4. **박스 상단 라벨 텍스트가 병뚜껑을 가리는 현상 해결**
   * **해결**: 전체 영상의 `id` 번호표는 바운딩 박스 **하단**에만 그리고, `inspector.py`에는 상단 여백 35%를 확보한 무손실 `Crop` 이미지를 전달함.
5. **학교 공용 Wi-Fi 환경의 IP 변동 및 권한 분리 대응**
   * **해결**: 접속 주소를 코드에 박지 않고 `.env`(`JETSON_URL`)로 분리하여 보안(공인 IP 비노출)과 이동성을 동시에 확보함.

---

## 6. 발표 대비 교수님 예상 질문 & 모범 답변 5선

**Q1. 왜 Jetson Nano 보드 안에서 바로 VLM을 돌리지 않고 노트북/클라우드와 통신하게 했나요?**
> **A.** Jetson Nano는 4GB 메모리를 CPU와 GPU가 공유하며 OS와 TensorRT YOLO 검출기만으로 이미 약 2GB를 사용합니다. 최소 2B~4B급 VLM을 4-bit 양자화해도 가중치와 비전 인코더, KV 캐시를 합치면 약 2.5~3GB 이상이 추가로 필요해 메모리 부족(OOM)이 발생하고 Python 3.6 환경 제약도 있습니다. 따라서 실시간성이 중요한 비전 검출(20Hz)과 안전 제어 루프는 Jetson에 두고, 무거운 의미 추론(0.5Hz)만 외부 두뇌로 분리하는 계층형(System 1 / System 2) 구조를 채택했습니다.

**Q2. YOLO가 이미 물체를 찾는데 왜 VLM이 필요한가요? 반대로 VLM에게 바로 좌표를 물어보면 안 되나요?**
> **A.** YOLO는 빠르고 픽셀 좌표가 정확하지만 미리 학습한 7개 클래스 이름밖에 몰라 *"뚜껑 없는 병만 왼쪽에 버려줘"* 같은 복합 조건이나 세부 외관을 다루기 어렵습니다. 반대로 VLM은 조건 추론과 외관 이해는 뛰어나지만 숫자 좌표를 토큰으로 생성할 때 수 cm 오차가 납니다. 그래서 **어디에 있는지(`x, y` 좌표)** 는 YOLO+호모그래피가 계산해 `id`를 붙이고, **무엇을 어디로 옮길지(`id`와 `box` 선택)** 만 VLM이 결정하도록 분업했습니다.

**Q3. LLM/VLM이 환각(Hallucination)으로 없는 물체를 고르거나 위험한 각도를 지시하면 어떻게 막나요?**
> **A.** 형식·의미·물리 **3중 방어 계층**으로 막습니다. 1차로 출력 형식을 `{object_id, box}` JSON으로만 제한해 서보 각도나 임의 좌표를 내보낼 통로 자체를 없앴고, 2차로 `validator.py`가 실제 존재하는 `id`인지·중복은 없는지·역기구학 도달 가능(`reachable`) 상태인지 검사해 틀리면 차단 후 1회 재계획시키며, 3차로 `dofbot_arm.py`에서 작업 반경(`WORKSPACE`)과 서보 각도 한계를 다시 검사합니다.

**Q4. '뚜껑 없는 비타500'과 '라벨 손상 비타500'은 YOLO 재학습 없이 어떻게 구분했나요?**
> **A.** 전체 `640×480` 영상에서는 병뚜껑이 너무 작아 패치 해상도가 부족하므로, YOLO가 찾은 바운딩 박스에 상단 여백 35%를 더해 오려낸 확대(`Crop`) 이미지를 `inspector.py`가 VLM에 먼저 보내 판정합니다. 이때 관찰 근거(`reason`: 뚜껑→라벨→외형 순)를 먼저 서술하게 한 뒤 불량 열거형(`no_cap`, `no_label`, `label_damage` 등)과 원래 물체 종류(`real_cls="bita500"`)를 도출해 파지 높이(`45mm`)까지 복원했습니다.

**Q5. 그리퍼에 별도 힘 센서가 없는데 물체를 못 잡은 것(빈손)을 어떻게 알고 재시도하나요?**
> **A.** DOFBOT 6번(그리퍼) 서보 모터의 현재 각도 피드백(`Arm_serial_servo_read(6)`)을 활용했습니다. 닫기 명령(`170°`)을 보냈을 때 허공을 집으면 `168~169°`까지 끝까지 닫히지만, 실제 물체를 쥐면 물체 두께 때문에 `116~164°` 사이에서 멈춥니다. 따라서 `168°` 이상이면 빈손으로 판정해 즉시 그리퍼를 열고 관측 자세(`LOOK`)로 복귀한 뒤, 물체가 밀려났을 가능성을 고려해 탐색 반경을 `140mm`로 넓히고 파지 높이를 `2mm` 낮춰 자동 재시도합니다.
