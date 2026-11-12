임베디드 AI 로봇 프로젝트: YOLO11 실시간 객체 검출 가이드우리 팀의 로봇 팔(Yahboom DOFBOT)이 카메라로 물체를 빠르고 정확하게 인식할 수 있도록 데이터셋 제작 → AI 모델 학습 → 젯슨 나노(Jetson Nano) 최적화 배포까지 진행한 전체 과정과 AI 협업 기반 문제 해결 내역을 정리한 문서입니다.한눈에 보는 전체 흐름데이터 준비 (Roboflow): 인식할 물체 7종류의 사진에 정답 박스(라벨링)를 그리고 밝기와 각도를 변환해 데이터를 불렸습니다.   AI 모델 학습 (Google Colab): 무료 고성능 GPU 환경인 코랩에서 YOLO11n 모델을 학습시키고 젯슨 나노 호환용 파일(best.onnx)로 변환했습니다.로봇 보드 실전 배포 (Jetson Nano): 젯슨 나노 내부에서 그래픽카드 가속 엔진(best.engine)으로 변환한 뒤, 웹 브라우저를 통해 실시간 카메라 인식 화면을 송출합니다.1단계: 데이터셋 구축 및 사진 전처리 (Roboflow)Roboflow의 embeddedgroup2s-workspace 내 object-detected 프로젝트에서 학습 데이터를 구축했습니다.   클래스 구성 (총 7종): 0번 AA(건전지), 1번 ball(공), 2번 bita500(비타500), 3번 cup(컵), 4번 defective(불량품), 5번 eraser(지우개), 6번 square(사각형)로 라벨링했습니다.   해상도 통일 (Resize): 원본 비율을 유지하고 여백을 검은색으로 채우는 Fit (black edges) 방식으로 모든 사진을 640 x 640 크기로 맞췄습니다.   데이터 증강 (Augmentation): 조명 변화에 대비해 밝기(Brightness)를 -15%에서 +15%로 다변화하고, 카메라 기울어짐에 대응하도록 회전(Rotation)을 -10°에서 +10°로 설정했습니다.   Markdown![라벨링 작업](./라벨링.jpg)
![해상도 설정](./해상도%20설정.png)
![밝기 설정](./밝기%20설정.png)
![회전 설정](./회전설정.png)
2단계: 코랩(Colab)에서 모델 학습 및 변환하기Roboflow에서 YOLOv11 포맷으로 데이터를 내려받아 학습한 뒤, 구형 젯슨 나노에서도 읽을 수 있는 ONNX(opset 12) 포맷으로 내보내는 코드입니다.Python# 1. 패키지 설치 및 데이터셋 다운로드
!pip install roboflow ultralytics

from roboflow import Roboflow

rf = Roboflow(api_key="여기에_ROBOFLOW_API_KEY_입력")
project = rf.workspace("embeddedgroup2s-workspace").project("object-detected")
version = project.version(1)
dataset = version.download("yolov11")
Python# 2. 폴더 경로 자동 보정 및 YOLO11n 학습 실행
from ultralytics import YOLO
import torch
import yaml
import os

device = 0 if torch.cuda.is_available() else 'cpu'
yaml_path = f"{dataset.location}/data.yaml"

with open(yaml_path, 'r') as f:
    data_config = yaml.safe_load(f)

data_config['path'] = dataset.location
data_config['train'] = 'train/images'

# valid 폴더가 없을 경우 train 폴더로 자동 대체
valid_dir = os.path.join(dataset.location, 'valid', 'images')
if os.path.exists(valid_dir):
    data_config['val'] = 'valid/images'
else:
    data_config['val'] = 'train/images'

# test 폴더가 없을 경우 설정에서 제거하여 에러 방지
test_dir = os.path.join(dataset.location, 'test', 'images')
if os.path.exists(test_dir):
    data_config['test'] = 'test/images'
elif 'test' in data_config:
    del data_config['test']

with open(yaml_path, 'w') as f:
    yaml.safe_dump(data_config, f)

model = YOLO("yolo11n.pt")
results = model.train(
    data=yaml_path,
    epochs=50,
    imgsz=640,
    batch=16,
    device=device
)
Bash# 3. 학습 완료된 가중치(best.pt)를 구형 TensorRT 호환용 ONNX(opset 12)로 변환
yolo export model=/content/runs/detect/train-3/weights/best.pt format=onnx opset=12
3단계: 젯슨 나노에서 실행하는 방법 (팀원 공용 매뉴얼)젯슨 나노 홈 폴더(/home/nano/)에 best.onnx와 yolo_cam_web.py가 준비되어 있습니다. 최초 1회만 엔진 변환을 수행하고, 평소에는 2번 카메라 실행 명령어만 입력하면 됩니다.1. 최초 1회: TensorRT 가속 엔진(best.engine) 생성
젯슨 나노 SSH 터미널에서 아래 명령어를 실행하여 FP16 양자화 엔진을 생성합니다(약 2~5분 소요).Bash/usr/src/tensorrt/bin/trtexec \
  --onnx=/home/nano/best.onnx \
  --saveEngine=/home/nano/best.engine \
  --fp16 \
  --workspace=1024
