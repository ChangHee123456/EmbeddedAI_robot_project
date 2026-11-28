"""두 마커 보정 기록의 H 계산을 재현하는 발표·설명용 코드.

당시 실행한 PC 코드 원본이 아니다. 기존 기록에 저장된 ID1·ID2의
모서리 8쌍을 입력으로 사용한다. 카메라에서 모서리를 새로 검출하는
단계는 포함하지 않으며, 현재 로봇의 보정 파일을 변경하지 않는다.

필요 패키지: numpy, opencv-python 또는 opencv-python-headless
실행: python presentations/dofbot_vision_sorting/examples/two_marker_h_replay.py
"""

import json
from pathlib import Path

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parents[3]
RECORD = ROOT / "docs/deployments/calibration-history-verified-20261122.json"


def calculate_h(pixel_points, world_points):
    # 같은 순번의 요소는 사진과 실물의 "같은 모서리"를 나타내야 한다.
    px = np.asarray(pixel_points, dtype=np.float32)
    wd = np.asarray(world_points, dtype=np.float32)
    if px.shape != (8, 2) or wd.shape != (8, 2):
        raise ValueError("ID1·ID2의 모서리 8개에 대응하는 좌표 8쌍이 필요합니다.")
    if not np.isfinite(px).all() or not np.isfinite(wd).all():
        raise ValueError("좌표에 NaN 또는 무한대가 있습니다.")

    # 사진 좌표 8개와 실제 mm 좌표 8개를 동시에 맞추는 평면 변환.
    H, _ = cv2.findHomography(px, wd, method=0)
    if H is None:
        raise ValueError("입력 좌표로 H를 계산할 수 없습니다.")

    # 입력점에 다시 적용해 맞춤 오차를 확인한다.
    fitted = cv2.perspectiveTransform(px[None, :, :], H)[0]
    residual_mm = np.linalg.norm(fitted - wd, axis=1)
    return H, fitted, residual_mm


def pixel_to_table(H, u, v):
    """보정 당시 카메라 자세에서 작업대 평면의 픽셀을 mm로 변환한다."""
    p = H @ np.array([u, v, 1.0])
    if abs(p[2]) < 1e-12:
        raise ValueError("이 픽셀은 유한한 작업대 좌표로 변환할 수 없습니다.")
    return p[0] / p[2], p[1] / p[2]


def main():
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    calibration = record["previous_applied_calibration"]
    if calibration["marker_ids"] != [1, 2]:
        raise ValueError("이 예제는 ID1·ID2 기록을 사용합니다.")

    H, fitted, residual_mm = calculate_h(
        calibration["pixel"], calibration["world_mm"]
    )
    print("Historical two-marker replay; not the original PC script.")
    print("Source:", calibration["read_from"])
    print("Calibration time:", calibration["time"])
    print("H (pixel -> table mm):\n", H)
    print("Mean fitting residual: %.2f mm" % residual_mm.mean())
    for index, (pixel, world, output) in enumerate(
        zip(calibration["pixel"], calibration["world_mm"], fitted), start=1
    ):
        print("Point %d: pixel=%s, reference_mm=%s, fitted_mm=%s"
              % (index, pixel, world, np.round(output.astype(float), 2).tolist()))
    print("Fitting residual is not independent physical robot accuracy.")


if __name__ == "__main__":
    main()
