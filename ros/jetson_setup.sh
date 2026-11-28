#!/bin/bash
# Jetson Nano (JetPack 4 / Ubuntu 18.04) 에 ROS Melodic 설치 + 우리 노드 실행 준비.
# 모터는 움직이지 않는다. 단계별로 멈추며, 이미 된 단계는 건너뛴다.
#   bash jetson_setup.sh check     # 0) 상태 확인만 (설치 안 함)
#   bash jetson_setup.sh install   # 1~3) 설치 (sudo 비밀번호 필요, 인터넷 필요)
set -u
MODE=${1:-check}

echo "== 0) 상태"
lsb_release -ds 2>/dev/null; python3 --version; free -h | sed -n 2p; df -h / | tail -1
if [ -d /opt/ros ]; then ls /opt/ros; else echo "/opt/ros 없음 (ROS 미설치)"; fi
ping -c1 -W2 packages.ros.org >/dev/null 2>&1 && echo "인터넷: packages.ros.org 연결됨" || echo "인터넷: packages.ros.org 연결 안 됨"
[ "$MODE" = "check" ] && { echo "(check 만 함. 설치는: bash $0 install)"; exit 0; }

echo "== 1) ROS Melodic 설치 (ros-base: roscore, rospy, rosbag)"
if [ ! -f /opt/ros/melodic/setup.bash ]; then
  sudo apt-get install -y curl gnupg2 lsb-release || exit 1
  # 공식 서명 키 (18.04 는 apt-key 사용 가능). 키가 바뀌었거나 만료면 apt-get update 에서 에러 -> 출력 보고 대응
  curl -sSL https://raw.githubusercontent.com/ros/rosdistro/master/ros.key | sudo apt-key add - || exit 1
  echo "deb http://packages.ros.org/ros/ubuntu bionic main" | sudo tee /etc/apt/sources.list.d/ros-latest.list
  sudo apt-get update 2>&1 | tail -5
  sudo apt-get install -y ros-melodic-ros-base || { echo "!! 설치 실패: 키/저장소 문제일 수 있음 -> 출력 그대로 Claude 에게"; exit 1; }
else
  echo "이미 설치됨"
fi

echo "== 2) Python 3 에서 rospy 쓰기"
pip3 install --user rospkg catkin_pkg pyyaml 2>&1 | tail -2

echo "== 3) 확인"
source /opt/ros/melodic/setup.bash
python3 -c "import rospy, std_msgs.msg; print('python3 rospy ok')" || echo "!! python3 rospy 실패 -> Claude 에게"
grep -q "ros/melodic/setup.bash" ~/.bashrc || echo "source /opt/ros/melodic/setup.bash" >> ~/.bashrc
grep -q "work/vla/ros" ~/.bashrc || echo 'export ROS_PACKAGE_PATH=$HOME/work/vla/ros:$ROS_PACKAGE_PATH' >> ~/.bashrc
echo "다음: ros/ 폴더를 ~/work/vla/ros 로 복사 -> 새 터미널에서 roslaunch vla_ros real.launch (계산만)"
