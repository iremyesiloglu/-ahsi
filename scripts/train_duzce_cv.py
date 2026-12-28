"""Cross-validated Düzce fine-tuning for the accessibility detector.

Only 16 Düzce frames carry clean labels (57 boxes), and the six old
pseudo-labelled positives in data/ground_truth_150 are whole-frame boxes that
poison training. This script therefore:

1. Splits the 16 labelled frames into K folds (round-robin on sorted stems).
2. For each fold, fine-tunes the open-source base checkpoint on the other
   K-1 folds (oversampled) plus the empty Düzce negatives, with the backbone
   frozen. The fold's own frames are never seen during training.
3. Pools the out-of-fold predictions from all folds to report honest metrics
   over every labelled frame (each frame is scored by a model that never saw it).
4. Trains the deployed model on all labelled frames with the same recipe and
   copies it to the weights path the web app loads.

Usage:
    python scripts/train_duzce_cv.py --only-fold 0
    python scripts/train_duzce_cv.py --final
    python scripts/train_duzce_cv.py            # all folds, then final
"""

import argparse
import json
import os
import shutil
import time
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np

# Ultralytics 8.1 np.trapz kullanır; bu işlev NumPy 2.4 ile kaldırıldı.
if not hasattr(np, "trapz"):
    np.trapz = np.trapezoid

CLASS_NAMES = ["curb_ramp", "missing_ramp", "obstacle", "surface_problem"]
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def read_label_lines(path: Path) -> List[str]:
    if not path.is_file():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_labelled_pool(labels_dir: Path) -> List[str]:
    stems = sorted(
        path.stem
        for path in (labels_dir / "labels").glob("*.txt")
        if read_label_lines(path) and (labels_dir / "images" / f"{path.stem}.jpg").is_file()
    )
    if len(stems) < 2:
        raise RuntimeError(f"Not enough labelled frames in {labels_dir}")
    return stems


def load_negative_frames(negatives_dir: Path, excluded_stems: Sequence[str]) -> List[str]:
    excluded = set(excluded_stems)
    stems = []
    for path in sorted((negatives_dir / "labels").glob("*.txt")):
        label = negatives_dir / "labels" / path.name
        image = negatives_dir / "images" / f"{path.stem}.jpg"
        if path.stem in excluded or not image.is_file():
            continue
        if not read_label_lines(label):
            stems.append(path.stem)
    return stems


def load_hard_negatives(path: Path, root: Path) -> List[Tuple[Path, str]]:
    """Reviewed false-alarm frames as (image path, measurement group) pairs."""
    if not path or not path.is_file():
        return []
    items = json.loads(path.read_text(encoding="utf-8"))["frames"]
    return [(root / item["image"], item["group"]) for item in items if (root / item["image"]).is_file()]


def hard_negatives_for_fold(hard_negatives: Sequence[Tuple[Path, str]], fold_index: int) -> List[Path]:
    """Each fold trains on one time-separated group, so false alarms can be counted on the other."""
    group = "A" if fold_index % 2 == 0 else "B"
    return [path for path, item_group in hard_negatives if item_group == group]


def add_hard_negatives(train_dir: Path, images: Sequence[Path], repeat: int) -> None:
    for index in range(max(1, repeat)):
        for image in images:
            shutil.copy2(image, train_dir / "images" / f"hard_r{index}_{image.stem}.jpg")
            (train_dir / "labels" / f"hard_r{index}_{image.stem}.txt").write_text("", encoding="utf-8")


def split_folds(stems: Sequence[str], fold_count: int) -> List[List[str]]:
    folds: List[List[str]] = [[] for _ in range(fold_count)]
    for index, stem in enumerate(stems):
        folds[index % fold_count].append(stem)
    return folds


def _copy_sample(src_images: Path, src_labels: Path, stem: str, dst_dir: Path, dst_stem: str) -> None:
    shutil.copy2(src_images / f"{stem}.jpg", dst_dir / "images" / f"{dst_stem}.jpg")
    shutil.copy2(src_labels / f"{stem}.txt", dst_dir / "labels" / f"{dst_stem}.txt")


