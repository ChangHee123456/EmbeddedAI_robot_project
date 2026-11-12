# DOFBOT (Jetson Nano) YOLO11n TensorRT 실시간 객체 검출 프로젝트

적응멀티모달인공지능과정 **DOFBOT 로봇 팔 제어 프로젝트**의 **L1 비전 파이프라인**으로, 커스텀 객체 7종을 **Roboflow**로 라벨링하고 **YOLO11n** 학습 및 **ONNX(`opset=12`) → TensorRT(`best.engine`)** 경량화 변환을 거쳐 **Jetson Nano USB 카메라 실시간 웹 스트리밍(`http://192.168.0.20:5000`)** 및 **그리퍼 파지용 중심 좌표 `(cx, cy)` 추출**을 구현한 저장소입니다.

> 💡 **팀원들을 위한 쉬운 개념 설명, 복붙용 명령어, 그리고 '흰 배경 촬영 문제점 및 해결 가이드'는 [`TEAM_GUIDE.md`](./TEAM_GUIDE.md) (또는 [`docs/TEAM_GUIDE.md`](./docs/TEAM_GUIDE.md))를 확인해 주세요!**

---

## 목차
1. [시스템 아키텍처 (L1 → L2 → L3) 및 모델 선정 근거](#1-시스템-아키텍처-l1--l2--l3-및-모델-선정-근거)
2. [환경 및 데이터셋 규격](#2-환경-및-데이터셋-규격)
3. [Step 1. Roboflow 라벨링 및 전처리/증강 전략](#3-step-1-roboflow-라벨링-및-전처리증강-전략)
4. [Step 2. Google Colab YOLO11n 학습 및 ONNX 변환](#4-step-2-google-colab-yolo11n-학습-및-onnx-변환)
5. [Step 3. Jetson Nano TensorRT 엔진 변환](#5-step-3-jetson-nano-tensorrt-엔진-변환)
6. [Step 4. USB 카메라 실시간 객체 검출 및 웹 스트리밍](#6-step-4-usb-카메라-실시간-객체-검출-및-웹-스트리밍)
7. [핵심 트러블슈팅 로그 (4대 이슈 및 해결 과정)](#7-핵심-트러블슈팅-로그-4대-이슈-및-해결-과정)
8. [AI 협업 레퍼런스 및 파일 구조](#8-ai-협업-레퍼런스-및-파일-구조)

---

## 1. 시스템 아키텍처 (L1 → L2 → L3) 및 모델 선정 근거

### 전체 파이프라인 구조
- **L1 (실시간 객체 검출 - 현재 단계)**: USB 카메라(`640×480`) 영상에서 7종 객체를 검출하고 바운딩 박스 $(x_1, y_1, x_2, y_2)$ 및 **파지 중심 좌표 $(cx, cy)$** 를 산출합니다.
- **L2 (고정 규칙 분류 및 그리퍼 제어)**: Keypoint Detection 대신 연산이 가볍고 안정적인 **바운딩 박스 중심점 $(cx, cy)$ + 클래스별 고정 그리퍼 파지 규칙(`pick()`)** 방식을 사용하여 정상 품목(6종)과 불량품(`defective`)을 분류합니다.
- **L3 (음성 명령 처리)**: 외부 STT API로 음성을 텍스트로 변환한 뒤 LLM 프롬프트 엔지니어링을 통해 `{물체, 수량, 목적지}` 구조화 JSON 명령을 추출합니다.

### 왜 `YOLO11n (Nano)` 모델을 선정했는가?
1. **엣지 디바이스 실시간성 확보**: Jetson Nano(4GB)에서 지연 시간(Latency) **30ms 이하**를 달성하려면 가장 경량화된 Nano(`n`) 등급 모델이 필수적입니다.
2. **과적합(Overfitting) 방지**: 검출 대상이 7개 클래스로 명확하므로 무거운 Medium/Large 모델 대신 경량 모델을 사용하는 것이 일반화 성능에 유리합니다.
3. **아키텍처 효율성**: 기존 `YOLOv8n` 대비 최신 **`YOLO11n`** 은 **C3k2 블록** 등을 도입해 더 적은 파라미터로 높은 검출 정확도(mAP)를 제공합니다.

---

## 2. 환경 및 데이터셋 규격

### 하드웨어 및 소프트웨어 환경
- **Target Device**: NVIDIA Jetson Nano (Yahboom DOFBOT, 4GB, IP `192.168.0.20`)
- **OS / Runtime**: JetPack 4.6 / Python 3.6 / TensorRT / PyCUDA / OpenCV
- **Training Environment**: Google Colab (PyTorch, Ultralytics YOLO11, Roboflow API)

### 검출 클래스 (총 7종)
| Class ID | 클래스 이름 | 설명 | 비고 |
| :---: | :---: | :--- | :--- |
| `0` | `AA` | AA 건전지 | 정상 품목 |
| `1` | `ball` | 공 | 정상 품목 |
| `2` | `bita500` | 비타500 | 정상 품목 |
| `3` | `cup` | 컵 | 정상 품목 |
| `4` | `defective` | 불량품 | 불량 분류 대상 (적색 박스 표시) |
| `5` | `eraser` | 지우개 | 정상 품목 |
| `6` | `square` | 사각 물체 | 정상 품목 |

---

## 3. Step 1. Roboflow 라벨링 및 전처리/증강 전략

- **Roboflow 프로젝트**: `embeddedgroup2s-workspace` / `object-detected` (Version 1, Export 포맷: `YOLOv11`)
- **라벨링 원칙 (DOFBOT 그리퍼 파지 최적화)**:
  - 로봇 그리퍼가 바운딩 박스 중심점 $(cx, cy)$을 타겟팅하므로, **바닥 그림자를 배제하고 실제 물체 외곽선에 최대한 타이트하게 바운딩 박스**를 지정합니다.
  - Roboflow의 **SAM 2 / SAM 3 (`Smart Polygon`)** 툴로 정밀 윤곽을 딴 뒤 `YOLOv11` 포맷으로 내보내면 자동으로 사각 바운딩 박스 $(x, y, w, h)$ 좌표만 추출되어 임베디드 보드에는 추가 연산 부담이 남지 않습니다.
- **전처리(Preprocessing) 및 증강(Augmentation)**:
  - **Resize**: 원본 비율을 유지하며 여백을 검은색으로 채우는 `Fit (black edges)` 방식으로 `640 × 640` 통일
  - **Augmentation**: `Brightness` (`-15% ~ +15%`), `Rotation` (`-10° ~ +10°`)

---

## 4. Step 2. Google Colab YOLO11n 학습 및 ONNX 변환

전체 코드는 [`train_and_export.py`](./train_and_export.py)에 포함되어 있습니다.

```python
!pip install roboflow ultralytics

from roboflow import Roboflow
from ultralytics import YOLO
import torch, yaml, os

# 1. Roboflow 데이터셋 다운로드
rf = Roboflow(api_key="YOUR_ROBOFLOW_API_KEY")
project = rf.workspace("embeddedgroup2s-workspace").project("object-detected")
version = project.version(1)
dataset = version.download("yolov11")

# 2. data.yaml 경로 자동 보정 (valid/test 폴더 누락 시 FileNotFoundError 방지)
device = 0 if torch.cuda.is_available() else 'cpu'
yaml_path = f"{dataset.location}/data.yaml"

with open(yaml_path, 'r') as f:
    data_config = yaml.safe_load(f)

data_config['path'] = dataset.location
data_config['train'] = 'train/images'

valid_dir = os.path.join(dataset.location, 'valid', 'images')
data_config['val'] = 'valid/images' if os.path.exists(valid_dir) else 'train/images'

test_dir = os.path.join(dataset.location, 'test', 'images')
if os.path.exists(test_dir):
    data_config['test'] = 'test/images'
elif 'test' in data_config:
    del data_config['test']

with open(yaml_path, 'w') as f:
    yaml.safe_dump(data_config, f)

# 3. YOLO11n 모델 학습 (50 Epochs)
model = YOLO("yolo11n.pt")
results = model.train(data=yaml_path, epochs=50, imgsz=640, batch=16, device=device)
```

### Jetson Nano 호환을 위한 ONNX(`opset=12`) 내보내기
구형 Jetson Nano의 TensorRT 파서 호환성을 위해 `opset=12`를 지정하여 변환합니다.
```bash
yolo export model=/content/runs/detect/train-3/weights/best.pt format=onnx opset=12
```
- **입력 텐서(`images`)**: `1 × 3 × 640 × 640` (FP32)
- **출력 텐서(`output0`)**: `1 × 11 × 8400` (`4` bbox + `7` classes)

---

## 5. Step 3. Jetson Nano TensorRT 엔진 변환

TensorRT `.engine` 파일은 구동 기기의 GPU 아키텍처에 종속되므로, `best.onnx`를 Jetson Nano로 전송한 뒤 보드 내부에서 FP16 엔진으로 빌드합니다.

```bash
# 1. TensorRT FP16 엔진 생성 (약 3~5분 소요)
/usr/src/tensorrt/bin/trtexec \
  --onnx=/home/nano/best.onnx \
  --saveEngine=/home/nano/best.engine \
  --fp16 \
  --workspace=1024

# 2. Python 3.6용 PyCUDA 설치 (최초 1회)
export PATH=/usr/local/cuda/bin:$PATH
pip3 install pycuda
```

---

## 6. Step 4. USB 카메라 실시간 객체 검출 및 웹 스트리밍

```bash
# 1. 기존 카메라(/dev/video0) 점유 프로세스 종료
sudo fuser -k /dev/video0

# 2. 실시간 검출 및 MJPEG 웹 서버 실행 (기본 포트: 5000)
python3 ~/yolo_cam_web.py --engine ~/best.engine --conf 0.45
```
- **웹 스트리밍 접속**: `http://192.168.0.20:5000`
- **출력 정보**: 클래스별 바운딩 박스, 신뢰도 점수, **로봇 팔 제어용 중심 좌표 `(cx, cy)` 점 표시**, 실시간 FPS 및 TensorRT 추론 시간(ms)

---

## 7. 핵심 트러블슈팅 로그 (4대 이슈 및 해결 과정)

### Issue 1. Colab 학습 시 `valid/images` 누락으로 인한 `FileNotFoundError`
- **원인**: Roboflow에서 데이터셋 내보내기 시 모든 이미지가 `train` 폴더에만 배정되어 기본 `data.yaml`의 `valid/images` 참조 에러 발생.
- **해결**: 학습 전 `os.path.exists`와 `PyYAML`로 디렉터리 유무를 검사하여 `valid`가 없으면 `train/images`로 자동 대체하도록 전처리 스크립트 구현.

### Issue 2. 구형 Jetson Nano(Python 3.6)의 `ultralytics` 및 최신 ONNX 미지원
- **원인**: JetPack 4.6(Python 3.6) 환경에는 Python 3.8+ 전용인 `ultralytics` 설치가 불가능하며, 기본 ONNX(`opset 17+`)는 구버전 TensorRT에서 파싱 에러 유발.
- **해결**: Colab에서 `opset=12`로 하위 호환성을 확보해 `best.onnx`를 생성하고, 나노에서는 `ultralytics` 없이 `trtexec` + `PyCUDA` + 순수 `NumPy NMS`만으로 동작하는 독립 실행형 [`yolo_cam_web.py`](./yolo_cam_web.py) 구축.

### Issue 3. SSH 원격 환경의 GUI 출력 불가 및 웹 스트리밍 끊김(Lag) 현상
- **원인**: SSH 원격 접속에서는 `cv2.imshow()` 창을 띄울 수 없고, 웹 요청마다 카메라에 중복 접근하면 프레임 끊김 및 PyCUDA 스레드 컨텍스트 충돌 발생.
- **해결**: 메인 스레드가 카메라 캡처 및 TensorRT GPU 추론을 전담하고, 백그라운드 데몬 스레드가 최신 JPEG 프레임만 브로드캐스팅하는 멀티스레드 구조로 설계.

### Issue 4. 흰 배경 촬영 데이터셋 학습 후 다른 장소에서 인식률이 급감하는 현상
- **원인**:
  1. **배경 편향(Background Bias)**: 흰 종이 위에서만 촬영한 탓에 모델이 물체 고유 특징 대신 *'하얀 배경과 물체 사이의 뚜렷한 경계선 대비'* 를 물체의 일부로 학습함.
  2. **자동 노출 및 조명/그림자 차이**: 흰 배경 촬영 시 카메라 자동 노출(AE)이 화면을 어둡게 보정하며, 단순 밝기 증강(`±15%`)만으로는 실제 공간의 반사광과 그림자를 대체하지 못함.
  3. **Negative Sample 부재**: 복잡한 책상 나뭇결이나 주변 사물을 학습하지 못해 오검출 발생.
- **해결 방안**:
  - **단기 조치**: 실행 시 신뢰도 임계값을 낮춰 실행 (`python3 ~/yolo_cam_web.py --engine ~/best.engine --conf 0.25`)
  - **근본 해결**: ① 실제 로봇 작업대·일반 책상·어두운 배경 등 3~4가지 환경에서 클래스별 30~50장 추가 촬영, ② 물체가 없는 빈 배경 사진(Null Image) 5~10% 추가, ③ 학습 시 `mosaic=1.0`, `mixup=0.15`, `hsv_v=0.4` 증강 적용.

---

## 8. AI 협업 레퍼런스 및 파일 구조

### AI (Google Gemini) 협업 기록
- [1. 전체 아키텍처(L1~L3) 설계, YOLO11n 선정 근거 및 학습/변환 가이드](https://share.gemini.google/NTZMgBi1zoCr)
- [2. Roboflow 라벨링 단축키, SAM 2/3 활용 및 DOFBOT 파지 중심점 최적화](https://share.gemini.google/b8nddYQmwY3d)
- [3. Colab 학습, Jetson Nano TensorRT 변환, 웹 스트리밍 및 4대 트러블슈팅](https://share.gemini.google/8cgpmAQirWsM)

### 저장소 파일 구조
```text
├── README.md                        # 프로젝트 메인 문서 (아키텍처, 파이프라인, 트러블슈팅)
├── TEAM_GUIDE.md                    # 팀원 공유용 쉬운 가이드 & 흰 배경 인식 문제 집중 분석
├── docs/
│   ├── TEAM_GUIDE.md                # 문서 폴더 내 팀원 가이드 사본
│   └── YOLO11_TensorRT_Guide.md     # 문서 폴더 내 전체 기술 가이드 사본
├── train_and_export.py              # (Colab) Roboflow 다운로드 + YOLO11n 학습 + ONNX(opset=12) 변환
├── yolo_cam_web.py                  # (Jetson Nano) TensorRT 추론 + 중심좌표(cx,cy) + 웹 스트리밍
└── best.onnx                        # 학습 완료된 YOLO11n ONNX 모델 파일
```
