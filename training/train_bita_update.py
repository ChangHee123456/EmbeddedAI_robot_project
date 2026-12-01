# -*- coding: utf-8 -*-
"""Train on the complete dataset, compare ONNX models, and export a Nano result bundle.
No robot control or camera code is imported.
"""
import argparse
import hashlib
import json
import os
import platform
import shutil
import sys
import zipfile
from pathlib import Path

NAMES = ["AA", "ball", "bita500", "cup", "defective", "eraser", "square"]


def save_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def sha256(path):
    digest = hashlib.sha256()
    with open(str(path), "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def metric_summary(metrics):
    classes = {}
    for index, class_id in enumerate(metrics.box.ap_class_index):
        class_id = int(class_id)
        classes[NAMES[class_id]] = {
            "ap50": float(metrics.box.ap50[index]),
            "ap50_95": float(metrics.box.ap[index]),
        }
    if "bita500" not in classes:
        raise RuntimeError("Test set has no evaluated bita500 class.")
    return {
        "map50": float(metrics.box.map50),
        "map50_95": float(metrics.box.map),
        "per_class": classes,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--baseline", help="Current v2c ONNX, if available; omission disables deployment recommendation.")
    parser.add_argument("--output", default="bita_training_results")
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--model", default="yolo11n.pt")
    parser.add_argument("--device", default=None)
    args = parser.parse_args()

    import onnx
    import torch
    import ultralytics
    import yaml
    from ultralytics import YOLO

    dataset = Path(args.dataset).resolve()
    baseline = Path(args.baseline).resolve() if args.baseline else None
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    config = yaml.safe_load((dataset / "data.yaml").read_text(encoding="utf-8"))
    actual_names = config["names"]
    if isinstance(actual_names, dict):
        actual_names = [actual_names[k] for k in sorted(actual_names)]
    if actual_names != NAMES:
        raise RuntimeError("Dataset class order differs from the deployed model.")
    manifest = json.loads((dataset / "manifest.json").read_text(encoding="utf-8-sig"))
    for row in manifest:
        image = dataset / "images" / row["split"] / row["file"]
        label = dataset / "labels" / row["split"] / (Path(row["file"]).stem + ".txt")
        if sha256(image) != row["sha256"] or sha256(label) != row["label_sha256"]:
            raise RuntimeError("Dataset hash mismatch: " + row["file"])
    expected = {"train": 512, "val": 55, "test": 54}
    counts = {key: sum(row["split"] == key for row in manifest) for key in expected}
    if counts != expected:
        raise RuntimeError("Unexpected dataset counts: " + str(counts))

    config["path"] = str(dataset)
    resolved_yaml = output / "data.yaml"
    resolved_yaml.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
    device = args.device if args.device is not None else ("0" if torch.cuda.is_available() else "cpu")
    save_json(output / "environment.json", {
        "python": platform.python_version(), "torch": torch.__version__,
        "ultralytics": ultralytics.__version__, "onnx": onnx.__version__,
        "cuda_available": torch.cuda.is_available(), "training_device": device,
        "baseline_sha256": sha256(baseline) if baseline else None, "dataset_counts": counts,
    })

    def evaluate(path, name):
        model = YOLO(str(path), task="detect")
        result = model.val(
            data=str(resolved_yaml), split="test", imgsz=640, batch=1,
            device="cpu", workers=0, rect=False, half=False,
            project=str(output), name=name, exist_ok=False, plots=True,
        )
        return metric_summary(result)

    print("1/4 Evaluate the current v2c ONNX baseline when available.", flush=True)
    before = evaluate(baseline, "baseline_test") if baseline else None
    save_json(output / "baseline_metrics.json", before or {
        "available": False,
        "reason": "Nano was offline when preparing the bundle. No before/after improvement claim is possible.",
    })

    print("2/4 Train using 512 train images; keep 55 validation and 54 test images separate.", flush=True)
    model = YOLO(args.model)
    model.train(
        data=str(resolved_yaml), epochs=args.epochs, imgsz=640,
        batch=2 if str(device) == "cpu" else 16, device=device,
        workers=0 if os.name == "nt" else 2,
        patience=30, degrees=10, seed=0,
        project=str(output), name="train_v2d", exist_ok=False, plots=True,
    )
    trained_best = Path(model.trainer.best).resolve()
    if not trained_best.is_file():
        raise RuntimeError("Training did not produce best.pt.")

    print("3/4 Export static YOLO11 ONNX for Jetson Nano.", flush=True)
    best = YOLO(str(trained_best))
    exported = Path(best.export(
        format="onnx", opset=12, imgsz=640, batch=1,
        dynamic=False, simplify=True, nms=False, device="cpu",
    )).resolve()
    graph = onnx.load(str(exported))
    onnx.checker.check_model(graph)
    shape_in = [int(dim.dim_value) for dim in graph.graph.input[0].type.tensor_type.shape.dim]
    shape_out = [int(dim.dim_value) for dim in graph.graph.output[0].type.tensor_type.shape.dim]
    if shape_in != [1, 3, 640, 640] or shape_out != [1, 11, 8400]:
        raise RuntimeError("Unexpected engine interface: %s -> %s" % (shape_in, shape_out))
    opsets = {item.domain: item.version for item in graph.opset_import}
    if opsets.get("", 0) != 12:
        raise RuntimeError("ONNX export is not opset 12.")

    print("4/4 Evaluate candidate ONNX with identical settings.", flush=True)
    after = evaluate(exported, "candidate_test")
    per_class_delta = {
        name: after["per_class"][name]["ap50"] - before["per_class"][name]["ap50"]
        for name in NAMES if name in before["per_class"] and name in after["per_class"]
    } if before else {}
    bita_delta = per_class_delta.get("bita500")
    overall_delta = after["map50"] - before["map50"] if before else None
    report = {
        "baseline": before, "candidate": after,
        "bita500_ap50_delta": bita_delta, "map50_delta": overall_delta,
        "per_class_ap50_delta": per_class_delta,
        "candidate_sha256": sha256(exported),
        "candidate_for_deployment": bool(
            before is not None and bita_delta > 0 and overall_delta >= -0.01
            and all(delta >= -0.05 for delta in per_class_delta.values())
        ),
        "notes": [
            "Checkpoint selected by the validation split, never by the test split.",
            "When a baseline is supplied, both models are tested as FP32 ONNX using identical settings.",
            "The old test set informed the improvement plan; new independently recorded test images are still needed.",
            "No automatic deployment or robot motion occurs in this script.",
        ],
    }
    save_json(output / "comparison.json", report)
    deliverables = output / "deliverables"
    deliverables.mkdir()
    shutil.copy2(str(trained_best), str(deliverables / "best.pt"))
    shutil.copy2(str(exported), str(deliverables / "best.onnx"))
    for name in ("comparison.json", "baseline_metrics.json", "environment.json"):
        shutil.copy2(str(output / name), str(deliverables / name))
    shutil.copy2(str(dataset / "summary.json"), str(deliverables / "dataset_summary.json"))
    for filename in ("args.yaml", "results.csv", "results.png"):
        source = output / "train_v2d" / filename
        if source.exists():
            shutil.copy2(str(source), str(deliverables / filename))
    (deliverables / "DEPLOYMENT.txt").write_text(
        "On the target Jetson Nano, build a NEW engine file before replacing the running model.\n"
        "/usr/src/tensorrt/bin/trtexec --onnx=best.onnx --saveEngine=v2d_bita.engine --fp16 --workspace=1024\n"
        "Review comparison.json and test live inference. Keep v2c.engine for rollback.\n",
        encoding="utf-8",
    )
    archive = output / "bita500_training_result.zip"
    with zipfile.ZipFile(str(archive), "w", zipfile.ZIP_DEFLATED) as zipped:
        for path in deliverables.iterdir():
            zipped.write(str(path), path.name)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    print("RESULT_ZIP=" + str(archive), flush=True)


if __name__ == "__main__":
    main()
