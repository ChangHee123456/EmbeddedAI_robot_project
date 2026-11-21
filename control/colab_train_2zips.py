# -*- coding: utf-8 -*-
"""
Colab에서 YOLOv11 포맷 ZIP 파일 2개를 업로드해 자동 병합 후
YOLO11n 학습 + Jetson Nano TensorRT 8.2 호환 ONNX(opset=12, simplify=True) 변환 스크립트.
"""
import os
import glob
import shutil
import random
import zipfile
import yaml
from google.colab import files
from ultralytics import YOLO

print("▶ 학습할 YOLOv11 ZIP 파일 2개를 선택해 주세요.")
uploaded = files.upload()
zip_files = [f for f in uploaded.keys() if f.lower().endswith(".zip")]
assert len(zip_files) == 2, f"ZIP 파일 2개가 필요합니다. 현재 업로드됨: {zip_files}"
print("업로드된 ZIP:", zip_files)

TARGET_CLASSES = ["AA", "ball", "bita500", "cup", "defective", "eraser", "square"]
NAME_TO_ID = {name: i for i, name in enumerate(TARGET_CLASSES)}

MERGED = "/content/merged_dataset"
if os.path.exists(MERGED):
    shutil.rmtree(MERGED)
for sp in ("train", "valid", "test"):
    os.makedirs(f"{MERGED}/{sp}/images", exist_ok=True)
    os.makedirs(f"{MERGED}/{sp}/labels", exist_ok=True)


def load_names(yaml_path):
    with open(yaml_path, "r") as f:
        cfg = yaml.safe_load(f)
    names = cfg.get("names", TARGET_CLASSES)
    if isinstance(names, dict):
        return {int(k): str(v) for k, v in names.items()}
    return {i: str(v) for i, v in enumerate(names)}


def merge_zip(zip_path, prefix):
    extract_dir = f"/content/extract_{prefix}"
    if os.path.exists(extract_dir):
        shutil.rmtree(extract_dir)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(extract_dir)

    yamls = glob.glob(f"{extract_dir}/**/data.yaml", recursive=True)
    assert yamls, f"{zip_path} 안에 data.yaml이 없습니다."
    root = os.path.dirname(yamls[0])
    src_names = load_names(yamls[0])
    print(f"[{prefix}] root={root}, classes={src_names}")

    id_map = {}
    for sid, sname in src_names.items():
        assert sname in NAME_TO_ID, f"알 수 없는 클래스 '{sname}' (허용: {TARGET_CLASSES})"
        id_map[sid] = NAME_TO_ID[sname]

    count = 0
    for sp in ("train", "valid", "val", "test"):
        img_dir = os.path.join(root, sp, "images")
        lbl_dir = os.path.join(root, sp, "labels")
        if not os.path.isdir(img_dir):
            continue
        dst_sp = "valid" if sp in ("valid", "val") else sp
        for img_path in glob.glob(os.path.join(img_dir, "*.*")):
            fname = os.path.basename(img_path)
            stem, ext = os.path.splitext(fname)
            if ext.lower() not in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
                continue
            new_stem = f"{prefix}_{stem}"
            shutil.copy2(img_path, f"{MERGED}/{dst_sp}/images/{new_stem}{ext}")

            src_lbl = os.path.join(lbl_dir, stem + ".txt")
            dst_lbl = f"{MERGED}/{dst_sp}/labels/{new_stem}.txt"
            if os.path.isfile(src_lbl):
                out_lines = []
                with open(src_lbl, "r") as lf:
                    for line in lf:
                        parts = line.strip().split()
                        if len(parts) >= 5:
                            parts[0] = str(id_map[int(parts[0])])
                            out_lines.append(" ".join(parts))
                with open(dst_lbl, "w") as lf:
                    lf.write("\n".join(out_lines) + ("\n" if out_lines else ""))
            else:
                open(dst_lbl, "w").close()
            count += 1
    print(f"[{prefix}] 병합 완료: {count}장")


merge_zip(zip_files[0], "ds1")
merge_zip(zip_files[1], "ds2")

if len(os.listdir(f"{MERGED}/valid/images")) == 0:
    imgs = sorted(os.listdir(f"{MERGED}/train/images"))
    random.seed(0)
    random.shuffle(imgs)
    n_val = max(1, int(len(imgs) * 0.15))
    for fn in imgs[:n_val]:
        stem = os.path.splitext(fn)[0]
        shutil.move(f"{MERGED}/train/images/{fn}", f"{MERGED}/valid/images/{fn}")
        if os.path.exists(f"{MERGED}/train/labels/{stem}.txt"):
            shutil.move(f"{MERGED}/train/labels/{stem}.txt", f"{MERGED}/valid/labels/{stem}.txt")
    print(f"valid 자동 분할: {n_val}장")

merged_yaml = f"{MERGED}/data.yaml"
cfg = {
    "path": MERGED,
    "train": "train/images",
    "val": "valid/images",
    "nc": len(TARGET_CLASSES),
    "names": TARGET_CLASSES,
}
if len(os.listdir(f"{MERGED}/test/images")) > 0:
    cfg["test"] = "test/images"
with open(merged_yaml, "w") as f:
    yaml.safe_dump(cfg, f, sort_keys=False)

model = YOLO("yolo11n.pt")
model.train(
    data=merged_yaml,
    epochs=100,
    patience=30,
    imgsz=640,
    batch=16,
    workers=2,
    degrees=180.0,
    fliplr=0.5,
    flipud=0.5,
    seed=0,
    plots=True,
    project="/content/runs_v2",
    name="v2d",
    exist_ok=True,
)

best = YOLO("/content/runs_v2/v2d/weights/best.pt")
onnx_path = best.export(format="onnx", opset=12, imgsz=640, simplify=True)
print("EXPORTED ONNX:", onnx_path)
files.download(onnx_path)
