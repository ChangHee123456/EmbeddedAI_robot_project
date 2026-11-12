#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
[Colab 학습 및 ONNX 변환 스크립트]
1. Roboflow에서 라벨링한 YOLOv11 포맷 데이터셋 다운로드
2. data.yaml 경로 자동 보정 후 YOLO11n 모델 학습 (50 epochs, imgsz=640)
3. Jetson Nano TensorRT 호환을 위해 ONNX (opset=12) 포맷으로 변환

사전 설치:
  pip install roboflow ultralytics
"""
import os
import yaml
import torch
from roboflow import Roboflow
from ultralytics import YOLO

# 1. Roboflow 데이터셋 다운로드 (환경변수 ROBOFLOW_API_KEY 또는 직접 입력)
api_key = os.environ.get("ROBOFLOW_API_KEY", "YOUR_ROBOFLOW_API_KEY")
rf = Roboflow(api_key=api_key)
project = rf.workspace("embeddedgroup2s-workspace").project("object-detected")
version = project.version(1)
dataset = version.download("yolov11")

# 2. data.yaml 설정 보정
device = 0 if torch.cuda.is_available() else "cpu"
yaml_path = f"{dataset.location}/data.yaml"

print("폴더 목록:", os.listdir(dataset.location))

with open(yaml_path, "r") as f:
    data_config = yaml.safe_load(f)

data_config["path"] = dataset.location
data_config["train"] = "train/images"

# valid/images 폴더가 실제로 있으면 사용하고, 없으면 train/images로 대체
valid_dir = os.path.join(dataset.location, "valid", "images")
if os.path.exists(valid_dir):
    data_config["val"] = "valid/images"
else:
    print("⚠️ valid 폴더가 없어 train 데이터를 검증용(val)으로 함께 지정합니다.")
    data_config["val"] = "train/images"

# test/images 폴더도 실제로 있을 때만 유지, 없으면 키 삭제
test_dir = os.path.join(dataset.location, "test", "images")
if os.path.exists(test_dir):
    data_config["test"] = "test/images"
elif "test" in data_config:
    del data_config["test"]

with open(yaml_path, "w") as f:
    yaml.safe_dump(data_config, f)

# 3. YOLO11n 모델 불러오기 및 학습 실행
model = YOLO("yolo11n.pt")
results = model.train(
    data=yaml_path,
    epochs=50,
    imgsz=640,
    batch=16,
    device=device,
)

# 4. 학습된 최고 성능 가중치(best.pt)를 ONNX(opset=12)로 변환
# CLI 동일 명령어: !yolo export model=/content/runs/detect/train-3/weights/best.pt format=onnx opset=12
best_model = YOLO(f"{results.save_dir}/weights/best.pt")
best_model.export(format="onnx", opset=12)
