# 비전 3차 모델 (v3) — 학습 결과와 Jetson 적용 방법

> 작성: 2026-11-21 · 모델: `models/vision_v3.onnx` (YOLO11n, imgsz 640, opset 12, 7클래스)
> 2차 모델(v2c) 보고서: [vision_2nd_model_validation.md](vision_2nd_model_validation.md)

## 1. 요약

| | v2c (2차) | **v3 (3차)** |
|---|---|---|
| Test mAP50 (같은 Test 54장) | 0.936 | **0.964** |
| Test mAP50-95 | 0.872 | **0.896** |
| bita500 AP50 | 0.626 | **0.858** |
| cup AP50 | 0.995 | 0.955 |
| AA / ball / defective / eraser / square | 0.992 / 0.995 / 0.956 / 0.995 / 0.995 | 0.992 / 0.995 / 0.957 / 0.995 / 0.995 |

- 클래스 순서는 1·2차와 같습니다: `AA, ball, bita500, cup, defective, eraser, square` (0~6).
  → `jetson/yolo_cam_web.py`, `vlm_control_v3/*` 코드는 그대로 쓰면 됩니다.
- 2차의 약점이던 **bita500(세운 병)이 크게 좋아졌습니다**. cup은 조금 내려갔습니다.
- 주의: Test의 bita500은 5개뿐이라 이 클래스 값은 크게 흔들릴 수 있습니다.
- 모델 구조가 v2c와 같으므로 Jetson FPS도 비슷할 것으로 예상합니다(v2c 실측 12.9 FPS). **v3 FPS는 아직 측정 전입니다.**

## 2. 데이터 (`data/v3`, 장수 근거 `data/v3/counts.json`)

- **v2 데이터 전체 + 팀 Roboflow v2 내보내기(11/21)의 새 사진 76장**을 합쳤습니다.
  - 11/21 탁구공·찌그러진 탁구공 사진과 책상 위 비타500 병·건전지 사진입니다.
  - Roboflow의 11/11 흰 A4 사진 109장은 1차 데이터와 같은 사진입니다. v2에 이미 2차 규칙(캡슐 제외, 빨강 큐브 = defective)으로 들어 있어 넣지 않았습니다.
  - Roboflow는 6클래스(eraser 없음)라서 번호를 7클래스 순서로 바꿨습니다(square 5 → 6).
  - Roboflow 증강본(3배)은 빼고 원본만 썼습니다. 증강은 학습할 때 ultralytics가 합니다.
  - 뚜껑이 잘려 사진만으로 정상인지 판단할 수 없는 bita500 사진 7장은 제외했습니다.
- 분할: train 566 / val 71 / test 54장, 비율 82 : 10 : 8
  - **Test는 v2와 같은 54장(매트 시험지, 사람이 정답 확인)입니다.** 그래서 v2c와 바로 비교할 수 있습니다.
  - Roboflow 원래 분할에는 같은 사진 21장이 train과 valid/test에 겹쳐 있었습니다. 그래서 새 사진은 train과 val에만 넣었습니다.

## 3. 학습

- **v2c `best.pt`에서 이어서 50 epoch** 학습했습니다(batch 8, imgsz 640, 회전 10°, 노트북 GTX 1650 Ti).
- 기록: `runs_v2/v3/args.yaml`, `runs_v2/v3/results.csv`
- 재현 방법(노트북, `.venv/Scripts/python`):
  ```bash
  python tools/v3_build.py      # data/roboflow_v2i (Roboflow 내보내기 압축 해제본) + data/v2 -> data/v3
  python tools/v2_train.py --name v3 --model runs_v2/v2c/weights/best.pt --data data/v3/data.yaml --epochs 50 --batch 8
  python tools/v2_resume.py --name v3   # 중간에 멈췄을 때 이어서 (끝나면 Test 채점 + ONNX)
  ```
- 노트북은 **충전기를 연결하고 절전을 끈 상태**에서 학습하세요. 배터리로 돌리면 GPU 클럭이 약 30%로 제한되고, 절전 모드에 들어가면 학습이 멈춥니다.

## 4. Jetson에 적용하기

```bash
# 1) 노트북 -> Jetson 복사 (저장소 루트에서)
scp models/vision_v3.onnx nano:~/work/vla/v3/vision_v3.onnx

# 2) Jetson: FP16 엔진 변환 (약 4분)
mkdir -p ~/work/vla/v3 && cd ~/work/vla/v3
/usr/src/tensorrt/bin/trtexec --onnx=vision_v3.onnx --saveEngine=v3.engine --fp16

# 3) 스트리밍 서버 (엔진 경로 직접 지정)
python3 ~/yolo_cam_web.py --engine ~/work/vla/v3/v3.engine --port 5000   # 브라우저 http://<젯슨IP>:5000

# 4) FPS 측정 (v2c와 같은 조건: MAXN, 스트리밍 켬, 60초)
python3 ~/work/vla/fps/fps_bench.py --seconds 60 --stream --port 5001
```
- **Jetson의 `~/yolo_cam_web.py`를 저장소 버전으로 덮어쓰지 마세요.** Jetson 파일에만 제어용 검출 결과 내보내기(`/dev/shm/yolo_dets.json`)가 들어 있습니다. 전체 반영 절차는 [APPLY_LATEST.md](APPLY_LATEST.md)를 보세요.
- 저장소의 `jetson/yolo_cam_web.py`와 `jetson/fps_bench.py`는 `--engine` 기본값이 `~/work/vla/v3/v3.engine`으로 바뀌었습니다.
  - 예전 모델을 쓰려면 경로를 직접 지정하세요. 예: `--engine ~/work/vla/v2/v2c.engine`
- 제어 코드(`vlm_control_v3/detect_bridge.py`, `sort_l2.py`)는 스트리밍 서버가 쓰는 검출 결과를 읽습니다.
  - 그래서 서버만 v3 엔진으로 켜면 제어 코드에도 v3가 적용됩니다.
