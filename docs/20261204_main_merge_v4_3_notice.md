# 2026-12-04 업데이트 공지 (main 병합 + v4.3 모델)

브랜치 `changhee` 기준. 이 파일은 **각 세션이 최신 상태를 알게 하려는 공지**다. 자기 담당 절을 읽고 알고 있던 내용(인수인계 메모 등)을 갱신하면 된다.

## 공통: 무엇이 바뀌었나

| 커밋 | 내용 |
|---|---|
| `b99e94c` | 내 작업 커밋: 비전 v4.3 도구(`tools/v4_3_*`), 제어 집기 진단(`vlm_control_v3/diag_summary.py` 등), sim 좌우 병 장면 |
| `44d76a0` | **main 병합**: 팀원들의 VLM/VLA 실전용 개선이 들어옴 (아래 언어 절) |
| `cc18c98` | **v4.3 모델** `models/vision_v4_3.onnx` 커밋 (`runs_v2/v4_3/` 학습 결과는 PC에만 있음) |

- 이 커밋들은 모두 깃허브 `changhee`에 푸시됨. main에는 아직 PR 전.
- 병합 충돌은 `sim/scenes.py` 1곳. 장면 3개(`bottle_side`, `bottle_side_r`, `battery_swap`) 모두 남김.
- 자동 병합된 파일: `sim/run_sim.py`, `sim/sim_core.py`, `vlm_control_v3/jetson_agent.py`.
- 병합 뒤 확인(로봇 미사용): `laptop_cmd.py --mock-all --provider local` 정상(11단계 계획), sim `battery_swap` 2/2 성공, sim `bottle_side` 0/1 실패(기존 병 좌우 위치 오차로 추정).

## 비전 세션이 알아둘 것

- v4.3 모델이 이제 저장소에 있음: `models/vision_v4_3.onnx` (커밋 `cc18c98`).
- 비전 도구 `tools/v4_3_*`와 `docs/vision_4th_model.md` 수정분도 커밋됨 (`b99e94c`).
- main에서 비전 파일은 바뀐 것이 없음.

## 제어 세션이 알아둘 것

- 12/3 집기 진단 수정(`dofbot_arm.py`, `jetson_agent.py`, `sort_l2.py`, `diag_summary.py`, `docs/20261201_control_v3_work_log.md`)이 커밋됨 (`b99e94c`).
- main 쪽 `jetson_agent.py` 변경(팀원)과 자동 병합됨.
- main이 `sim/run_sim.py --command` 추가: 한국어 명령 → 계획 → 가상 팔 실행.
- sim 장면에 팀원의 `battery_swap`(AA 2개)이 추가됨.

## 언어(VLM) 세션이 알아둘 것

main에서 들어온 변경 (상세: `vlm_control_v3/PROMPT_AND_LOCAL_PLANNER_CHANGELOG.md`)
- `system_prompt.txt`: 개수 부족·부분 모호·정상/불량 혼합 시 `clarify`로 되묻기 강화
- `planner_local.py`: 실전 엣지 케이스 10개 해결 (절 분리, 조건문, `마지막에`, `~만 빼고`, 도치문 등)
- `laptop_cmd.py --mock-all` (전 품목 11개 가상 장면), `commands_test.json` 17→30문항, `validator.py` MAX_STEPS 8→12
- v4.3 모델이 저장소에 들어옴: `models/vision_v4_3.onnx`
