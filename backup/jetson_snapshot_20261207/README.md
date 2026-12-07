# 젯슨 제어 코드 백업 (2026-12-07 18:4x)

젯슨 `~/work/vla/ctrl/*.py`를 그대로 복사한 것입니다. **작업자 확인 전 백업**이며, `vlm_control_v3/`에는 반영하지 않았습니다.
젯슨 폴더는 깃과 연결돼 있지 않아서, 깃에 없는 작업이 사라지지 않게 남겨 둡니다.

## main(`d7c66a5`)과 다른 파일

| 파일 | 젯슨 수정 시각 | 내용 |
|---|---|---|
| `sort_l2.py` | 12-07 17:56 | 박스 자리 실측 재보정 (가운데 왼 (15, 168), 오 (25, -168)), 놓는 높이 = 박스 벽(66mm) 위 10mm, 물체 높이에 맞춘 접근 높이(`approach_lift`) |
| `dofbot_arm.py` | 12-07 18:16 | 잡으러 갈 때 느린 이동(`APPROACH_SPEED` 25도/초), 잡는 기울기 고정 단계 하강 |
| `jetson_agent.py` | 12-07 17:56 | 위 두 기능 사용 (`approach_lift`, `drop_height`) 2줄 |
| `planner_local.py`, `domain_config.py`, `gemini_client.py`, `validator.py` | 그 이전 | **main보다 예전 버전** (계획은 웹서버 PC에서 돌므로 젯슨 사본은 안 쓰임). 되살리지 말 것 |

## 쓰는 법
- 작업자가 확인한 뒤 `sort_l2.py`, `dofbot_arm.py`, `jetson_agent.py`만 `vlm_control_v3/`로 옮겨 커밋합니다.
- 계획 쪽 파일(위 표 마지막 줄)은 옮기지 않습니다.
