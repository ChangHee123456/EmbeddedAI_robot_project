# 2026-12-05 오후 VLA 실물 테스트 오류 수정 및 변경 내역

실물 VLA 분류 테스트 중 발견된 오류와 개선 사항을 정리한 문서입니다.  
모든 수정은 Jetson Nano(`~/work/vla/ctrl/`) 및 저장소 `vlm_control_v3/`에 반영되었습니다.

---

## 1. 파지 오류 수정

### 1-1. 탁구공 파지 시 `NameError: name 'SIDE_MAX_PITCH' is not defined` (HTTP 500)
- **원인**: `dofbot_arm.py` 리팩터링 과정에서 둥근 물체(탁구공) 옆 접근 파지에 쓰이는 상수 `SIDE_BACK`, `SIDE_MAX_PITCH` 정의가 누락되어 공 파지 시마다 500 오류 발생.
- **수정 (`vlm_control_v3/dofbot_arm.py`)**:
  - `SIDE_BACK = 30.0`, `SIDE_MAX_PITCH = 140` 복구.

### 1-2. 불량 종이컵 들 때 미끄러짐 (그리퍼 각도 보완)
- **원인**: 찌그러진 불량 종이컵 몸통 파지 시 `grip=130`은 간격이 넓어(~34mm) 컵을 쥐지 못한 채 들어 올림.
- **수정 (`vlm_control_v3/sort_l2.py`, `vlm_control_v3/jetson_agent.py`, `vlm_control_v3/detect_bridge.py`)**:
  - 불량 종이컵 몸통 파지 그리퍼 닫는 각도를 **`130 → 150`**으로 좁힘 (`z=35.0, grip=150`).
  - 필요 시 정상 종이컵 테두리 벽 파지(`cup_grasp`)로 전환할 수 있도록 `DEFECTIVE_CUP_LIKE_NORMAL = False` 스위치 추가.
  - `jetson_agent.py`에서 VLM이 넘긴 `real_cls`가 `o_eff["real_cls"]`에 확실히 전달되도록 보완.

---

## 2. 불량품 세부 형상 판별(`detect_bridge.py`) 개선

### 2-1. 앞줄 불량 원목 큐브가 `비타500`으로 오분류되던 문제
- **원인**: `infer_defective_shape()`에서 `bita500` 조건이 `square`(빨강 큐브)보다 먼저 검사되어, 앞줄(`x ≈ 163mm`)에서 큐브 박스가 크게 잡히면 병으로 분류됨.
- **수정**: **빨강 큐브(`square`)를 `bita500`보다 먼저 검사**하고 `bita500` 조건에 `red_r < 0.20` 추가.

### 2-2. 흰색 불량 탁구공이 `종이컵`으로 오분류되던 문제
- **원인**: 실제 탁구공은 흰색인데 기존 코드가 주황색(`orange_r >= 0.20`) 및 `white_r < 0.35`로만 공을 판별해 흰색 공이 무조건 `cup`으로 빠짐.
- **수정**: `orange_r >= 0.20` 및 `white_r < 0.35` 제한 제거 → **정사각형 비율 + 공 크기(`20 <= wmm <= 50mm`, `bh <= 220`)** 기준으로 흰색 불량 공 정확히 판별.

### 2-3. 앞줄 흰색 불량 종이컵이 `비타500`으로 오분류되던 문제
- **원인**: `bita500` 조건의 `bh > 250` 및 `y1 <= 15` 분기에 `white_r < 0.25` 검사가 빠져 있어 앞줄에 크게 찍힌 흰색 종이컵이 병으로 잡힘.
- **수정**: `bita500` **전체 조건에 `white_r < 0.25` 필수 적용** + `cup` 최대 높이 `bh <= 260 → 340` 확대.

---

## 3. VLM 외관 검사(`inspector.py`) 오판 방지

### 3-1. 정상 노란 큐브 / 정상 흰색 탁구공을 불량으로 오판하던 문제
- **원인**:
  - 기존 프롬프트가 정상 큐브를 "깨끗한 원목색"으로만 적어두어, 실제 **노란색 + 과일 그림**이 인쇄된 정상 큐브를 `오염/착색(stain)` 불량으로 오판.
  - 정상 흰색 탁구공의 작은 브랜드 로고·조명 그림자를 `얼룩/찌그러짐` 불량으로 오판.
- **수정 (`vlm_control_v3/inspector.py`)**:
  - **YOLO 정상 클래스 신뢰**: YOLO가 정상으로 검출한 `AA`, `eraser`, `ball`, `square`, `cup`은 VLM이 불량으로 뒤집지 않고 그대로 정상품 유지 (`defective`와 `bita500`만 VLM 확대 검사 수행 → 오판 차단 + 응답 속도 개선).
  - 프롬프트에 정상 노란 큐브(원래 인쇄된 그림 정상) 및 흰색 탁구공(작은 로고/그림자 정상) 기준 반영.

### 3-2. YOLO `defective`를 VLM이 정상으로 뒤집던 문제 & `AA`/`eraser` 불량 없음 규칙
- **원인**: 찌그러진 흰색 공(`defective`)을 확대 사진 각도 문제로 VLM이 `정상품`으로 뒤집어 정상 공 명령 시 불량 공까지 함께 이동됨.
- **수정 (`vlm_control_v3/inspector.py`)**:
  - **YOLO가 `defective`로 검출한 물체는 VLM이 절대 `정상품`으로 뒤집지 못하도록** `defect=True` 고정 (VLM은 `real_cls`와 불량 종류만 보완).
  - **`AA`(건전지), `eraser`(지우개)는 불량품이 존재하지 않음**을 프롬프트와 코드 후처리에 모두 반영(`defect=False` 고정).

---

## 4. 지우개 신뢰도 완화 & SSH 콘솔 입력 안정화

### 4-1. 지우개(`eraser`) 신뢰도 기준 `0.50 → 0.40` 완화
- **원인**: 지우개가 `0.45~0.49`로 검출되어도 `MIN_SCORE = 0.50` 때문에 `reachable=False (신뢰도 낮음)`로 차단됨.
- **수정 (`vlm_control_v3/sort_l2.py`, `vlm_control_v3/jetson_agent.py`)**:
  - 다른 품목 오검출 방지를 위해 **지우개에만** `MIN_SCORE_CLS = {"eraser": 0.40}`, `MIN_OBS_SCORE_CLS = {"eraser": 0.40}` 적용.

### 4-2. Windows SSH 한글 입력 `UnicodeDecodeError` 해결
- **원인**: Windows PowerShell(CP949)에서 SSH로 젯슨(UTF-8) `laptop_cmd.py` 실행 시 한글/백스페이스 입력에서 `UnicodeDecodeError` 발생 및 깨진 문자(``)로 `/inspect` 인식 실패.
- **수정 (`vlm_control_v3/laptop_cmd.py`)**:
  - `sys.stdin.buffer.readline()`으로 바이트를 받아 `utf-8 → cp949` 순으로 자동 디코딩하고 제어/깨진 문자(`\ufffd`) 제거.
