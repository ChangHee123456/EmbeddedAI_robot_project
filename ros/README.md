# vla_ros — ROS1 노드 (보너스 "ROS 활용 +20")

기존 코드(`vlm_control_v3`, `yolo_cam_web.py`)는 **수정하지 않고** 노드로 감쌌다. ROS 없이 `python3 sort_l2.py` 로 돌리는 기존 방식도 그대로 된다.
메시지는 전부 `std_msgs/String`(JSON) — Melodic(Jetson, Py3.6)·Noetic(PC, Py3.12) 공통, 빌드(catkin_make) 불필요.

```
/vla/command ─▶ planner_node ─/vision/request─▶ vision_node ─/vision/scene─▶ planner_node
                     │                         (detect_bridge)
                     └─/vla/step─▶ arm_node ─/arm/result─▶ planner_node     (sort_l2.pick_and_place)
                     └─/vla/metrics (단계별 시간), /vla/done
PC 시험: sim_world (MuJoCo) 가 팔 장치(/sim/servo_*)·YOLO 서버(/sim/dets) 자리를 대신
```

| 노드 | 하는 일 | 기존 코드 |
|---|---|---|
| vision_node | 요청 받으면 검출 → 로봇 기준 mm | `detect_bridge.detect / enrich` |
| planner_node | 관측 → 고르기 → 팔 지시 → 결과 반복, 시간 측정 | `sort_l2.plan / side_of / FAILED` |
| arm_node | 물체 하나 집어 놓기 | `sort_l2.pick_and_place`, `dofbot_arm` |
| sim_world | (PC 전용) MuJoCo 실시간 | `sim/sim_core.py` |

## PC (WSL Ubuntu 26.04, RoboStack Noetic)
```bash
source ~/ros_env.sh
export ROS_PACKAGE_PATH=/mnt/c/Users/js033/EmbeddedAI_robot_project/ros:$ROS_PACKAGE_PATH
roslaunch vla_ros sim.launch scene:=cube view:=true     # 3D 창, 자동으로 "sort" 시작
rqt_graph                                                # 노드 연결도
rosbag record -O sim.bag /vla/metrics /vla/step /arm/result /vision/scene
```
빠른 반복 시험(성공률 표)은 ROS 없이 `python sim/run_sim.py --trials N` (15배 빠름). ROS sim 은 실시간.

## Jetson (Melodic, 설치 후)
```bash
source /opt/ros/melodic/setup.bash
export ROS_PACKAGE_PATH=~/work/vla/ros:$ROS_PACKAGE_PATH     # 이 ros/ 폴더를 복사한 위치
# 먼저 yolo_cam_web.py (v3, 검출 내보내기 버전) 실행
roslaunch vla_ros real.launch                  # 계산만: 모터 안 움직임 (서보 명령만 출력)
roslaunch vla_ros real.launch execute:=true    # 실제 동작 — 반드시 사람 확인 후
rostopic pub -1 /vla/command std_msgs/String "data: sort"
```

## 첫 시험 (2026-11-26, PC sim)
- cube: 1/1 성공, `run_sim.py` 와 같은 결과 (끝 위치 49,-211)
- l2_basic: ROS 2/7, ROS 없이 1/7 — 실패 양상 같음 (sim 손가락·마찰 미보정, ROS 문제 아님)
- 지연: 관측 0.71~0.79 s, 계획 < 1 ms, 집고 놓기 9~18 s (실시간 sim)
