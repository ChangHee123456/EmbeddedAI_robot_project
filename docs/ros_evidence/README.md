# ROS 근거 자료 (보너스 "ROS를 활용한 노드 연계 및 최적화 +20")

2026-11-26, **PC sim 기준** (WSL RoboStack Noetic + MuJoCo). 로봇에서 Jetson(Melodic)으로 다시 측정하면 실물 값으로 교체할 것.

## 1. 노드 연계 — `ros_graph_sim.png` / `.svg`
실행 중인 ROS 마스터에서 읽어 자동 생성 (rqt_graph 와 같은 정보).
- 파란색 = 실물에서도 그대로 쓰는 노드 3개: `planner_node` (계획·조율), `vision_node` (검출→로봇 좌표), `arm_node` (집고 놓기)
- 주황색 `sim_world` = PC 시험용. 실물에서는 이 자리가 팔 장치(Arm_Lib)와 YOLO 서버(yolo_cam_web.py)
- 흐름: `/vla/command` → planner → `/vision/request` → vision → `/vision/scene` → planner → `/vla/step` → arm → `/arm/result` → planner (반복)
- 기존 제어·비전 코드는 수정 없이 노드가 불러다 씀. 같은 노드 코드가 sim / 실물 둘 다에 붙음 (launch 파일만 다름)

## 2. 기록·재생 — `sim_l2_basic.bag`
물체 7개 장면 1회 실행 동안의 계획·관측·지시·결과 토픽 8종, 62개 메시지 (156 s).
- `rosbag play` 로 재생하면 같은 토픽이 다시 발행됨 (확인함: 재생 중 `/vla/metrics` 수신)
- 쓰임: 실패한 시도를 나중에 그대로 다시 보며 원인 분석, 로봇 없이 계획 노드 시험

## 3. 최적화 — 단계별 시간 `metrics_sim_l2_basic.md`
`planner_node` 가 매 시도마다 `/vla/metrics` 로 발행한 값.

| 단계 | 평균 | 비중 |
|---|---|---|
| 관측 (요청→검출 결과) | 0.76 s | 약 6% |
| 계획 (물체 고르기·IK 확인) | 0.29 ms | ~0% |
| 집고 놓기 (팔 동작) | 12.2 s | 약 94% |

- ROS 통신·계획에 드는 시간은 무시할 수준 → 병목은 팔 이동 (MAX_SPEED 30 deg/s, 시험 단계라 수업 코드의 절반)
- 관측 0.76 s 중 0.5 s 는 팔 흔들림이 멎기를 기다리는 대기(`settle`) → 줄일 후보
- 성공 3/12 는 sim 손가락·마찰 미보정 탓 (ROS 없이 돌려도 같은 양상, Sim2Real 작업에서 다룸)
