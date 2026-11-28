# Embedded AI DOFBOT 프로젝트 (`minjeong` 브랜치)

카메라 비전 객체 인식(**L1**)부터 호모그래피·역기구학 로봇팔 제어(**L2**), 그리고 멀티모달 VLM 기반 자연어 작업 계획·검증·외관 불량 판정·자동 재시도 복구(**L3~L5**)까지 단계별로 구현하고 원리를 정리한 브랜치입니다.

---

## 단계별 폴더 구성 및 바로가기

### 1. L1 — 실시간 객체 검출 (`YOLO11n` → `ONNX` → `TensorRT`)
- [`train_and_export.py`](./train_and_export.py) : Roboflow 7종 데이터셋 학습 및 JetPack 4.6 호환 `ONNX(opset=12)` 변환
- [`yolo_cam_web.py`](./yolo_cam_web.py) : Jetson Nano TensorRT(`FP16`) 추론 및 실시간 MJPEG 웹 스트리밍(`:5000`)

### 2. L2 — 로봇팔 기구학 · 호모그래피 보정 · 파지 제어 (`control/`)
- [`control/robot_arm_control_theory.md`](./control/robot_arm_control_theory.md) : 좌표계 변환, 동차 변환 행렬, 순기구학(FK)·역기구학(IK), 호모그래피 이론 정리
- [`control/dofbot_dimensions_spec.md`](./control/dofbot_dimensions_spec.md) : DOFBOT 실측 링크 길이 및 7종 대상 물체 치수·파지 높이 규격표
- [`control/dofbot_calibration_and_ik_log.md`](./control/dofbot_calibration_and_ik_log.md) : 캘리브레이션 및 IK 검증 실험 로그
- [`control/calibrate_homography.py`](./control/calibrate_homography.py), [`control/move_xyz.py`](./control/move_xyz.py), [`control/move_pose.py`](./control/move_pose.py) : 보정 및 좌표 구동 스크립트

### 3. L3 ~ L5 — VLM 자연어 명령 제어 · 세부 불량 판정 · 자동 복구 (`vlm_control/`)
- **이론 및 구현 총정리 문서**
  - [`vlm_control/VLM_CODE_AND_CONCEPT_NOTE.md`](./vlm_control/VLM_CODE_AND_CONCEPT_NOTE.md) : **(추천 · 먼저 읽기)** 전자공학과 4학년 눈높이 시스템 원리 · 핵심 파이썬 코드 7선 줄별 해설 · 발표 예상 Q&A 총정리
  - [`vlm_control/vlm_theory.md`](./vlm_control/vlm_theory.md) : ViT 패치 토큰화, Self-Attention, CLIP/SigLIP 대조학습, 생성형 VLM 수식, 양자화 및 지연시간 모델 정리
  - [`vlm_control/L3_VLM_GUIDE.md`](./vlm_control/L3_VLM_GUIDE.md) : 노트북(두뇌) ↔ Jetson(눈·팔) 아키텍처, 세 겹의 안전 방어, 도메인 어휘 사전, L5 확대(`Crop`) 불량 검사(`뚜껑 없음`/`라벨 없음`/`라벨 손상`/`찌그러짐`), 빈손 자동 재시도 복구 및 실물 5대 트러블슈팅 기록
- **핵심 실행 코드**
  - [`vlm_control/laptop_cmd.py`](./vlm_control/laptop_cmd.py) : 노트북 자연어 명령 콘솔 (`/obs`, `/inspect`, `/save_ref`, `/exec on`, `/retries`)
  - [`vlm_control/planner.py`](./vlm_control/planner.py) & [`vlm_control/validator.py`](./vlm_control/validator.py) : JSON 작업 계획 생성기 및 의미·도달 가능성 검증기
  - [`vlm_control/inspector.py`](./vlm_control/inspector.py) : L5 물체 확대(`Crop`) 기반 세부 외관 불량 판정기
  - [`vlm_control/domain_config.py`](./vlm_control/domain_config.py) : 클래스·동의어(STT 발음)·상위 분류·구역 매핑 사전
  - [`vlm_control/gemini_client.py`](./vlm_control/gemini_client.py) : Gemini / OpenAI / Claude 통합 VLM 클라이언트 및 혼잡 자동 Fallback
  - [`vlm_control/jetson_agent.py`](./vlm_control/jetson_agent.py) & [`vlm_control/restart_camera.py`](./vlm_control/restart_camera.py) : Jetson `:5001` 제어 서버(이종 클래스 중복 박스 병합 포함) 및 카메라 복구 도구
