# DOFBOT 제어 v3 (`control_v3`)

2026-12-01 실물 좌표 보정 및 파지 안정화 작업을 반영한 Jetson Nano(Python 3.6) 제어 코드 패키지입니다.

## 주요 변경점 (v2 → v3)

| 항목 | 파일 | 내용 |
|---|---|---|
| 베이스 영점 보정 | `dofbot_kin.py` | `S1_ZERO = 85.0°` 반영 (`-5°` 오프셋 제거, 전 영역 좌우 오차 해소) |
| XYZ 보정 | `dofbot_arm.py` | `CORR = (17.5, 0.0, 8.5)` (11/21 터치 + 11/28 C2 큐브·비타500 통합 보정) |
| 크레인 상승/이동 | `dofbot_arm.py`, `sort_l2.py`, `jetson_agent.py` | `[s1, 135, 0, 55, 90]` (`s3=0` 기구 스토퍼 고정, `Z≈252mm`)로 3번 서보 처짐·바닥 긁힘 원천 차단 |
| 비타500 좌표 통일 | `detect_bridge.py` | 정상·불량 비타500 모두 바닥 접점 `(u, y2)` + 반지름 `21mm` 단일 공식 적용 (`HEIGHT=138, RADIUS=21`) |
| 상단 잘림 뚜껑 재확인 | `sort_l2.py` | `y1 <= 15` 키 큰 물체는 손목 `s4 +18°` 올려 뚜껑 확인 후 정상/불량 판정 (`H.npy` 좌표 유지) |
| 불량 4종 형상별 파지 | `detect_bridge.py`, `sort_l2.py` | `infer_defective_shape()`로 불량 비타500 / 찌그러진 컵 / 찌그러진 공 / 빨강 큐브 자동 분기 |
| 물체별 파지 튜닝 | `sort_l2.py` | `CUP_GRIP=178`, `ROUND_FWD=5.0`, `BITA_FWD=-10.0`, `GRASP["bita500"]=(60, 135)`, `_SLOTS` IK 전수 검증 |
| 캘리브레이션 | `calib/H.npy`, `calib/calib.json` | 2026-11-28 v2 6마커(ID 4~9, `near_edge_x=100mm`, `rms=0.20mm`) |

## 실행 방법 (Jetson Nano)

```bash
cd ~/work/vla/ctrl
python3 detect_bridge.py             # 인식 좌표 + 불량 형상 확인 (모터 정지)
python3 sort_l2.py                   # 파지 계획 dry-run
python3 sort_l2.py --execute --once  # 1회 실물 파지 테스트
python3 jetson_agent.py --port 5001  # L3~L5 에이전트 서버 실행
```
