# -*- coding: utf-8 -*-
"""
중단된 학습 이어서 하기 (last.pt의 epoch·옵티마이저 상태부터) + 끝나면 test 채점·ONNX 내보내기
사용: python tools/v2_resume.py --name v3 [--data data/v3/data.yaml]
"""
import argparse
import os

from ultralytics import YOLO


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--name", default="v3")
    p.add_argument("--data", default="data/v3/data.yaml")
    p.add_argument("--imgsz", type=int, default=640)
    a = p.parse_args()
    w = os.path.abspath("runs_v2/%s/weights" % a.name)
    YOLO(os.path.join(w, "last.pt")).train(resume=True)
    best = YOLO(os.path.join(w, "best.pt"))
    m = best.val(data=a.data, split="test", imgsz=a.imgsz, batch=1, project=os.path.abspath("runs_v2"),
                 name=a.name + "_test", exist_ok=True, plots=True)
    print("TEST mAP50 %.3f  mAP50-95 %.3f" % (m.box.map50, m.box.map))
    print("TEST 클래스별 AP50", {best.names[c]: round(float(m.box.ap50[k]), 3) for k, c in enumerate(m.box.ap_class_index)})
    print("ONNX:", best.export(format="onnx", opset=12, imgsz=a.imgsz, simplify=True))


if __name__ == "__main__":  # Windows: 데이터 로더 프로세스 때문에 필요
    main()