2. 평소 테스트 시: 카메라 초기화 및 실시간 웹 서버 실행
기존 카메라 점유 프로세스를 해제한 뒤 추론 스크립트를 실행합니다.Bash# 기존 카메라 점유 프로세스 강제 종료
sudo fuser -k /dev/video0

# 실시간 객체 검출 웹 스트리밍 시작
python3 ~/yolo_cam_web.py --engine ~/best.engine --conf 0.45
실행 후 같은 네트워크의 PC 웹 브라우저에서 http://192.168.0.20:5000 으로 접속하면 바운딩 박스, 클래스 이름, FPS가 실시간으로 출력됩니다.4단계: AI 협업을 통한 핵심 문제 해결 (Troubleshooting)프로젝트 개발 과정에서 발생한 4가지 주요 기술적 문제를 AI와의 협업을 통해 원인을 진단하고 해결했습니다.문제 1: 코랩 학습 시 검증 데이터셋(valid) 누락으로 인한 FileNotFoundError원인: Roboflow에서 데이터셋을 내보낼 때 모든 이미지가 train 폴더에만 할당되어, 기본 data.yaml이 참조하는 valid/images 경로를 찾지 못해 학습이 중단되었습니다.AI 협업 해결: Python의 os.path.exists와 PyYAML을 활용해 학습 전 실제 디렉터리 존재 여부를 검사하고, valid나 test 폴더가 없으면 자동으로 train 경로로 우회하거나 키를 삭제하는 전처리 스크립트를 작성해 해결했습니다.문제 2: 원격 SSH 환경의 카메라 출력 불가 및 스트리밍 렉(Lag) 현상원인: VS Code SSH 원격 접속 환경에서는 cv2.imshow() 기반의 GUI 창을 직접 띄울 수 없고, 초기 웹 스트리밍 코드(cam_web.py)는 웹 요청마다 카메라 하드웨어에 중복 접근해 심한 끊김과 장치 충돌을 유발했습니다.AI 협업 해결: 백그라운드 전용 캡처 스레드(threading.Thread)가 카메라 프레임을 공유 메모리에 지속 갱신하고 Flask 웹 서버는 최신 프레임만 읽어 브로드캐스팅하는 멀티스레드 구조(cam_web2.py)로 재설계하여 끊김 없는 실시간 스트리밍을 구현했습니다.문제 3: 구형 젯슨 나노(JetPack 4.6 / Python 3.6)의 YOLO11 미지원 문제원인: DOFBOT의 젯슨 나노 보드는 Python 3.6 기반이라 Python 3.8 이상을 요구하는 최신 ultralytics 패키지를 설치할 수 없고, 기본 ONNX 변환 버전(opset 17+)도 구버전 TensorRT에서 파싱 에러가 발생했습니다.AI 협업 해결: 코랩에서 ONNX 변환 시 opset=12 옵션을 지정해 하위 호환성을 확보하고, 젯슨 나노에서는 무거운 외부 프레임워크 없이 내장 trtexec로 생성한 엔진을 PyCUDA와 OpenCV로 직접 구동하는 독립 실행형 추론 파이프라인(yolo_cam_web.py)을 구축했습니다.문제 4: 실전 테스트 시 장소나 배경이 바뀌면 인식률이 급격히 떨어지는 현상원인: 모든 학습용 사진을 흰색 종이 배경 위에서만 촬영한 탓에, 모델이 물체 고유의 특징 대신 '흰 배경과 물체 사이의 뚜렷한 경계선'까지 함께 암기해버리는 배경 편향(Background Bias) 및 조명 의존성 문제가 발생했습니다.   AI 협업 해결: 단기적으로는 실행 시 검출 신뢰도 임계값(--conf)을 0.45에서 0.25로 낮춰 복잡한 배경에서도 검출이 이루어지도록 조치했으며, 근본적인 해결을 위해 실제 로봇 작업대 등 다양한 배경의 사진을 추가 촬영하고 모자이크(Mosaic) 증강을 결합하는 데이터셋 개선 계획을 수립했습니다.Bash# 배경이 복잡한 장소에서 시연할 때 검출 기준치를 낮춰 실행하는 명령어
python3 ~/yolo_cam_web.py --engine ~/best.engine --conf 0.25
