# 사진 자동 수집 — Hyeseong 브랜치

실시간 객체 검출 화면에서 원본 사진 수집을 시작하거나 중지합니다.
로봇팔 이동 명령은 포함하지 않습니다.

## 실행
Python 3.6, OpenCV, NumPy, TensorRT, PyCUDA와 호환되는 v3.engine이 필요합니다.
저장소의 `jetson/collection_web.py`와 `jetson/yolo_cam_web.py`는 같은 폴더에 있습니다.

```bash
python3 jetson/yolo_cam_web.py --engine /home/nano/work/vla/v3/v3.engine --port 5000 --save-dir /home/nano/datasets/raw
```

브라우저에서 http://192.168.0.20:5000 을 열고 간격과 최대 장수를 정한 뒤
수집 시작을 누릅니다. 수집 중지를 누르거나 최대 장수에 도달하면 저장을 멈춥니다.
새 수집마다 별도 폴더를 만들며 저장 장수는 현재 세션 기준입니다.
페이지를 닫아도 서버의 수집은 계속됩니다. 종료하려면 수집 중지를 누르세요.
재실행 후에는 수집 중지 상태에서 시작합니다.

- 간격: 0.5~3600초. 처리 속도가 느리면 실제 간격은 더 길어집니다.
- 장수 제한: 1~10000장.
- 저장: 검출 박스와 FPS 글자를 그리기 전 카메라 원본 JPEG.
- 파일명: 날짜_시간_고유값/000001.jpg 형태. 기존 파일을 덮어쓰지 않습니다.
- 사진의 물체 종류와 바운딩 박스는 별도로 라벨링해야 합니다.
- 디스크 여유 공간 200MB 미만 또는 저장 오류 시 자동 중지합니다.
- JPEG 저장은 검출 루프에서 수행하므로 저장 시 FPS가 일시적으로 낮아질 수 있습니다.
- 카메라 프레임이 오지 않으면 새 사진을 저장하지 않습니다.
- 웹은 신뢰할 수 있는 로컬 네트워크에서 사용하세요. 로그인 기능은 없습니다.

## 경로
- GET / : 조작 화면
- GET /video_feed : 검출 영상 스트림
- GET /snap.jpg : 현재 검출 화면 한 장 (박스 포함)
- GET /api/collection : 저장 상태
- POST /api/collection/start : JSON {"interval": 2, "limit": 100}
- POST /api/collection/stop : 수집 중지

## 검증
```bash
python3 -m py_compile jetson/collection_web.py jetson/yolo_cam_web.py
python3 jetson/test_collection_web.py
```

Nano에서 문법 검사와 합성 영상 기반 HTTP/저장 테스트를 통과했습니다.
검증 항목은 입력 검사, 촬영 간격, 장수 제한 자동 중지, 원본 JPEG 저장,
명시적 중지 후 저장 중단, 인코딩 실패 시 중지입니다.
실제 카메라 서버의 모델 로딩과 준비 완료 로그까지 확인했습니다.
실제 카메라 사진 저장과 브라우저 버튼 조작 검증은 아직 완료하지 않았습니다.

## Nano 적용 위치
작업본은 /home/nano/hyeseong_collection/에 배치했습니다.
2026-11-19에는 기존 실행 경로에서도 수집 버튼이 나오도록
/home/nano/yolo_cam_web.py와 /home/nano/collection_web.py에 반영했습니다.
이전 영상 전용 파일은 /home/nano/yolo_cam_web.py.before_collection_20261119_162715에 백업했습니다.
cam_web2.py는 변경하지 않았습니다. 당시 실행 중인 모델 경로는 /home/nano/best.engine이었습니다.
localhost:8765 SSH 연결에서 수집 시작·중지 버튼과 영상 응답, 수집 중지 상태를 확인했습니다.
현재 실행 여부는 접속 후 다시 확인해야 합니다.
