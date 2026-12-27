"""Evaluate a trained YOLO checkpoint on a Düzce YOLO dataset folder.

Usage:
    python scripts/evaluate_model.py --weights runs/train/accessibility_finetune/weights/best.pt \
        --data-dir data/heldout_eval --out results/fine_tune_metrics.json
"""

import argparse
import json
import os
import tempfile
from pathlib import Path

import yaml

CLASS_NAMES = ["curb_ramp", "missing_ramp", "obstacle", "surface_problem"]


def build_eval_yaml(data_dir: Path, work_dir: Path) -> Path:
    data_dir = data_dir.resolve()
    if not (data_dir / "images").is_dir() or not (data_dir / "labels").is_dir():
        raise FileNotFoundError(f"{data_dir} must contain images/ and labels/ folders")
    yaml_path = work_dir / "eval_dataset.yaml"
    payload = {
        "path": str(data_dir),
        "train": "images",
        "val": "images",
        "nc": len(CLASS_NAMES),
        "names": CLASS_NAMES,
    }
    with open(yaml_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(payload, f, sort_keys=False)
    return yaml_path


def evaluate(weights: Path, data_dir: Path, imgsz: int, conf: float) -> dict:
    os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
    from ultralytics import YOLO

    with tempfile.TemporaryDirectory(prefix="ahsi-eval-") as tmp:
        dataset_yaml = build_eval_yaml(data_dir, Path(tmp))
        model = YOLO(str(weights))
        metrics = model.val(
            data=str(dataset_yaml),
            imgsz=imgsz,
            batch=4,
            plots=False,
            project=tmp,
            name="val",
            verbose=False,
        )
        box = metrics.box
        class_indexes = {
            int(class_id): position
            for position, class_id in enumerate(getattr(box, "ap_class_index", range(len(CLASS_NAMES))))
        }
        per_class = {}
        for idx, name in enumerate(CLASS_NAMES):
            position = class_indexes.get(idx)
            per_class[name] = {
                "class_id": idx,
                "precision": float(box.p[position]) if position is not None else 0.0,
                "recall": float(box.r[position]) if position is not None else 0.0,
                "mAP@0.5": float(box.ap50[position]) if position is not None else 0.0,
                "mAP@0.5:0.95": float(box.ap[position]) if position is not None and hasattr(box, "ap") else 0.0,
            }

        predictions = 0
        images_with_prediction = 0
        predicted_images = 0
        for image_path in sorted((data_dir / "images").iterdir()):
            if image_path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            predicted_images += 1
            result = model.predict(str(image_path), imgsz=imgsz, conf=conf, verbose=False)[0]
            count = int(len(result.boxes)) if result.boxes is not None else 0
            predictions += count
            if count:
                images_with_prediction += 1

    return {
        "weights": str(weights),
        "data_dir": str(data_dir),
        "imgsz": imgsz,
        "confidence_threshold": conf,
        "precision": float(box.mp),
        "recall": float(box.mr),
        "mAP@0.5": float(box.map50),
        "mAP@0.5:0.95": float(box.map),
        "per_class": per_class,
        "predictions_at_threshold": {
            "images": predicted_images,
            "total_boxes": predictions,
            "images_with_prediction": images_with_prediction,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate YOLO model on a Düzce dataset folder")
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--conf", type=float, default=0.10)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    report = evaluate(args.weights, args.data_dir, args.imgsz, args.conf)
    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
