# DOFBOT (Jetson Nano) YOLO11n TensorRT 실시간 객체 검출 프로젝트

> 🔄 **최신 비전·제어를 Jetson에 반영하려면 [`docs/APPLY_LATEST.md`](./docs/APPLY_LATEST.md)를 따라 주세요.** (AI에게 맡길 때도 이 문서를 읽게 하면 됩니다.)

적응멀티모달인공지능과정 **DOFBOT 로봇 팔 제어 프로젝트**의 **L1 비전 파이프라인**으로, 커스텀 객체 7종(381장)을 **Roboflow**로 라벨링하고 **YOLO11n** 학습 및 **ONNX(`opset=12`) → TensorRT(`best.engine`)** 경량화 변환을 거쳐 **Jetson Nano USB 카메라 실시간 웹 스트리밍(`http://192.168.0.20:5000`)** 및 **그리퍼 파지용 중심 좌표 `(cx, cy)` 추출**을 구현한 저장소입니다.

> 💡 **팀원들을 위한 쉬운 개념 설명, 학습 결과 해석, 그리고 '흰 배경 촬영 문제점 및 해결 가이드'는 [`docs/TEAM_GUIDE.md`](./docs/TEAM_GUIDE.md)를 확인해 주세요!**
> 📦 **전체 소스코드(`yolo_cam_web.py`, `train_and_export.py`), ONNX 모델(`best.onnx`), 데이터셋 압축본은 [`changhee` 브랜치](https://github.com/ChangHee123456/EmbeddedAI_robot_project/tree/changhee)에 보관되어 있습니다.**

---

## 1. 시스템 아키텍처 (L1 → L2 → L3) 및 모델 선정 근거

### 전체 파이프라인 구조
- **L1 (실시간 객체 검출 - 현재 단계)**: USB 카메라(`640×480`) 영상에서 7종 객체를 검출하고 바운딩 박스 $(x_1, y_1, x_2, y_2)$ 및 **파지 중심 좌표 $(cx, cy)$** 를 산출합니다.
- **L2 (고정 규칙 분류 및 그리퍼 제어)**: Keypoint Detection 대신 연산이 가볍고 안정적인 **바운딩 박스 중심점 $(cx, cy)$ + 클래스별 고정 그리퍼 파지 규칙(`pick()`)** 방식을 사용하여 정상 품목(6종)과 불량품(`defective`)을 분류합니다.
- **L3 (음성 명령 처리)**: 외부 STT API로 음성을 텍스트로 변환한 뒤 LLM 프롬프트 엔지니어링을 통해 `{물체, 수량, 목적지}` 구조화 JSON 명령을 추출합니다.

### 왜 `YOLO11n (Nano)` 모델을 선정했는가?
1. **엣지 디바이스 실시간성 확보**: Jetson Nano(4GB)에서 지연 시간(Latency) **30ms 내외**를 달성하려면 가장 경량화된 Nano(`n`, `2.59M` 파라미터, `6.4 GFLOPs`) 등급 모델이 필수적입니다.
2. **과적합(Overfitting) 방지**: 검출 대상이 7개 클래스로 명확하므로 무거운 Medium/Large 모델 대신 경량 모델을 사용하는 것이 유리합니다.
3. **아키텍처 효율성**: 기존 `YOLOv8n` 대비 최신 **`YOLO11n`** 은 **C3k2 블록** 및 **C2PSA Attention 모듈**을 도입해 적은 연산량으로 높은 검출 정확도(mAP)를 제공합니다.

---

## 2. 환경 및 데이터셋 규격

| 구분 | 학습 및 ONNX 변환 환경 (Google Colab) | 엣지 배포 환경 (Jetson Nano / DOFBOT) |
| :--- | :--- | :--- |
| **GPU / Device** | NVIDIA Tesla T4 (`14,913 MiB`) | NVIDIA Maxwell 128-core GPU (`4GB` 공유 RAM) |
| **OS / Python** | Linux / Python `3.13.16` | Ubuntu 18.04 (JetPack 4.6) / Python `3.6` |
| **핵심 프레임워크** | PyTorch `2.14.1+cu130`, Ultralytics `8.4.210` | TensorRT (`trtexec` FP16), PyCUDA, OpenCV |
| **모델 파일 및 크기** | `best.pt` (`5.5 MB`) → `best.onnx` (`10.2 MB`) | `best.engine` (`9.2 MB`, FP16 최적화) |

### 데이터셋 클래스 구성 (총 381장 / 381개 객체)
| Class ID | 클래스 이름 | 설명 | 학습 이미지/객체 수 | 비율 |
| :---: | :---: | :--- | :---: | :---: |
| `0` | `AA` | AA 건전지 | 42개 | 11.0% |
| `1` | `ball` | 공 | 36개 | 9.4% |
| `2` | `bita500` | 비타500 | 36개 | 9.4% |
| `3` | `cup` | 컵 | 57개 | 15.0% |
| `4` | `defective` | 불량품 (불량 분류 대상) | 96개 | 25.2% |
| `5` | `eraser` | 지우개 | 54개 | 14.2% |
| `6` | `square` | 사각 물체 | 60개 | 15.7% |
| **합계** | **7종** | **전체 데이터셋** | **381개** | **100%** |

---

## 3. 모델 학습 결과 및 성능 지표 (mAP / Loss / FPS)

- **모델 구조**: `YOLO11n` (학습 시 `181 layers, 2,591,205 parameters, 6.5 GFLOPs` → 추론 Fused 시 `101 layers, 6.4 GFLOPs`)
- **학습 설정**: `epochs=50`, `batch=16`, `imgsz=640`, `optimizer=AdamW (lr=0.000909, momentum=0.9)`, `AMP=True`
- **총 학습 시간**: **`0.114 hours` (약 6분 50초)**

### Epoch별 손실(Loss) 및 정확도(mAP) 수렴 추이
| Epoch | `box_loss` | `cls_loss` | `dfl_loss` | Precision (`P`) | Recall (`R`) | `mAP@50` | `mAP@50-95` | 비고 |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **1 / 50** | 1.419 | 7.167 | 1.410 | 0.751 | 0.264 | 0.386 | 0.272 | 초기 가중치 탐색 |
| **5 / 50** | 1.085 | 1.261 | 1.146 | 0.787 | 0.918 | 0.966 | 0.705 | `mAP@50` 96% 돌파 |
| **10 / 50** | 1.020 | 0.904 | 1.131 | 0.954 | 0.974 | 0.995 | 0.780 | 클래스 분류 안정화 |
| **20 / 50** | 0.877 | 0.637 | 1.075 | 0.991 | 0.998 | 0.995 | 0.838 | 정밀도/재현율 99% 도달 |
| **30 / 50** | 0.741 | 0.541 | 0.985 | 0.998 | 1.000 | 0.995 | 0.847 | Recall 100% 달성 |
| **40 / 50** | 0.651 | 0.428 | 0.978 | 0.998 | 1.000 | 0.995 | 0.905 | Mosaic 증강 종료 시점 |
| **49 / 50** | 0.425 | 0.283 | 0.849 | 0.998 | 1.000 | 0.995 | **0.936** | 최고 `mAP@50-95` 기록 |
| **50 / 50** | **0.408** | **0.277** | **0.848** | **0.998** | **1.000** | **0.995** | 0.932 | 학습 완료 |

### 최종 모델(`best.pt`) 클래스별 검증 성적표
| Class | Images | Instances | Box Precision (`P`) | Box Recall (`R`) | `mAP@50` | `mAP@50-95` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **all (전체 평균)** | **381** | **381** | **0.998 (99.8%)** | **1.000 (100.0%)** | **0.995 (99.5%)** | **0.934 (93.4%)** |
| `AA` (건전지) | 42 | 42 | 0.998 | 1.000 | 0.995 | 0.907 |
| `ball` (공) | 36 | 36 | 0.997 | 1.000 | 0.995 | 0.929 |
| `bita500` (비타500) | 36 | 36 | 0.998 | 1.000 | 0.995 | 0.948 |
| `cup` (컵) | 57 | 57 | 0.998 | 1.000 | 0.995 | 0.939 |
| `defective` (불량품) | 96 | 96 | 1.000 | 1.000 | 0.995 | 0.911 |
| `eraser` (지우개) | 54 | 54 | 0.998 | 1.000 | 0.995 | 0.943 |
| `square` (사각 물체) | 60 | 60 | 0.998 | 1.000 | 0.995 | **0.963** |

### 추론 속도(Latency) 및 FPS 성능 비교
| 측정 환경 | 전처리 (Preprocess) | 모델 추론 (Inference) | 후처리 (Postprocess) | 프레임당 총 시간 | 환산 FPS |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Google Colab (`Tesla T4`, FP16)** | `0.5 ms` | `5.3 ms` | `1.8 ms` | **`7.6 ms`** | **약 `131.6 FPS`** |
| **Jetson Nano (`TensorRT FP16`, 순수 엔진)** | `~3.0 ms` | **`25 ~ 35 ms`** | `~2.0 ms` | **`30 ~ 40 ms`** | **약 `25 ~ 33 FPS`** |
| **Jetson Nano (USB 카메라 + 웹 스트리밍 통합)** | 카메라 캡처 포함 | `25 ~ 35 ms` | JPEG 인코딩 포함 | **`45 ~ 65 ms`** | **약 `15 ~ 22 FPS`** |

---

## 4. 구현 파이프라인 요약 (Step 1 ~ Step 4)

1. **Roboflow 라벨링 및 전처리**:
   - 바닥 그림자를 배제하고 물체 외곽선에 타이트하게 박싱 (SAM 2/3 `Smart Polygon` 120장 + Box 261장 → YOLO 학습 시 381장 모두 Box로 자동 통합)
   - Resize `640×640 Fit (black edges)`, Augmentation `Brightness ±15%`, `Rotation ±10°`
2. **Google Colab 학습 및 ONNX(`opset=12`) 변환**:
   ```bash
   yolo export model=/content/runs/detect/train-3/weights/best.pt format=onnx opset=12
   ```
3. **Jetson Nano TensorRT(`best.engine`) 변환**:
   ```bash
   /usr/src/tensorrt/bin/trtexec --onnx=/home/nano/best.onnx --saveEngine=/home/nano/best.engine --fp16 --workspace=1024
   ```
4. **USB 카메라 실시간 객체 검출 및 웹 스트리밍(`:5000`) 실행**:
   ```bash
   sudo fuser -k /dev/video0
   python3 ~/yolo_cam_web.py --engine ~/best.engine --conf 0.45
   ```

---

## 5. 핵심 트러블슈팅 로그 (4대 이슈 및 해결 과정)

1. **Colab 학습 시 `valid/images` 누락으로 인한 `FileNotFoundError`**:
   - Roboflow 내보내기 시 381장 모두 `train`에만 할당된 문제를 `os.path.exists` 및 `PyYAML` 자동 보정 코드로 해결.
2. **구형 Jetson Nano(Python 3.6)의 `ultralytics` 및 최신 ONNX 미지원**:
   - `opset=12`로 ONNX 하위 호환성을 확보하고, `trtexec` + `PyCUDA` + 순수 `NumPy NMS` 기반의 독립 스크립트(`yolo_cam_web.py`) 자체 구현.
3. **SSH 원격 환경의 GUI 출력 불가 및 웹 스트리밍 끊김(Lag) 현상**:
   - 메인 스레드(카메라 캡처 + TensorRT 추론)와 백그라운드 데몬 스레드(MJPEG 웹 서버)를 분리해 끊김 및 CUDA 스레드 컨텍스트 충돌 해결.
4. **검증 점수(`mAP@50 99.5%`)는 만점인데 다른 장소에서 인식률이 급감하는 현상 (배경 과적합)**:
   - **원인**: `Using 381 train, 381 val images`(검증셋 중복) 및 `381 images, 0 backgrounds`(빈 배경 사진 0장), 그리고 381장 모두 흰 종이 위에서 촬영되어 모델이 *'하얀 배경과 물체 사이의 경계선 대비'* 를 암기한 배경 편향(Background Bias) 및 카메라 자동 노출(AE) 차이 발생.
   - **해결**: 단기적으로 `--conf 0.25`로 임계값을 낮춰 구동하고, 근본적으로 ① 실제 로봇 작업대 등 3~4가지 배경 추가 촬영(Train/Valid 8:2 분리), ② 빈 배경 사진(Null Image) 20~30장 추가, ③ `mosaic=1.0`, `hsv_v=0.4` 증강 적용.

---

## 6. AI 협업 레퍼런스
- [1. 전체 아키텍처(L1~L3) 설계, YOLO11n 선정 근거 및 학습/변환 가이드](https://share.gemini.google/NTZMgBi1zoCr)
- [2. Roboflow 라벨링 단축키, SAM 2/3 활용 및 DOFBOT 파지 중심점 최적화](https://share.gemini.google/b8nddYQmwY3d)
- [3. Colab 학습, Jetson Nano TensorRT 변환, 웹 스트리밍 및 4대 트러블슈팅](https://share.gemini.google/8cgpmAQirWsM)
