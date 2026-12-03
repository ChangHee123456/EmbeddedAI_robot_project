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

---

## 제어 작업 시 먼저 볼 것 (2026-12-01 갱신)

- **이 폴더가 제어(L2~L5)의 기준 폴더입니다.** 제어 코드는 여기만 고치고, `control_v3/`·`vlm_control/`·`vlm_control_v2/` 는 고치지 않습니다.
- 최신 변경 내역·시험 결과·알려진 문제: [`docs/20261201_control_v3_work_log.md`](../docs/20261201_control_v3_work_log.md) (5절)
- Jetson 실행 폴더 `~/work/vla/ctrl/` 은 **git 이 아닙니다.** Jetson 에서 고친 파일은 이 폴더에 다시 반영하세요.
  - 배포: `scp vlm_control_v3/*.py vlm_control_v3/*.json vlm_control_v3/*.txt nano:~/work/vla/ctrl/` + `calib/` (먼저 Jetson 폴더 백업, `.env`·`logs/` 는 Jetson 것 유지)
- `calib/calib.json`: `look_pose=[86,126,0,1,90]` 은 **명령값**, `look_pose_measured=[85,127,0,2,89]` 는 실제 멈춘 각도. 둘을 바꾸지 마세요.

| 구분 | 파일 |
|---|---|
| L2 제어 핵심 | `detect_bridge.py`, `dofbot_kin.py`(`S1_ZERO=85`), `dofbot_arm.py`(`CORR=(17.5,0,8.5)`), `sort_l2.py` |
| 보정·시험 도구 | `calib_by_cube.py`, `calib_from_markers.py`(옛 시트 ID 0~3 기준, v2 미대응), `calib_homography.py`, `touch_test.py`, `click_move.py`, `pick_place_l2.py`, `sheet/` |
| PC 시뮬레이션 | `sim/run_sim.py` (기본 경로가 이 폴더), `ros/vla_ros` |

```bash
# Jetson: L2 분류 (계산만 -> 1개 실행)
python3 sort_l2.py
python3 sort_l2.py --execute --max 1
```
```powershell
# PC: MuJoCo 성공률 (로봇 불필요)
.venv\Scripts\python.exe sim\run_sim.py --scene l2_basic --trials 8 --jitter 10 --roll-sign -1
```

### 2026-12-03 추가 (자세한 내용: work log 5절 6-1)
- **뚜껑 재확인**: `/observe` 때 위가 잘린 병이 있으면 손목을 +18° 올려 다시 판정합니다 (`jetson_agent.TOP_CHECK`, `/observe?topcheck=0` 으로 끔). 병 판정은 입구가 보이는 화면에서만 합니다.
- **집기 진단 기록**: 집을 때마다 `logs/pick_diag_날짜.jsonl` + 쥔 순간 사진 `logs/diag/`. 요약은 `python3 diag_summary.py` (로봇 안 움직임). 끄기 `sort_l2.DIAG = False`
- `dofbot_arm.LIFT_VERTICAL` (쥔 뒤 30mm 수직 상승)은 기본 꺼짐, 실물 진단에서 "빠짐"이 많으면 켜고 시험
