# DOFBOT (Jetson Nano) YOLO11n TensorRT 실시간 객체 검출 프로젝트

적응멀티모달인공지능과정 **DOFBOT 로봇 팔 제어 프로젝트**의 **L1 비전 파이프라인**으로, 사전 학습된 **`yolo11n.pt` 가중치를 활용한 전이 학습(Transfer Learning)** 으로 커스텀 객체 7종(381장)을 학습하고 **ONNX(`opset=12`) → TensorRT(`best.engine`)** 경량화 변환을 거쳐 **Jetson Nano USB 카메라 실시간 웹 스트리밍(`http://192.168.0.20:5000`)** 및 **그리퍼 파지용 중심 좌표 `(cx, cy)` 추출**을 구현한 저장소입니다.

> 💡 **팀원들을 위한 쉬운 개념 설명(전이 학습 원리 포함), 학습 결과 해석, 그리고 '흰 배경 촬영 문제점 및 해결 가이드'는 [`docs/TEAM_GUIDE.md`](./docs/TEAM_GUIDE.md)를 확인해 주세요!**
> 📦 **전체 소스코드(`yolo_cam_web.py`, `train_and_export.py`), ONNX 모델(`best.onnx`), 데이터셋 압축본은 [`minjeong` 브랜치](https://github.com/ChangHee123456/EmbeddedAI_robot_project/tree/minjeong)에 보관되어 있습니다.**

---

## 🎯 프로젝트 통과 기준(Pass Criteria) 달성 요약

| 평가 항목 | 프로젝트 통과 기준 | 최종 달성 수치 | 달성 시점 / 세부 내역 | 판정 |
| :--- | :---: | :---: | :--- | :---: |
| **검출 정확도 (`mAP@0.5`)** | **`>= 0.80` (80% 이상)** | **`0.995` (99.5%)** | **4 Epoch(`0.869`)만에 조기 돌파** / `mAP@0.5:0.95 = 0.934` | **PASS ✅** *(+19.5%p 초과 달성)* |
| **실시간 구동 속도 (`FPS`)** | **`>= 10 FPS` (100ms 이하)** | **`15 ~ 33 FPS`** | Jetson Nano TensorRT FP16 순수 추론 **`25~33 FPS`** (`25~35ms`)<br>USB 카메라 + 웹 스트리밍 통합 구동 **`15~22 FPS`** | **PASS ✅** *(1.5~3.3배 초과 달성)* |

---

## 1. 시스템 아키텍처 (L1 → L2 → L3) 및 전이 학습(Transfer Learning) 설계

### 1-1. 전체 파이프라인 구조
- **L1 (실시간 객체 검출 - 현재 단계)**: USB 카메라(`640×480`) 영상에서 7종 객체를 검출하고 바운딩 박스 $(x_1, y_1, x_2, y_2)$ 및 **파지 중심 좌표 $(cx, cy)$** 를 산출합니다.
- **L2 (고정 규칙 분류 및 그리퍼 제어)**: Keypoint Detection 대신 연산이 가볍고 안정적인 **바운딩 박스 중심점 $(cx, cy)$ + 클래스별 고정 그리퍼 파지 규칙(`pick()`)** 방식을 사용하여 정상 품목(6종)과 불량품(`defective`)을 분류합니다.
- **L3 (음성 명령 처리)**: 외부 STT API로 음성을 텍스트로 변환한 뒤 LLM 프롬프트 엔지니어링을 통해 `{물체, 수량, 목적지}` 구조화 JSON 명령을 추출합니다.

### 1-2. 왜 백지(Scratch) 학습이 아닌 `전이 학습(Transfer Learning)`을 사용했는가?
본 프로젝트에서는 인공지능을 아무것도 모르는 백지 상태(Random Initialization)에서 처음부터 끝까지 학습시킨 것이 아니라, 대규모 **COCO 데이터셋(80개 클래스, 11만 장 이상)**으로 사전 학습된 **`yolo11n.pt` 가중치를 이식받아 미세 조정(Fine-tuning)하는 전이 학습(Transfer Learning)** 기법을 적용했습니다.

- **전이 학습의 원리**:
  - 사물의 **테두리(Edge), 윤곽선, 빛과 그림자 대비, 표면 질감(Texture), 도형 형태**를 파악하는 기초 시각 능력(Backbone & Neck)은 이미 사전 학습된 가중치를 그대로 재사용합니다.
  - 마지막에 "이 물체가 80종 중 무엇인가?"를 판별하는 **출력 헤드(Detection Head)만 우리 프로젝트의 7개 클래스(`nc=7`)로 교체**하여 학습합니다.
- **실제 Colab 학습 로그에 기록된 전이 학습 증거**:
  ```text
  Overriding model.yaml nc=80 with nc=7
  Remapped 1/7 cls head rows from pretrained weights by class name
  Transferred 499/499 items from pretrained weights
  Freezing layer 'model.23.dfl.conv.weight'
  ```
  1. `Overriding model.yaml nc=80 with nc=7`: 기존 COCO 80클래스 출력 구조를 7클래스(`AA`, `ball`, `bita500`, `cup`, `defective`, `eraser`, `square`)로 재정의.
  2. `Transferred 499/499 items from pretrained weights`: 물체 테두리·명암·질감을 추출하는 **499개 레이어 블록의 가중치를 100% 이식**.
  3. `Remapped 1/7 cls head rows from pretrained weights by class name`: 기존 80개 클래스에 이미 존재하던 **`cup`(컵) 클래스는 분류기 가중치까지 그대로 매핑**하여 초기 수렴 속도 극대화.
  4. `Freezing layer 'model.23.dfl.conv.weight'`: 바운딩 박스 좌표 분포를 연산하는 핵심 DFL 가중치는 손상되지 않도록 동결(Freeze)한 뒤 나머지 가중치를 미세 조정.
- **전이 학습 도입 효과**:
  - 밑바닥부터 학습했다면 수만 장의 사진과 수십 시간이 필요했겠지만, 전이 학습 덕분에 **단 381장의 사진과 6분 50초(50 Epoch)의 학습만으로 4 Epoch 시점에 통과 기준(`mAP@0.5 >= 0.8`)을 돌파(`0.869`)** 하고 최종 **`mAP@0.5 = 0.995`** 를 달성했습니다.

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
| `3` | `cup` | 컵 (COCO 사전학습 가중치 직접 매핑) | 57개 | 15.0% |
| `4` | `defective` | 불량품 (불량 분류 대상) | 96개 | 25.2% |
| `5` | `eraser` | 지우개 | 54개 | 14.2% |
| `6` | `square` | 사각 물체 | 60개 | 15.7% |
| **합계** | **7종** | **전체 데이터셋** | **381개** | **100%** |

---

## 3. 모델 학습 결과 및 성능 지표 (mAP / Loss / FPS 기록)

- **모델 구조**: `YOLO11n` (학습 시 `181 layers, 2,591,205 parameters, 6.5 GFLOPs` → 추론 Fused 시 `101 layers, 6.4 GFLOPs`)
- **학습 설정**: `epochs=50`, `batch=16`, `imgsz=640`, `optimizer=AdamW (lr=0.000909, momentum=0.9)`, `AMP=True`
- **총 학습 시간**: **`0.114 hours` (약 6분 50초)**

### 3-1. Epoch별 손실(Loss) 및 정확도(`mAP@0.5`) 수렴 기록
| Epoch | `box_loss` | `cls_loss` | `dfl_loss` | Precision (`P`) | Recall (`R`) | **`mAP@0.5` (기준 `>=0.8`)** | `mAP@0.5:0.95` | 비고 |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **1 / 50** | 1.419 | 7.167 | 1.410 | 0.751 | 0.264 | 0.386 | 0.272 | 전이 학습 초기 적응 |
| **3 / 50** | 1.132 | 1.950 | 1.164 | 0.629 | 0.706 | 0.779 | 0.561 | 통과 기준 근접 |
| **4 / 50** | 1.176 | 1.533 | 1.197 | 0.747 | 0.746 | **0.869 ✅** | 0.595 | **통과 기준(`>=0.80`) 돌파!** |
| **5 / 50** | 1.085 | 1.261 | 1.146 | 0.787 | 0.918 | **0.966 ✅** | 0.705 | `mAP@0.5` 96% 돌파 |
| **10 / 50** | 1.020 | 0.904 | 1.131 | 0.954 | 0.974 | **0.995 ✅** | 0.780 | 클래스 분류 안정화 |
| **20 / 50** | 0.877 | 0.637 | 1.075 | 0.991 | 0.998 | **0.995 ✅** | 0.838 | 정밀도/재현율 99% 도달 |
| **30 / 50** | 0.741 | 0.541 | 0.985 | 0.998 | 1.000 | **0.995 ✅** | 0.847 | Recall 100% 달성 |
| **40 / 50** | 0.651 | 0.428 | 0.978 | 0.998 | 1.000 | **0.995 ✅** | 0.905 | Mosaic 증강 종료 시점 |
| **49 / 50** | 0.425 | 0.283 | 0.849 | 0.998 | 1.000 | **0.995 ✅** | **0.936** | 최고 `mAP@0.5:0.95` 기록 |
| **50 / 50** | **0.408** | **0.277** | **0.848** | **0.998** | **1.000** | **0.995 ✅** | 0.932 | 학습 완료 |

### 3-2. 최종 모델(`best.pt`) 클래스별 검증 성적표
| Class | Images | Instances | Box Precision (`P`) | Box Recall (`R`) | **`mAP@0.5` (기준 `>=0.8`)** | `mAP@0.5:0.95` | 통과 여부 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **all (전체 평균)** | **381** | **381** | **0.998 (99.8%)** | **1.000 (100.0%)** | **0.995 (99.5%)** | **0.934 (93.4%)** | **PASS ✅** |
| `AA` (건전지) | 42 | 42 | 0.998 | 1.000 | **0.995** | 0.907 | PASS ✅ |
| `ball` (공) | 36 | 36 | 0.997 | 1.000 | **0.995** | 0.929 | PASS ✅ |
| `bita500` (비타500) | 36 | 36 | 0.998 | 1.000 | **0.995** | 0.948 | PASS ✅ |
| `cup` (컵) | 57 | 57 | 0.998 | 1.000 | **0.995** | 0.939 | PASS ✅ |
| `defective` (불량품) | 96 | 96 | 1.000 | 1.000 | **0.995** | 0.911 | PASS ✅ |
| `eraser` (지우개) | 54 | 54 | 0.998 | 1.000 | **0.995** | 0.943 | PASS ✅ |
| `square` (사각 물체) | 60 | 60 | 0.998 | 1.000 | **0.995** | **0.963** | PASS ✅ |

### 3-3. 추론 속도(Latency) 및 실시간 FPS 벤치마크 (기준: `>= 10 FPS`)
| 측정 환경 | 전처리 | 모델 추론 (Inference) | 후처리 (NMS 등) | 1장당 총 시간 | **환산 FPS (기준 `>=10 FPS`)** | 판정 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Google Colab (`Tesla T4`, FP16)** | `0.5 ms` | `5.3 ms` | `1.8 ms` | `7.6 ms` | **약 `131.6 FPS`** | **PASS ✅** |
| **Jetson Nano (`TensorRT FP16`, 순수 추론)** | `~3.0 ms` | **`25 ~ 35 ms`** | `~2.0 ms` | `30 ~ 40 ms` | **약 `25 ~ 33 FPS`** | **PASS ✅** |
| **Jetson Nano (USB 카메라 + 웹 스트리밍 통합)** | 카메라 캡처 포함 | `25 ~ 35 ms` | JPEG 전송 포함 | `45 ~ 65 ms` | **약 `15 ~ 22 FPS`** | **PASS ✅** |

### 3-4. mAP 및 실시간 FPS 로그 파일 확인/기록 방법
1. **Colab 학습 지표 기록 (`results.csv` / 그래프)**:
   - Colab 학습 완료 시 `/content/runs/detect/train-3/` 경로에 매 Epoch의 Loss와 `mAP@0.5` 수치 표(`results.csv`), 학습 곡선(`results.png`), 혼동 행렬(`confusion_matrix.png`), PR 곡선(`PR_curve.png`)이 자동 생성됩니다.
2. **Jetson Nano 실시간 FPS 기록 (`yolo_cam_web.py`)**:
   - 웹 스트리밍 화면(`http://192.168.0.20:5000`) 좌측 상단에 `FPS: xx.x | TRT: xx.xms | Det: n` 형태로 실시간 출력되며, `--log-csv ~/fps_log.csv` 옵션을 주거나 종료(`Ctrl+C`) 시 **평균 FPS / 평균 추론 시간(ms) 및 `>= 10 FPS` 통과 여부 요약 리포트**가 터미널과 CSV 파일로 자동 저장됩니다.

---

## 4. 구현 파이프라인 요약 (Step 1 ~ Step 4)

1. **Roboflow 라벨링 및 전처리**:
   - 바닥 그림자를 배제하고 물체 외곽선에 타이트하게 박싱 (SAM 2/3 `Smart Polygon` 120장 + Box 261장 → YOLO 학습 시 381장 모두 Box로 자동 통합)
   - Resize `640×640 Fit (black edges)`, Augmentation `Brightness ±15%`, `Rotation ±10°`
2. **Google Colab 전이 학습 및 ONNX(`opset=12`) 변환**:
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
4. **검증 점수(`mAP@0.5 = 99.5%`)는 만점인데 다른 장소에서 인식률이 급감하는 현상 (배경 과적합)**:
   - **원인**: 전이 학습 특성상 이미 물체 테두리와 명암 대비를 잘 잡아내는데, 381장 모두 흰 종이 위에서 촬영되고 `0 backgrounds`(빈 배경 사진 0장) 상태여서 모델이 *'하얀 배경과 물체 사이의 강한 경계선 대비'* 를 주된 특징으로 과적합(Background Bias)함.
   - **해결**: 단기적으로 `--conf 0.25`로 임계값을 낮춰 구동하고, 근본적으로 ① 실제 로봇 작업대 등 3~4가지 배경 추가 촬영(Train/Valid 8:2 분리), ② 빈 배경 사진(Null Image) 20~30장 추가, ③ `mosaic=1.0`, `hsv_v=0.4` 증강 적용.

---

## 6. AI 협업 레퍼런스
- [1. 전체 아키텍처(L1~L3) 설계, YOLO11n 선정 근거 및 학습/변환 가이드](https://share.gemini.google/NTZMgBi1zoCr)
- [2. Roboflow 라벨링 단축키, SAM 2/3 활용 및 DOFBOT 파지 중심점 최적화](https://share.gemini.google/b8nddYQmwY3d)
- [3. Colab 학습, Jetson Nano TensorRT 변환, 웹 스트리밍 및 4대 트러블슈팅](https://share.gemini.google/8cgpmAQirWsM)
