# 프로젝트 진행 현황 (2026-12-04 기준, 총괄용)

Jetson Nano + DOFBOT 로봇팔로 물체를 인식하고(비전), 말 명령을 계획으로 바꿔(언어), 상자로 옮기는(제어) VLA 텀프로젝트.
브랜치 `changhee` 기준이며, 세부 수치·근거는 아래 각 문서가 원본이다.

## 일정

| 날짜 | 일 |
|---|---|
| **12/8(화) 16:00** | 2026 YU VLA 경진대회 / 최종 데모: L3 100 · L4 100 · L5 50 = 250점 (사람 개입 시 실패) |
| 12/20 | 포트폴리오 제출 |

보너스: 웹 UI·음성 +30, ROS +20

## 분야별 현황

| 분야 | 상태 | 핵심 | 문서 |
|---|---|---|---|
| **비전 (L1)** | v4.3까지 완료 | v2c로 L1 통과(mAP50 0.936, 12.9 FPS) → v3 0.964 → v4.3(관측 정상 병 5/5, 뚜껑 없는 병 13/13). `models/vision_v4_3.onnx` 커밋, Jetson 엔진 빌드됨. Jetson 적용은 제어 쪽과 같이 할 예정 | `vision_2nd_model_validation.md`, `vision_3rd_model.md`, `vision_4th_model.md` |
| **제어 (L2)** | main 머지 완료, 실물 보완 중 | 캘리브 시트 v2, 12/3 집기 진단 기록 추가. 남은 문제: 병이 좌우로 비켜 있으면 위치 오차, 앞쪽 라벨 손상 병 오답 | `control_guide.md`, `20261201_control_v3_work_log.md` |
| **언어 (L3~L5)** | 팀원 개선분 병합 | 클라우드 VLM + 오프라인 로컬 계획기. 애매한 명령 되묻기 강화, 실전 엣지 케이스 10개 해결, 모의 채점 30문항, `--mock-all`(11품목 가상 장면) | `../vlm_control_v3/PROMPT_AND_LOCAL_PLANNER_CHANGELOG.md` |
| **시뮬레이션** | 동작 중 | MuJoCo로 Jetson 코드를 고치지 않고 PC에서 시험. 말 명령 → 가상 팔 실행(`sim/run_sim.py --command`) | `../sim/` |
| **웹 UI (보너스)** | 구현됨 | PC HTTPS 서버, 휴대폰에서 음성 명령 가능 | `../webui/README.md` |
| **ROS (보너스)** | PC 단계 완료 | 노드 3개, sim 시험, 근거 자료(노드 연결도·rosbag·시간 표). 다음은 Jetson(ROS Melodic) 설치와 실물 측정 | `ros_evidence/` |

## 최근 변경 (12/4)

- main의 VLM/VLA 개선을 `changhee`에 병합, v4.3 모델 커밋 → 상세: `20261204_main_merge_v4_3_notice.md`
- 병합 후 로봇 없이 확인: 모의 계획 정상, sim `battery_swap` 성공, sim `bottle_side` 실패(기존 좌우 위치 오차)

## 경진대회 전 남은 일 (요약)

- 비전 v4.3을 Jetson에 적용(제어 변경과 함께)
- 제어: 병 좌우 위치 오차 수정, 물체별 집기 안정화
- 언어: 공개 낱말 표 반영 확인, 되묻기·거부(R6) 시 팔이 안 움직이는지 확인, 관측 뒤 물체가 옮겨졌을 때 다시 찾기(R6-1 복구)
- 전체: 실물로 L3~L5 통합 리허설
- 체크리스트 원본: `20261201_todo.md`
- `changhee` → main PR (아직 안 함)
