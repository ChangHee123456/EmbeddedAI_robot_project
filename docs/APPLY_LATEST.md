# 최신 비전·제어를 Jetson에 반영하는 방법 (AI·사람 공용)

> 이 문서는 "main 브랜치의 최신 비전과 제어를 반영해줘"라는 요청을 받은 **AI 또는 팀원이 따라 할 절차**입니다.
> 마지막 갱신: 2026-11-21 (비전 3차 모델 v3)

## 0. 지켜야 할 것 (AI는 반드시 읽을 것)

1. **로봇 팔(서보)을 움직이는 명령은 실행 전에 사용자에게 확인받는다.**
   - 예: `sort_l2.py --execute`, `touch_test.py --execute`, `calib_by_cube.py --execute`
   - `--execute`가 없는 실행은 화면에 출력만 하고 팔을 움직이지 않는다.
2. **Jetson의 `~/yolo_cam_web.py`를 저장소의 `jetson/yolo_cam_web.py`로 덮어쓰지 않는다.**
   - Jetson의 파일에는 제어 코드가 읽는 검출 결과 내보내기(`/dev/shm/yolo_dets.json`)가 추가되어 있다.
   - 저장소 버전에는 이 기능이 아직 없어서, 덮어쓰면 제어(`detect_bridge.py`, `sort_l2.py`)가 동작하지 않는다.
3. **Jetson의 `~/work/vla/ctrl/calib/`(H.npy, calib.json)를 덮어쓰지 않는다.**
   - 이 폴더는 그 자리에서 잰 보정값이다.
   - 저장소의 값이 더 최신인지 사용자에게 확인받은 경우에만 덮어쓴다.
4. 이미 켜져 있는 스트리밍 서버를 끌 때는 사용자에게 먼저 묻는다(데모 중일 수 있음).
5. 오류가 나면 임의로 코드를 고치지 말고, 오류 내용과 원인을 먼저 보고한다.

## 1. 환경

| 항목 | 값 |
|---|---|
| Jetson | JetPack 4.6.1, Python 3.6, TensorRT 8.2, 접속 `ssh nano` (IP는 장소마다 다름) |
| 스트리밍 서버 | Jetson `~/yolo_cam_web.py`, 포트 5000, 브라우저 `http://<젯슨IP>:5000` |
| 비전 모델 (최신) | 저장소 `models/vision_v3.onnx` → Jetson `~/work/vla/v3/v3.engine` |
| 제어 코드 | 저장소 `vlm_control_v3/` → Jetson `~/work/vla/ctrl/` |
| 클래스 (0~6) | `AA, ball, bita500, cup, defective, eraser, square` (모든 모델이 같은 순서) |

## 2. 절차

PC(저장소)에서:
```bash
git checkout main && git pull origin main
```

### 2-1. 비전 모델 (v3)
```bash
# PC -> Jetson
ssh nano "mkdir -p ~/work/vla/v3"
scp models/vision_v3.onnx nano:~/work/vla/v3/

# Jetson: FP16 엔진 변환 (약 4분, 이미 v3.engine이 있으면 건너뜀)
cd ~/work/vla/v3
/usr/src/tensorrt/bin/trtexec --onnx=vision_v3.onnx --saveEngine=v3.engine --fp16
```

### 2-2. 제어 코드
```bash
# Jetson: 기존 제어 코드 백업
cp -r ~/work/vla/ctrl ~/work/vla/ctrl.bak_$(date +%Y%m%d)

# PC -> Jetson: calib/ 폴더는 빼고 .py만 복사
scp vlm_control_v3/*.py nano:~/work/vla/ctrl/
```

### 2-3. 스트리밍 서버를 v3로 실행
```bash
# Jetson (기존 서버가 켜져 있으면 사용자 확인 후 종료)
python3 ~/yolo_cam_web.py --engine ~/work/vla/v3/v3.engine --port 5000
```
- `--engine`은 반드시 직접 지정한다. Jetson의 `~/yolo_cam_web.py`는 예전 기본값(`~/best.engine`)을 쓸 수 있다.

### 2-4. 확인 (팔을 움직이지 않음)
```bash
cd ~/work/vla/ctrl
python3 detect_bridge.py    # 검출 결과와 로봇 기준 mm 좌표가 출력되면 정상
python3 sort_l2.py          # 보이는 물체와 분류 계획만 출력
```
- 브라우저 `http://<젯슨IP>:5000`에서 박스와 클래스 이름이 보이는지 확인한다.

## 3. 끝나면 보고할 것
- 바뀐 파일(Jetson 경로)과 백업 위치
- 서버 실행 여부와 사용 중인 엔진 경로
- `detect_bridge.py` 출력 요약
- 문제가 있었다면 그 내용

## 참고
- 비전 v3 결과와 학습 방법: [vision_3rd_model.md](vision_3rd_model.md)
- 제어 구조: [control_guide.md](control_guide.md)