def _prepare_dirs(root: Path) -> None:
    if root.exists():
        shutil.rmtree(root)
    for split in ("train", "val"):
        (root / split / "images").mkdir(parents=True, exist_ok=True)
        (root / split / "labels").mkdir(parents=True, exist_ok=True)


def _write_dataset_yaml(root: Path, has_val: bool) -> Path:
    yaml_path = root / "dataset.yaml"
    val_line = "val/images" if has_val else "train/images"
    yaml_path.write_text(
        "\n".join(
            [
                f"path: {root.resolve()}",
                "train: train/images",
                f"val: {val_line}",
                f"nc: {len(CLASS_NAMES)}",
                f"names: [{', '.join(CLASS_NAMES)}]",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return yaml_path


def build_fold_dataset(
    datasets_root: Path,
    labels_dir: Path,
    negatives_dir: Path,
    train_positives: Sequence[str],
    val_positives: Sequence[str],
    negatives: Sequence[str],
    pos_repeat: int,
    neg_repeat: int,
    hard_negatives: Sequence[Path] = (),
    hard_repeat: int = 1,
) -> Path:
    root = datasets_root / "fold"
    _prepare_dirs(root)
    for repeat in range(max(1, pos_repeat)):
        for stem in train_positives:
            _copy_sample(
                labels_dir / "images", labels_dir / "labels", stem, root / "train", f"pos_r{repeat}_{stem}"
            )
    for repeat in range(max(1, neg_repeat)):
        for stem in negatives:
            _copy_sample(
                negatives_dir / "images",
                negatives_dir / "labels",
                stem,
                root / "train",
                f"neg_r{repeat}_{stem}",
            )
    add_hard_negatives(root / "train", hard_negatives, hard_repeat)
    for stem in val_positives:
        _copy_sample(labels_dir / "images", labels_dir / "labels", stem, root / "val", stem)
    return _write_dataset_yaml(root, has_val=bool(val_positives))


def build_final_dataset(
    datasets_root: Path,
    labels_dir: Path,
    negatives_dir: Path,
    positives: Sequence[str],
    negatives: Sequence[str],
    pos_repeat: int,
    neg_repeat: int,
    hard_negatives: Sequence[Path] = (),
    hard_repeat: int = 1,
) -> Path:
    root = datasets_root / "final"
    _prepare_dirs(root)
    for repeat in range(max(1, pos_repeat)):
        for stem in positives:
            _copy_sample(
                labels_dir / "images", labels_dir / "labels", stem, root / "train", f"pos_r{repeat}_{stem}"
            )
    for repeat in range(max(1, neg_repeat)):
        for stem in negatives:
            _copy_sample(
                negatives_dir / "images",
                negatives_dir / "labels",
                stem,
                root / "train",
                f"neg_r{repeat}_{stem}",
            )
    add_hard_negatives(root / "train", hard_negatives, hard_repeat)
    return _write_dataset_yaml(root, has_val=False)


def train_model(dataset_yaml: Path, args: argparse.Namespace, run_name: str, validate: bool) -> Path:
    os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
    import torch
    from ultralytics import YOLO

    if args.threads > 0:
        torch.set_num_threads(args.threads)
    # Second stage: continue each run from its own earlier checkpoint, so a fold's
    # validation frames stay unseen across both stages.
    stage_one = args.stage_one_dir / f"{run_name}.pt" if args.stage_one_dir else args.base_weights
    model = YOLO(str(stage_one))
    started = time.time()
    model.train(
        data=str(dataset_yaml),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        workers=args.workers,
        cache=True,  # decode each large street frame once, not on every mosaic
        optimizer="AdamW",
        lr0=args.lr0,
        lrf=0.1,
        weight_decay=0.0005,
        warmup_epochs=1.0,
        cos_lr=True,
        mosaic=1.0,
        close_mosaic=max(1, args.epochs // 5),
        fliplr=0.5,
        scale=0.5,
        freeze=args.freeze,
        seed=args.seed,
        project=str(args.work_root / "runs"),
        name=run_name,
        exist_ok=True,
        plots=False,
        val=validate,
        verbose=False,
    )
    print(f"[train] {run_name} finished in {time.time() - started:.1f}s", flush=True)
    weights = args.work_root / "runs" / run_name / "weights" / "last.pt"
    if not weights.is_file():
        raise RuntimeError(f"Training did not produce {weights}")
    return weights


def predict_frames(model, image_paths: Sequence[Path], imgsz: int, conf: float) -> List[dict]:
    results = model.predict(
        source=[str(path) for path in image_paths],
        imgsz=imgsz,
        conf=conf,
        batch=max(1, min(8, len(image_paths))),
        verbose=False,
    )
    output = []
    for path, result in zip(image_paths, results):
        boxes = []
        if result.boxes is not None:
            for box in result.boxes:
                boxes.append(
                    {
                        "class_id": int(box.cls.item()),
                        "confidence": float(box.conf.item()),
                        "xyxy": [float(value) for value in box.xyxy[0].tolist()],
                    }
                )
        output.append({"path": path, "boxes": boxes})
    return output


def load_ground_truth(label_path: Path, width: int, height: int) -> List[dict]:
    boxes = []
    for line in read_label_lines(label_path):
        parts = line.split()
        if len(parts) != 5:
            continue
        class_id = int(parts[0])
        cx, cy, bw, bh = map(float, parts[1:])
        boxes.append(
            {
                "class_id": class_id,
                "xyxy": [
                    (cx - bw / 2) * width,
                    (cy - bh / 2) * height,
                    (cx + bw / 2) * width,
                    (cy + bh / 2) * height,
                ],
            }
        )
    return boxes


def box_iou_xyxy(a: Sequence[float], b: Sequence[float]) -> float:
    inter_x1 = max(a[0], b[0])
    inter_y1 = max(a[1], b[1])
    inter_x2 = min(a[2], b[2])
    inter_y2 = min(a[3], b[3])
    inter = max(0.0, inter_x2 - inter_x1) * max(0.0, inter_y2 - inter_y1)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def match_image(predictions: Sequence[dict], ground_truth: Sequence[dict], iou_threshold: float) -> List[int]:
    matched = [0] * len(ground_truth)
    tp = []
    for prediction in sorted(predictions, key=lambda item: item["confidence"], reverse=True):
        best_iou, best_index = 0.0, -1
        for index, truth in enumerate(ground_truth):
            if truth["class_id"] != prediction["class_id"] or matched[index]:
                continue
            iou = box_iou_xyxy(prediction["xyxy"], truth["xyxy"])
            if iou > best_iou:
                best_iou, best_index = iou, index
        if best_index >= 0 and best_iou >= iou_threshold:
            matched[best_index] = 1
            tp.append(1)
        else:
            tp.append(0)
    return tp


def average_precision(tp_sorted: Sequence[int], ground_truth_count: int) -> float:
    if ground_truth_count == 0:
        return 0.0
    if not tp_sorted:
        return 0.0
    tp_cumulative = 0
    fp_cumulative = 0
    recalls: List[float] = []
    precisions: List[float] = []
    for hit in tp_sorted:
        tp_cumulative += hit
        fp_cumulative += 1 - hit
        recalls.append(tp_cumulative / ground_truth_count)
        precisions.append(tp_cumulative / (tp_cumulative + fp_cumulative))
    for index in range(len(precisions) - 2, -1, -1):
        precisions[index] = max(precisions[index], precisions[index + 1])
    total = 0.0
    for step in range(101):
        threshold = step / 100
        best = 0.0
        for recall, precision in zip(recalls, precisions):
            if recall >= threshold and precision > best:
                best = precision
        total += best
    return total / 101


def precision_recall_at_best_f1(tp_sorted: Sequence[int], ground_truth_count: int) -> Tuple[float, float]:
    if not tp_sorted or ground_truth_count == 0:
        return 0.0, 0.0
    tp_cumulative = 0
    fp_cumulative = 0
    best = (0.0, 0.0, 0.0)
    for hit in tp_sorted:
        tp_cumulative += hit
        fp_cumulative += 1 - hit
        precision = tp_cumulative / (tp_cumulative + fp_cumulative)
        recall = tp_cumulative / ground_truth_count
        f1 = 2 * precision * recall / (precision + recall) if precision + recall > 0 else 0.0
        if f1 >= best[0]:
            best = (f1, precision, recall)
    return best[1], best[2]


class Evaluator:
    """Collect predictions and ground truth for a set of frames, then score them."""

    def __init__(self) -> None:
        self.frames: Dict[str, dict] = {}

    def add(self, image_key: str, predictions: Sequence[dict], ground_truth: Sequence[dict]) -> None:
        self.frames[image_key] = {
            "predictions": [
                {**prediction, "confidence": float(prediction["confidence"])}
                for prediction in predictions
            ],
            "ground_truth": list(ground_truth),
        }

    def _sorted_tp(self, frame_keys: Sequence[str], class_id: int, iou_threshold: float) -> List[int]:
        ordered = []
        for key in frame_keys:
            frame = self.frames[key]
            tp = match_image(
                [p for p in frame["predictions"] if p["class_id"] == class_id],
                [g for g in frame["ground_truth"] if g["class_id"] == class_id],
                iou_threshold,
            )
            predictions = sorted(
                [p for p in frame["predictions"] if p["class_id"] == class_id],
                key=lambda item: item["confidence"],
                reverse=True,
            )
            ordered.extend(zip([p["confidence"] for p in predictions], tp))
        ordered.sort(key=lambda item: item[0], reverse=True)
        return [hit for _, hit in ordered]

    def compute(self, frame_keys: Sequence[str]) -> dict:
        thresholds = [round(0.5 + 0.05 * step, 2) for step in range(10)]
        per_class = {}
        for class_id, class_name in enumerate(CLASS_NAMES):
            gt_count = sum(
                1
                for key in frame_keys
                for truth in self.frames[key]["ground_truth"]
                if truth["class_id"] == class_id
            )
            tp_50 = self._sorted_tp(frame_keys, class_id, 0.5)
            precision, recall = precision_recall_at_best_f1(tp_50, gt_count)
            ap_values = [
                average_precision(self._sorted_tp(frame_keys, class_id, threshold), gt_count)
                for threshold in thresholds
            ]
            per_class[class_name] = {
                "class_id": class_id,
                "ground_truth_boxes": gt_count,
                "precision": precision,
                "recall": recall,
                "mAP@0.5": ap_values[0],
                "mAP@0.5:0.95": sum(ap_values) / len(ap_values),
            }
        scored = [item for item in per_class.values() if item["ground_truth_boxes"] > 0]
        return {
            "frames": len(frame_keys),
            "ground_truth_boxes": sum(len(self.frames[key]["ground_truth"]) for key in frame_keys),
            "precision": sum(item["precision"] for item in scored) / len(scored),
            "recall": sum(item["recall"] for item in scored) / len(scored),
            "mAP@0.5": sum(item["mAP@0.5"] for item in scored) / len(scored),
            "mAP@0.5:0.95": sum(item["mAP@0.5:0.95"] for item in scored) / len(scored),
            "per_class": per_class,
        }

    def runtime_threshold_report(self, frame_keys: Sequence[str], confidence: float) -> dict:
        total_boxes = 0
        true_positives = 0
        images_with_prediction = 0
        for key in frame_keys:
            frame = self.frames[key]
            predictions = [p for p in frame["predictions"] if p["confidence"] >= confidence]
            tp = match_image(predictions, frame["ground_truth"], 0.5)
            total_boxes += len(predictions)
            true_positives += sum(tp)
            if predictions:
                images_with_prediction += 1
        ground_truth_boxes = sum(len(self.frames[key]["ground_truth"]) for key in frame_keys)
        return {
            "images": len(frame_keys),
            "total_boxes": total_boxes,
            "images_with_prediction": images_with_prediction,
            "true_positives_at_iou_0.5": true_positives,
            "precision_at_iou_0.5": true_positives / total_boxes if total_boxes else 0.0,
            "recall_at_iou_0.5": true_positives / ground_truth_boxes if ground_truth_boxes else 0.0,
        }


def load_image_size(path: Path) -> Tuple[int, int]:
    from PIL import Image

    with Image.open(path) as image:
        return image.width, image.height


def evaluate_folds(args: argparse.Namespace, folds: List[List[str]]) -> dict:
    os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
    from ultralytics import YOLO

    evaluator = Evaluator()
    fold_reports = []
    for fold_index, val_stems in enumerate(folds):
        weights = args.work_root / "runs" / f"fold{fold_index}" / "weights" / "last.pt"
        if not weights.is_file():
            raise FileNotFoundError(f"Fold checkpoint missing: {weights}")
        model = YOLO(str(weights))
        image_paths = [args.labels_dir / "images" / f"{stem}.jpg" for stem in val_stems]
        predictions = predict_frames(model, image_paths, args.imgsz, conf=0.001)
        for stem, item in zip(val_stems, predictions):
            width, height = load_image_size(item["path"])
            ground_truth = load_ground_truth(args.labels_dir / "labels" / f"{stem}.txt", width, height)
            evaluator.add(stem, item["boxes"], ground_truth)
        fold_metrics = evaluator.compute(val_stems)
        fold_reports.append(
            {
                "fold": fold_index,
                "val_frames": val_stems,
                "precision": fold_metrics["precision"],
                "recall": fold_metrics["recall"],
                "mAP@0.5": fold_metrics["mAP@0.5"],
                "mAP@0.5:0.95": fold_metrics["mAP@0.5:0.95"],
            }
        )
        print(
            f"[cv] fold {fold_index}: mAP@0.5 {fold_metrics['mAP@0.5']:.4f} "
            f"P {fold_metrics['precision']:.3f} R {fold_metrics['recall']:.3f}",
            flush=True,
        )
    return {"evaluator": evaluator, "all_stems": sorted(evaluator.frames), "folds": fold_reports}


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="K-fold Düzce fine-tuning and out-of-fold evaluation")
    parser.add_argument("--labels-dir", type=Path, default=root / "data" / "heldout_eval")
    parser.add_argument("--negatives-dir", type=Path, default=root / "data" / "ground_truth_150")
    parser.add_argument(
        "--base-weights",
        type=Path,
        default=root / "runs" / "train" / "accessibility_combined" / "weights" / "best.pt",
    )
    parser.add_argument("--work-root", type=Path, default=root / "runs" / "train" / "accessibility_cv")
    parser.add_argument(
        "--deploy-weights",
        type=Path,
        default=root / "runs" / "train" / "accessibility_finetune" / "weights" / "best.pt",
    )
    parser.add_argument("--metrics-out", type=Path, default=root / "results" / "fine_tune_metrics.json")
    parser.add_argument("--folds", type=int, default=4)
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--freeze", type=int, default=10)
    parser.add_argument("--lr0", type=float, default=0.001)
    parser.add_argument("--pos-repeat", type=int, default=4)
    parser.add_argument("--neg-repeat", type=int, default=1)
    parser.add_argument("--hard-negatives", type=Path, default=root / "results" / "hard_negatives.json")
    parser.add_argument(
        "--stage-one-dir",
        type=Path,
        default=None,
        help="Folder with fold0.pt..foldN.pt and final.pt to continue from instead of --base-weights",
    )
    parser.add_argument("--hard-repeat", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--threads", type=int, default=0)
    parser.add_argument("--confidence", type=float, default=0.10)
    parser.add_argument("--only-fold", type=int, default=None)
    parser.add_argument("--final", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    positives = load_labelled_pool(args.labels_dir)
    negatives = load_negative_frames(args.negatives_dir, positives)
    folds = split_folds(positives, args.folds)
    hard_negatives = load_hard_negatives(args.hard_negatives, Path(__file__).resolve().parent.parent)
    datasets_root = args.work_root / "datasets"
    print(
        f"[data] labelled positives {len(positives)}, negatives {len(negatives)}, folds {args.folds}",
        flush=True,
    )

    if args.only_fold is not None:
        fold_index = args.only_fold
        train_positives = [stem for i, fold in enumerate(folds) if i != fold_index for stem in fold]
        dataset_yaml = build_fold_dataset(
            datasets_root / f"fold{fold_index}",
            args.labels_dir,
            args.negatives_dir,
            train_positives,
            folds[fold_index],
            negatives,
            args.pos_repeat,
            args.neg_repeat,
            hard_negatives_for_fold(hard_negatives, fold_index),
            args.hard_repeat,
        )
        train_model(dataset_yaml, args, f"fold{fold_index}", validate=False)
        return

    if not args.final:
        for fold_index in range(args.folds):
            train_positives = [stem for i, fold in enumerate(folds) if i != fold_index for stem in fold]
            dataset_yaml = build_fold_dataset(
                datasets_root / f"fold{fold_index}",
                args.labels_dir,
                args.negatives_dir,
                train_positives,
                folds[fold_index],
                negatives,
                args.pos_repeat,
                args.neg_repeat,
                hard_negatives_for_fold(hard_negatives, fold_index),
                args.hard_repeat,
            )
            train_model(dataset_yaml, args, f"fold{fold_index}", validate=False)

    cv = evaluate_folds(args, folds)
    evaluator: Evaluator = cv["evaluator"]
    all_stems = cv["all_stems"]
    pooled = evaluator.compute(all_stems)
    runtime_report = evaluator.runtime_threshold_report(all_stems, args.confidence)

    final_dataset_yaml = build_final_dataset(
        datasets_root,
        args.labels_dir,
        args.negatives_dir,
        positives,
        negatives,
        args.pos_repeat,
        args.neg_repeat,
        [path for path, _ in hard_negatives],
        args.hard_repeat,
    )
    final_weights = train_model(final_dataset_yaml, args, "final", validate=False)
    args.deploy_weights.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(final_weights, args.deploy_weights)

    report = {
        "weights": str(args.deploy_weights.relative_to(Path(__file__).resolve().parent.parent)).replace("\\", "/"),
        "checkpoint": "trained on all 16 labelled Düzce frames with the CV recipe (deployed)",
        "protocol": "4-fold cross-validation, pooled out-of-fold predictions on 16 labelled Düzce frames (predict pipeline, imgsz 640, conf 0.001; classes with ground truth averaged; 101-point AP)",
        "data_dir": str(args.labels_dir.relative_to(Path(__file__).resolve().parent.parent)).replace("\\", "/"),
        "imgsz": args.imgsz,
        "confidence_threshold": args.confidence,
        "precision": pooled["precision"],
        "recall": pooled["recall"],
        "mAP@0.5": pooled["mAP@0.5"],
        "mAP@0.5:0.95": pooled["mAP@0.5:0.95"],
        "per_class": pooled["per_class"],
        "predictions_at_threshold": runtime_report,
        "cv": {
            "fold_count": args.folds,
            "labelled_frames": len(positives),
            "labelled_boxes": pooled["ground_truth_boxes"],
            "negative_frames": len(negatives),
            "hard_negative_frames": len(hard_negatives),
            "recipe": {
                "base_weights": str(args.base_weights.relative_to(Path(__file__).resolve().parent.parent)).replace("\\", "/"),
                "epochs": args.epochs,
                "continued_from_stage_one": bool(args.stage_one_dir),
                "batch": args.batch,
                "imgsz": args.imgsz,
                "freeze_backbone_layers": args.freeze,
                "optimizer": "AdamW",
                "lr0": args.lr0,
                "positive_repeat": args.pos_repeat,
                "negative_repeat": args.neg_repeat,
                "hard_negative_repeat": args.hard_repeat,
                "seed": args.seed,
            },
            "folds": cv["folds"],
        },
    }
    args.metrics_out.parent.mkdir(parents=True, exist_ok=True)
    args.metrics_out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
