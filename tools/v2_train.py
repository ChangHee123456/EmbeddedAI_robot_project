# -*- coding: utf-8 -*-
"""
2차 학습 + ONNX 내보내기 (노트북 GPU)
- 출발점: COCO 사전학습 yolo11n.pt (1차와 동일), 데이터만 바꿈
- 증강: ultralytics 기본(mosaic, HSV 밝기/색, 좌우 반전) + 회전 10도
- 끝나면 best.pt -> best.onnx (opset 12, imgsz 640: Jetson TensorRT 8.2용)
사용: python tools/v2_train.py --name v2 [--epochs 100] [--model yolo11n.pt] [--data data/v2/data.yaml]
결과: runs_v2/<name>/weights/best.pt, best.onnx, results.csv / 시험(test) 채점: runs_v2/<name>_test/
"""
import argparse
import os

from ultralytics import YOLO


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--name", default="v2")
    p.add_argument("--model", default="yolo11n.pt")
    p.add_argument("--data", default="data/v2/data.yaml")
    p.add_argument("--epochs", type=int, default=100)
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--batch", type=int, default=16)
    a = p.parse_args()

    model = YOLO(a.model)
    model.train(data=a.data, epochs=a.epochs, imgsz=a.imgsz, batch=a.batch, workers=2, patience=30,
                degrees=10, project=os.path.abspath("runs_v2"), name=a.name, exist_ok=True, seed=0, plots=True)
    best = YOLO(os.path.abspath("runs_v2/%s/weights/best.pt" % a.name))
    m = best.val(data=a.data, split="test", imgsz=a.imgsz, batch=1, project=os.path.abspath("runs_v2"),
                 name=a.name + "_test", exist_ok=True, plots=True)
    print("TEST mAP50 %.3f  mAP50-95 %.3f" % (m.box.map50, m.box.map))
    print("TEST 클래스별 AP50", {best.names[c]: round(float(m.box.ap50[k]), 3) for k, c in enumerate(m.box.ap_class_index)})
    print("ONNX:", best.export(format="onnx", opset=12, imgsz=a.imgsz, simplify=True))


if __name__ == "__main__":  # Windows: 데이터 로더 프로세스 때문에 필요
    main()
