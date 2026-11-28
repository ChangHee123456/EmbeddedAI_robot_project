"""Validate the merged data and build a portable Colab input bundle (standard library only)."""
import ast
import hashlib
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "v2d_bita_upright"
NAMES = ["AA", "ball", "bita500", "cup", "defective", "eraser", "square"]


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def cell(kind, source):
    value = {"cell_type": kind, "metadata": {}, "source": source.splitlines(keepends=True)}
    if kind == "code":
        value.update(execution_count=None, outputs=[])
    return value


def main():
    rows = json.loads((DATA / "manifest.json").read_text(encoding="utf-8-sig"))
    names = ast.literal_eval(re.search(r"names:\s*(\[[^\n]+\])", (DATA / "data.yaml").read_text()).group(1))
    assert names == NAMES, names
    counts = {s: sum(r["split"] == s for r in rows) for s in ("train", "val", "test")}
    assert counts == {"train": 512, "val": 55, "test": 54}, counts
    seen = set()
    source_counts = {}
    hashes_by_split = {}
    files = []
    instances = {s: [0] * 7 for s in counts}
    for row in rows:
        split, filename = row["split"], row["file"]
        assert Path(filename).name == filename
        key = (split, filename)
        assert key not in seen
        seen.add(key)
        image = DATA / "images" / split / filename
        label = DATA / "labels" / split / (Path(filename).stem + ".txt")
        assert sha(image) == row["sha256"], str(image)
        assert sha(label) == row["label_sha256"], str(label)
        for line in label.read_text(encoding="utf-8-sig").splitlines():
            if not line.strip():
                continue
            values = line.split()
            assert len(values) == 5, str(label)
            cls = int(values[0])
            assert 0 <= cls < 7
            x, y, w, h = map(float, values[1:])
            assert all(0 <= v <= 1 for v in (x, y, w, h)), str(label)
            assert w > 0 and h > 0
            assert min(x - w / 2, y - h / 2) >= -0.0001
            assert max(x + w / 2, y + h / 2) <= 1.0001
            instances[split][cls] += 1
        if row["source"] == "existing_v2":
            original = ROOT.parent / "data" / "v2"
            assert sha(original / "images" / split / filename) == row["sha256"]
            assert sha(original / "labels" / split / label.name) == row["label_sha256"]
        else:
            assert split == "train" and row["source"] == "hyeseong_20261119_102934"
            assert len(label.read_text().splitlines()) == 1 and int(label.read_text().split()[0]) == 2
        hashes_by_split.setdefault(row["sha256"], set()).add(split)
        source_counts[row["source"]] = source_counts.get(row["source"], 0) + 1
        files += [image, label]
    assert source_counts == {"existing_v2": 615, "hyeseong_20261119_102934": 6}, source_counts
    assert len(list((DATA / "images").rglob("*.jpg"))) + len(list((DATA / "images").rglob("*.png"))) + len(list((DATA / "images").rglob("*.jpeg"))) == 621
    assert len(list((DATA / "labels").rglob("*.txt"))) == 621
    duplicates = [digest for digest, splits in hashes_by_split.items() if len(splits) > 1]
    assert not duplicates, "Exact image duplicates across splits: " + str(duplicates)

    notebook = {
        "nbformat": 4, "nbformat_minor": 5,
        "metadata": {"colab": {"name": "bita500_retrain.ipynb"}, "accelerator": "GPU", "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
        "cells": [
            cell("markdown", "# 비타500 추가 사진 반영 학습\n\n기존 615장 + 검토한 정상 병 6장. 학습 512 / 검증 55 / 테스트 54장.\n\n1. 상단 **런타임 → 런타임 유형 변경 → GPU**를 선택합니다.\n2. **런타임 → 모두 실행**을 누릅니다. 파일 선택창에서 `bita500_retrain_input.zip`을 선택합니다.\n3. 완료 후 내려받은 `bita500_training_result.zip`을 Codex에 전달합니다. 나노 적용은 결과 검토 후 진행합니다.\n\n학습은 Colab에서 실행됩니다. 이 노트북은 로봇이나 카메라를 조작하지 않습니다. 기존 테스트는 개선 계획에 사용된 자료이므로 최종 평가는 별도 촬영분이 필요합니다.\n"),
            cell("code", '%pip install -q "ultralytics>=8.3,<9" "onnx>=1.17,<2" onnxruntime onnxslim\n'),
            cell("code", 'import torch\nassert torch.cuda.is_available(), "GPU가 없습니다. 런타임 유형을 GPU로 변경한 뒤 다시 실행하세요."\nprint("GPU:", torch.cuda.get_device_name(0))\n'),
            cell("code", 'from google.colab import files\nfrom pathlib import Path\nimport zipfile, json, hashlib\nuploaded = files.upload()\narchives = [Path(name) for name in uploaded if name.endswith(".zip")]\nassert len(archives) == 1, "bita500_retrain_input.zip 하나를 선택하세요."\njob = Path("/content/bita_job")\nassert not job.exists(), "이미 압축을 풀었습니다. 런타임을 새로 시작하거나 다음 셀부터 실행하세요."\nwith zipfile.ZipFile(archives[0]) as archive:\n    for item in archive.infolist():\n        target = (job / item.filename).resolve()\n        assert target.is_relative_to(job.resolve()), "잘못된 압축 경로"\n    archive.extractall(job)\nprint(json.loads((job / "dataset/summary.json").read_text()))\n'),
            cell("code", 'import subprocess, sys\nresult_dir = Path("/content/bita_results")\nassert not result_dir.exists(), "기존 결과가 있습니다. 런타임을 새로 시작하면 이전 결과가 사라지니 먼저 다운로드하세요."\ncommand = [sys.executable, str(job / "train_bita_update.py"), "--dataset", str(job / "dataset"), "--output", str(result_dir), "--device", "0"]\nbaseline = job / "baseline_v2c.onnx"\nif baseline.exists():\n    command += ["--baseline", str(baseline)]\nelse:\n    print("기존 모델 파일이 없어 새 모델 성능만 평가합니다. 향상 여부 및 배포 판단은 보류합니다.")\nsubprocess.run(command, check=True)\n'),
            cell("code", 'report = json.loads((result_dir / "comparison.json").read_text())\nprint(json.dumps(report, ensure_ascii=False, indent=2))\nfiles.download(str(result_dir / "bita500_training_result.zip"))\n'),
        ],
    }
    for index, entry in enumerate(notebook["cells"]):
        entry["id"] = "bita-cell-%02d" % index
        if entry["cell_type"] == "code":
            code = "".join(entry["source"])
            if not code.startswith("%pip"):
                ast.parse(code)
    nb_path = ROOT / "training" / "bita500_retrain.ipynb"
    nb_path.write_text(json.dumps(notebook, ensure_ascii=False, indent=2), encoding="utf-8")
    archive_path = ROOT / "artifacts" / "bita500_retrain_input.zip"
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            archive.write(path, "dataset/" + path.relative_to(DATA).as_posix())
        for name in ("manifest.json", "summary.json", "data.yaml"):
            archive.write(DATA / name, "dataset/" + name)
        archive.write(ROOT / "training" / "train_bita_update.py", "train_bita_update.py")
        baseline = ROOT / "training" / "baseline_v2c.onnx"
        if baseline.exists() and baseline.stat().st_size == 10669233:
            archive.write(baseline, baseline.name)
    with zipfile.ZipFile(archive_path) as archive:
        assert archive.testzip() is None
        for entry in archive.infolist():
            assert not entry.filename.startswith("/") and ".." not in Path(entry.filename).parts
    report = {"validated": True, "pairs": len(rows), "splits": counts, "sources": source_counts, "class_order": NAMES, "instances_per_class": instances, "exact_cross_split_duplicates": 0, "originals_byte_identical": True, "archive_bytes": archive_path.stat().st_size, "archive_sha256": sha(archive_path), "trained": False}
    (ROOT / "training" / "input_validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
