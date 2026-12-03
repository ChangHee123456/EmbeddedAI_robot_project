"""4.3차 학습 (12/3): v4.2 best.pt 에서 이어서, data/v4_3, 설정은 v4.2와 같게.
사용: .venv/Scripts/python.exe tools/v4_3_train.py   (GTX 1650 Ti, 약 35~40분) -> runs_v2/v4_3/
"""
from pathlib import Path

from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":  # Windows 에서 dataloader 워커가 다시 실행하지 않도록
    YOLO(str(ROOT / "runs_v2/v4_2/weights/best.pt")).train(
        data=str(ROOT / "data/v4_3/data.yaml"), epochs=50, patience=30, batch=8, imgsz=640,
        degrees=10, workers=2, seed=0, project=str(ROOT / "runs_v2"), name="v4_3", exist_ok=False)
