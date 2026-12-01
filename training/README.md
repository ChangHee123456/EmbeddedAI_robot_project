# 비타500 추가 사진 반영

현재 **학습 데이터 반영 완료 / 재학습 및 나노 배포 미완료** 상태입니다.

- 기존 데이터 615장의 사진·라벨은 그대로 복사했습니다.
- 새 촬영분 40장 중 중복, 흔들림, 손 가림을 검토한 6장을 정상 비타500(클래스 2)으로 추가했습니다. 나머지 34장과 원본은 보관했습니다.
- 사용자가 라벨이 온전하고 뚜껑이 닫힌 병임을 확인했습니다. 일부 병은 사진 경계에서 잘려 있으며 보이는 범위를 라벨링했습니다.
- 학습 512장, 검증 55장, 테스트 54장입니다. 새 촬영분은 학습에만 넣었습니다.
- 클래스 순서는 AA, ball, bita500, cup, defective, eraser, square로 유지했습니다.

## Colab에서 실행

1. <https://colab.research.google.com/>에서 **파일 → 노트북 업로드**로 `bita500_retrain.ipynb`를 엽니다.
2. **런타임 → 런타임 유형 변경 → GPU**를 선택하고 **모두 실행**을 누릅니다.
3. 파일 선택창에 `../artifacts/bita500_retrain_input.zip`을 선택합니다. 학습 완료 후 받은 `bita500_training_result.zip`을 Codex에 전달합니다.

학습 설정은 팀 코드와 같은 COCO 사전학습 YOLO11n, 640 입력, 최대 100 epoch, patience 30, 회전 10도, seed 0입니다. 검증 성능으로 best.pt를 선택하고 테스트로 AP50 및 mAP50-95를 평가합니다. ONNX는 나노 TensorRT용 opset 12, 고정 입력 [1,3,640,640], 출력 [1,11,8400]을 검사합니다.

현재 나노 SSH가 끊겨 기존 v2c ONNX를 가져오지 못했습니다. 입력 묶음에 기존 모델이 없으면 새 모델의 성능만 측정하고, 성능 향상 및 배포 판단은 보류합니다. 기존 모델을 나중에 확보하면 같은 테스트와 설정으로 비교해야 합니다. 기존 테스트 자료가 개선 계획에 사용됐으므로 최종 평가는 별도 촬영분도 필요합니다.

성능 확인 후 나노에서 새 TensorRT 엔진을 만들고 실제 영상의 검출과 FPS를 확인해야 합니다. Colab GPU에서 측정한 속도를 나노 FPS로 보고하면 안 됩니다. 이 학습 코드는 카메라나 모터를 조작하지 않으며 자동 배포하지 않습니다.

## 생성 파일

- `../data/v2d_bita_upright/`: 합친 데이터, 분할 목록과 SHA256 manifest
- `input_validation.json`: 독립적인 원본·복사본 해시, 라벨, 중복, ZIP 무결성 검사 결과
- `bita500_retrain.ipynb`: 실행 노트북
- `../artifacts/bita500_retrain_input.zip`: 학습 입력 묶음
- `train_bita_update.py`: 학습·평가·ONNX 변환 및 결과 ZIP 생성

API 참고: [Ultralytics 학습](https://docs.ultralytics.com/modes/train/), [내보내기](https://docs.ultralytics.com/modes/export/).
