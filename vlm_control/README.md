# DOFBOT VLM 자연어 제어 · 불량 판정 · 자동 복구 (`vlm_control/`)

13주차 **Vision-Language Models (L3 ~ L5)** 단계의 이론 문서와 실제 DOFBOT 연동 코드 모음입니다.

- **전공생 눈높이 핵심 코드 해부 & 발표 Q&A 해설서**: [`VLM_CODE_AND_CONCEPT_NOTE.md`](./VLM_CODE_AND_CONCEPT_NOTE.md) *(전체 흐름도 · 핵심 코드 7선 줄별 설명 · 예상 질문/답변 5선)*
- **수학적 원리 정리**: [`vlm_theory.md`](./vlm_theory.md) *(ViT 패치 토큰화 · Self-Attention · CLIP/SigLIP 대조학습 · 생성형 VLM 수식 · 양자화 및 지연시간 모델)*
- **시스템 설계 · 안전 방어 · 트러블슈팅 총정리**: [`L3_VLM_GUIDE.md`](./L3_VLM_GUIDE.md) *(노트북 ↔ Jetson 분리 아키텍처, 세 겹의 방어, L5 확대 Crop 불량 판정, 파지 실패 자동 재시도 및 실물 5대 트러블슈팅)*

## 빠른 실행 요약
1. `.env.example`을 `.env`로 복사한 뒤 본인의 API 키(`GEMINI_API_KEY` 등)와 `JETSON_URL`을 입력합니다.
2. **Jetson Nano**:
   ```bash
   python3 restart_camera.py
   python3 jetson_agent.py --port 5001
   ```
3. **노트북 PC**:
   ```powershell
   # 로봇 없이 모의 테스트
   python laptop_cmd.py --mock
   python laptop_cmd.py --mock-defects

   # 실제 카메라 + DOFBOT 연동
   python laptop_cmd.py --execute
   ```
