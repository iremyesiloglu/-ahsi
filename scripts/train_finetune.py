"""Prepare open-source accessibility datasets (Project Sidewalk / Roboflow Universe)
and run leakage-free YOLOv8 fine-tuning without touching the held-out test set.

Target classes (aligned with dataset_config.yaml):
    0: curb_ramp
    1: missing_ramp
    2: obstacle
    3: surface_problem

Allowed open-source licenses:
    - Project Sidewalk: CC BY-NC-SA 4.0
    - Roboflow Universe: CC BY 4.0 / MIT
"""

import argparse
import hashlib
import json
import os
import random
import shutil
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import yaml

CANONICAL_CLASSES = [
    "curb_ramp",
    "missing_ramp",
    "obstacle",
    "surface_problem",
]

ALLOWED_LICENSES = {
    "CC BY-NC-SA 4.0",
    "CC BY 4.0",
    "MIT",
}

# Normalize common Project Sidewalk and Roboflow Universe label names to canonical IDs.
CLASS_NAME_TO_ID: Dict[str, int] = {
    "curb_ramp": 0,
    "curbramp": 0,
    "curb-ramp": 0,
    "curb ramp": 0,
    "missing_ramp": 1,
    "missingramp": 1,
    "missing-ramp": 1,
    "missing ramp": 1,
    "nocurbramp": 1,
    "no_curb_ramp": 1,
    "no-curb-ramp": 1,
    "obstacle": 2,
    "surface_problem": 3,
    "surfaceproblem": 3,
    "surface-problem": 3,
    "surface problem": 3,
}

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def sha256_file(path: Path) -> str:
    """Compute SHA-256 digest of a file for exact duplicate / leakage detection."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_heldout_signatures(heldout_images_dir: Path) -> Tuple[Set[str], Set[str]]:
    """Collect image stems and SHA-256 hashes from the held-out test set."""
    stems: Set[str] = set()
    hashes: Set[str] = set()
    if not heldout_images_dir.exists():
        return stems, hashes
    for item in heldout_images_dir.iterdir():
        if item.is_file() and item.suffix.lower() in IMAGE_EXTENSIONS:
            stems.add(item.stem)
            hashes.add(sha256_file(item))
    return stems, hashes


def ensure_no_path_overlap(source_dir: Path, heldout_dir: Path) -> None:
    """Abort if source_dir overlaps with or resides inside the held-out test set."""
    src_resolved = source_dir.resolve()
    heldout_resolved = heldout_dir.resolve()
    if (
        src_resolved == heldout_resolved
        or heldout_resolved in src_resolved.parents
        or src_resolved in heldout_resolved.parents
    ):
        raise ValueError(
            f"Data leakage blocked: source_dir ({src_resolved}) overlaps with "
            f"held-out test set ({heldout_resolved})."
        )


def download_and_extract_zip(url: str, extract_dir: Path) -> Path:
    """Download a Roboflow/open-source YOLO zip archive and extract it cleanly."""
    extract_dir.mkdir(parents=True, exist_ok=True)
    zip_path = extract_dir / "dataset_download.zip"
    print(f"[*] Downloading dataset archive from {url} ...")
    urllib.request.urlretrieve(url, zip_path)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(extract_dir)
    zip_path.unlink(missing_ok=True)
    return extract_dir


def load_source_class_names(source_dir: Path) -> List[str]:
    """Read class names from data.yaml or classes.txt; default to canonical classes."""
    for yaml_name in ("data.yaml", "dataset.yaml"):
        yaml_path = source_dir / yaml_name
        if yaml_path.exists():
            with open(yaml_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            names = data.get("names")
            if isinstance(names, dict):
                return [names[k] for k in sorted(names.keys(), key=int)]
            if isinstance(names, list):
                return [str(n) for n in names]

    classes_txt = source_dir / "classes.txt"
    if classes_txt.exists():
        with open(classes_txt, "r", encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip()]

    return list(CANONICAL_CLASSES)


def build_class_id_remap(source_names: List[str]) -> Dict[int, int]:
    """Map source class indices to canonical 0..3 indices."""
    remap: Dict[int, int] = {}
    for idx, raw_name in enumerate(source_names):
        key = raw_name.strip().lower()
        if key in CLASS_NAME_TO_ID:
            remap[idx] = CLASS_NAME_TO_ID[key]
    return remap


def discover_image_label_pairs(source_dir: Path) -> List[Tuple[Path, Path]]:
    """Find (image_path, label_path) pairs across standard YOLO folder layouts."""
    pairs: List[Tuple[Path, Path]] = []
    seen_images: Set[Path] = set()

    for img_path in source_dir.rglob("*"):
        if not img_path.is_file() or img_path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        resolved = img_path.resolve()
        if resolved in seen_images:
            continue
        seen_images.add(resolved)

        # Standard YOLO convention: .../images/<name>.jpg -> .../labels/<name>.txt
        parts = list(img_path.parts)
        candidate_labels = [img_path.with_suffix(".txt")]
        if "images" in parts:
            idx = len(parts) - 1 - parts[::-1].index("images")
            lbl_parts = parts[:idx] + ["labels"] + parts[idx + 1 :]
            candidate_labels.insert(0, Path(*lbl_parts).with_suffix(".txt"))

        label_path = next((p for p in candidate_labels if p.exists()), None)
        if label_path is not None:
            pairs.append((img_path, label_path))

    return sorted(pairs, key=lambda pair: str(pair[0]))


def remap_and_validate_label(
    src_label: Path, id_remap: Dict[int, int]
) -> Tuple[List[str], int]:
    """Remap class IDs to 0..3 and validate normalized YOLO bbox coordinates."""
    valid_lines: List[str] = []
    dropped_lines = 0
    with open(src_label, "r", encoding="utf-8") as f:
        for raw_line in f:
            parts = raw_line.strip().split()
            if len(parts) != 5:
                if parts:
                    dropped_lines += 1
                continue
            try:
                src_cls = int(parts[0])
                coords = [float(x) for x in parts[1:]]
            except ValueError:
                dropped_lines += 1
                continue
            if src_cls not in id_remap:
                dropped_lines += 1
                continue
            if not all(0.0 <= c <= 1.0 for c in coords):
                dropped_lines += 1
                continue
            new_cls = id_remap[src_cls]
            valid_lines.append(
                f"{new_cls} {coords[0]:.6f} {coords[1]:.6f} {coords[2]:.6f} {coords[3]:.6f}"
            )
    return valid_lines, dropped_lines


def prepare_finetune_dataset(
    source_dir: Path,
    output_dir: Path,
    heldout_dir: Path,
    source_name: str,
    license_name: str,
    val_ratio: float = 0.15,
    seed: int = 42,
) -> Tuple[Path, Dict[str, object]]:
    """Build a clean train/val YOLO dataset strictly isolated from heldout_dir."""
    if license_name not in ALLOWED_LICENSES:
        raise ValueError(
            f"Unsupported license '{license_name}'. Allowed: {sorted(ALLOWED_LICENSES)}"
        )

    ensure_no_path_overlap(source_dir, heldout_dir)

    heldout_stems, heldout_hashes = collect_heldout_signatures(heldout_dir / "images")
    source_names = load_source_class_names(source_dir)
    id_remap = build_class_id_remap(source_names)
    if not id_remap:
        raise ValueError(
            f"None of the source classes {source_names} match canonical classes {CANONICAL_CLASSES}"
        )

    pairs = discover_image_label_pairs(source_dir)
    if not pairs:
        raise RuntimeError(f"No paired image/label files found under {source_dir}")

    kept_samples: List[Tuple[Path, List[str]]] = []
    skipped_leakage = 0
    skipped_empty = 0
    dropped_boxes = 0
    class_counts = {name: 0 for name in CANONICAL_CLASSES}

    for img_path, lbl_path in pairs:
        img_hash = sha256_file(img_path)
        if img_path.stem in heldout_stems or img_hash in heldout_hashes:
            skipped_leakage += 1
            continue

        remapped_lines, dropped = remap_and_validate_label(lbl_path, id_remap)
        dropped_boxes += dropped
        if not remapped_lines:
            skipped_empty += 1
            continue

        for line in remapped_lines:
            cls_id = int(line.split()[0])
            class_counts[CANONICAL_CLASSES[cls_id]] += 1
        kept_samples.append((img_path, remapped_lines))

    if not kept_samples:
        raise RuntimeError(
            "No valid, non-empty, leakage-free samples remained after filtering."
        )

    rng = random.Random(seed)
    rng.shuffle(kept_samples)
    val_count = max(1, int(len(kept_samples) * val_ratio)) if len(kept_samples) > 1 else 0
    val_samples = kept_samples[:val_count]
    train_samples = kept_samples[val_count:] or kept_samples

    if output_dir.exists():
        shutil.rmtree(output_dir)

    for split_name, split_items in (("train", train_samples), ("val", val_samples)):
        img_out_dir = output_dir / split_name / "images"
        lbl_out_dir = output_dir / split_name / "labels"
        img_out_dir.mkdir(parents=True, exist_ok=True)
        lbl_out_dir.mkdir(parents=True, exist_ok=True)

        for idx, (src_img, lbl_lines) in enumerate(split_items):
            dst_stem = f"{src_img.stem}_{idx}"
            shutil.copy2(src_img, img_out_dir / f"{dst_stem}{src_img.suffix.lower()}")
            with open(lbl_out_dir / f"{dst_stem}.txt", "w", encoding="utf-8") as f:
                f.write("\n".join(lbl_lines) + "\n")

    dataset_yaml_path = output_dir / "dataset.yaml"
    dataset_yaml = {
        "path": str(output_dir.resolve()),
        "train": "train/images",
        "val": "val/images" if val_samples else "train/images",
        "nc": len(CANONICAL_CLASSES),
        "names": CANONICAL_CLASSES,
    }
    with open(dataset_yaml_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(dataset_yaml, f, sort_keys=False)

    manifest = {
        "source_name": source_name,
        "license": license_name,
        "source_dir": str(source_dir.resolve()),
        "heldout_test_dir": str(heldout_dir.resolve()),
        "heldout_test_images_checked": len(heldout_hashes),
        "leakage_samples_excluded": skipped_leakage,
        "empty_or_unmapped_samples_skipped": skipped_empty,
        "dropped_invalid_boxes": dropped_boxes,
        "train_images": len(train_samples),
        "val_images": len(val_samples),
        "class_instance_counts": class_counts,
        "dataset_yaml": str(dataset_yaml_path.resolve()),
    }
    manifest_path = output_dir / "manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    return dataset_yaml_path, manifest


def _read_remapped_labels(label_path: Path, id_remap: Dict[int, int]) -> Tuple[List[str], int]:
    if not label_path.exists():
        return [], 0
    return remap_and_validate_label(label_path, id_remap)


def _write_split(
    output_dir: Path,
    split_name: str,
    samples: List[Tuple[Path, List[str], str]],
) -> None:
    img_out_dir = output_dir / split_name / "images"
    lbl_out_dir = output_dir / split_name / "labels"
    img_out_dir.mkdir(parents=True, exist_ok=True)
    lbl_out_dir.mkdir(parents=True, exist_ok=True)
    for dst_stem, src_img, lbl_lines in samples:
        shutil.copy2(src_img, img_out_dir / f"{dst_stem}{src_img.suffix.lower()}")
        content = "\n".join(lbl_lines)
        with open(lbl_out_dir / f"{dst_stem}.txt", "w", encoding="utf-8") as f:
            f.write(content + "\n" if content else "")


def prepare_combined_dataset(
    output_dir: Path,
    external_source_dir: Path,
    duzce_source_dir: Path,
    heldout_dir: Path,
    license_name: str = "CC BY 4.0",
    val_ratio: float = 0.15,
    seed: int = 42,
    duzce_positive_repeat: int = 8,
    duzce_negative_repeat: int = 2,
    duzce_val_negatives: int = 8,
) -> Tuple[Path, Dict[str, object]]:
    """Build a train/val dataset from open-source images plus Düzce training frames.

    Held-out frames (``heldout_dir``) are excluded by stem and SHA-256 hash. Düzce
    positives are oversampled because only a handful exist outside the held-out set;
    Düzce empty negatives (sidewalk-free frames) are added to suppress false positives
    on wide street scenes.
    """
    if license_name not in ALLOWED_LICENSES:
        raise ValueError(
            f"Unsupported license '{license_name}'. Allowed: {sorted(ALLOWED_LICENSES)}"
        )
    ensure_no_path_overlap(external_source_dir, heldout_dir)
    ensure_no_path_overlap(duzce_source_dir, heldout_dir)

    heldout_stems, heldout_hashes = collect_heldout_signatures(heldout_dir / "images")

    external_names = load_source_class_names(external_source_dir)
    external_remap = build_class_id_remap(external_names)
    if not external_remap:
        raise ValueError(
            f"None of the source classes {external_names} match canonical classes {CANONICAL_CLASSES}"
        )
    duzce_remap = build_class_id_remap(load_source_class_names(duzce_source_dir))

    rng = random.Random(seed)
    class_counts = {name: 0 for name in CANONICAL_CLASSES}

    external_train: List[Tuple[Path, List[str]]] = []
    external_val: List[Tuple[Path, List[str]]] = []
    skipped_leakage = 0
    skipped_empty = 0
    dropped_boxes = 0

    external_pairs = discover_image_label_pairs(external_source_dir)
    if not external_pairs:
        raise RuntimeError(f"No paired image/label files found under {external_source_dir}")
    for img_path, lbl_path in external_pairs:
        if img_path.stem in heldout_stems or sha256_file(img_path) in heldout_hashes:
            skipped_leakage += 1
            continue
        lines, dropped = _read_remapped_labels(lbl_path, external_remap)
        dropped_boxes += dropped
        if not lines:
            skipped_empty += 1
            continue
        for line in lines:
            class_counts[CANONICAL_CLASSES[int(line.split()[0])]] += 1
        external_val.append((img_path, lines))
    rng.shuffle(external_val)
    val_count = max(1, int(len(external_val) * val_ratio)) if len(external_val) > 1 else 0
    external_train = external_val[val_count:]
    external_val = external_val[:val_count]

    duzce_positives: List[Tuple[Path, List[str]]] = []
    duzce_negatives: List[Tuple[Path, List[str]]] = []
    duzce_skipped_heldout = 0
    duzce_images_dir = duzce_source_dir / "images"
    if duzce_images_dir.is_dir():
        for img_path in sorted(duzce_images_dir.iterdir()):
            if not img_path.is_file() or img_path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            if img_path.stem in heldout_stems or sha256_file(img_path) in heldout_hashes:
                duzce_skipped_heldout += 1
                continue
            label_path = duzce_source_dir / "labels" / f"{img_path.stem}.txt"
            lines, dropped = _read_remapped_labels(label_path, duzce_remap)
            dropped_boxes += dropped
            if lines:
                duzce_positives.append((img_path, lines))
            else:
                duzce_negatives.append((img_path, []))

    rng.shuffle(duzce_negatives)
    val_neg_count = min(duzce_val_negatives, max(0, len(duzce_negatives) - 1))
    duzce_val_negatives_items = duzce_negatives[:val_neg_count]
    duzce_train_negatives = duzce_negatives[val_neg_count:]

    train_samples: List[Tuple[str, Path, List[str]]] = []
    val_samples: List[Tuple[str, Path, List[str]]] = []
    for idx, (img_path, lines) in enumerate(external_train):
        train_samples.append((f"ext_train_{idx:03d}_{img_path.stem}", img_path, lines))
    for idx, (img_path, lines) in enumerate(external_val):
        val_samples.append((f"ext_val_{idx:03d}_{img_path.stem}", img_path, lines))

    duzce_pos_boxes = 0
    for repeat_idx in range(max(1, duzce_positive_repeat)):
        for img_path, lines in duzce_positives:
            train_samples.append(
                (f"duzce_pos_r{repeat_idx}_{img_path.stem}", img_path, lines)
            )
            duzce_pos_boxes += len(lines)
    for idx, (img_path, _) in enumerate(duzce_train_negatives):
        for repeat_idx in range(max(1, duzce_negative_repeat)):
            train_samples.append(
                (f"duzce_neg_r{repeat_idx}_{idx:02d}_{img_path.stem}", img_path, [])
            )
    for idx, (img_path, _) in enumerate(duzce_val_negatives_items):
        val_samples.append((f"duzce_val_neg_{idx:02d}_{img_path.stem}", img_path, []))

    if not train_samples:
        raise RuntimeError("No training samples remained after filtering.")

    for _, _, lines in train_samples:
        for line in lines:
            class_counts[CANONICAL_CLASSES[int(line.split()[0])]] += 1

    if output_dir.exists():
        shutil.rmtree(output_dir)
    _write_split(output_dir, "train", train_samples)
    _write_split(output_dir, "val", val_samples)

    dataset_yaml_path = output_dir / "dataset.yaml"
    dataset_yaml = {
        "path": str(output_dir.resolve()),
        "train": "train/images",
        "val": "val/images" if val_samples else "train/images",
        "nc": len(CANONICAL_CLASSES),
        "names": CANONICAL_CLASSES,
    }
    with open(dataset_yaml_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(dataset_yaml, f, sort_keys=False)

    manifest = {
        "mode": "combined",
        "license": license_name,
        "external_source_dir": str(external_source_dir.resolve()),
        "duzce_source_dir": str(duzce_source_dir.resolve()),
        "heldout_test_dir": str(heldout_dir.resolve()),
        "heldout_test_images_checked": len(heldout_hashes),
        "leakage_samples_excluded": skipped_leakage,
        "duzce_heldout_images_excluded": duzce_skipped_heldout,
        "empty_external_samples_skipped": skipped_empty,
        "dropped_invalid_boxes": dropped_boxes,
        "duzce_positive_images": len(duzce_positives),
        "duzce_negative_images": len(duzce_negatives),
        "duzce_positive_repeat": duzce_positive_repeat,
        "duzce_negative_repeat": duzce_negative_repeat,
        "train_images": len(train_samples),
        "val_images": len(val_samples),
        "val_duzce_negatives": len(duzce_val_negatives_items),
        "class_instance_counts": class_counts,
        "duzce_positive_boxes_in_train": duzce_pos_boxes,
        "dataset_yaml": str(dataset_yaml_path.resolve()),
    }
    manifest_path = output_dir / "manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    return dataset_yaml_path, manifest


def register_yolo_safe_globals() -> None:
    """Allowlist Ultralytics/PyTorch modules for PyTorch 2.6 weights_only loading."""
    import torch
    import torch.nn as nn
    from ultralytics.nn.modules.block import C2f, DFL, SPPF, Bottleneck
    from ultralytics.nn.modules.conv import Concat, Conv
    from ultralytics.nn.modules.head import Detect
    from ultralytics.nn.tasks import DetectionModel
    from ultralytics.utils import IterableSimpleNamespace

    torch.serialization.add_safe_globals(
        [
            DetectionModel,
            Conv,
            Concat,
            Bottleneck,
            C2f,
            SPPF,
            DFL,
            Detect,
            nn.Sequential,
            nn.ModuleList,
            nn.BatchNorm2d,
            nn.Conv2d,
            nn.SiLU,
            nn.Upsample,
            nn.MaxPool2d,
            IterableSimpleNamespace,
        ]
    )


def run_finetune(
    dataset_yaml: Path,
    base_weights: str,
    epochs: int,
    imgsz: int,
    batch: int,
    project: str,
    name: str,
    patience: int = 100,
    close_mosaic: int = 10,
    lr0: float = 0.01,
    mosaic: float = 1.0,
    seed: int = 42,
    workers: int = 4,
    device: str = "cpu",
) -> None:
    """Fine-tune YOLOv8 on the prepared dataset (never on held-out test)."""
    os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
    register_yolo_safe_globals()
    from ultralytics import YOLO

    model = YOLO(base_weights)
    model.train(
        data=str(dataset_yaml),
        epochs=epochs,
        imgsz=imgsz,
        batch=batch,
        project=project,
        name=name,
        exist_ok=True,
        patience=patience,
        close_mosaic=close_mosaic,
        lr0=lr0,
        mosaic=mosaic,
        seed=seed,
        workers=workers,
        device=device,
        plots=False,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Prepare Project Sidewalk / Roboflow Universe training data (zero leakage "
            "with data/ground_truth_150) and optionally run YOLOv8 fine-tuning."
        )
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=Path("data/external_raw"),
        help="Directory containing open-source YOLO dataset (must NOT overlap data/ground_truth_150)",
    )
    parser.add_argument(
        "--roboflow-url",
        default=os.environ.get("ROBOFLOW_EXPORT_URL", ""),
        help="Optional Roboflow Universe YOLOv8 zip export URL to download into --source-dir",
    )
    parser.add_argument(
        "--source-name",
        default="Project Sidewalk / Roboflow Universe",
        help="Dataset attribution recorded in manifest.json",
    )
    parser.add_argument(
        "--license",
        default="CC BY-NC-SA 4.0",
        choices=sorted(ALLOWED_LICENSES),
        help="Dataset license (CC BY-NC-SA 4.0, CC BY 4.0, or MIT)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/external_finetune_yolo"),
        help="Prepared train/val output directory",
    )
    parser.add_argument(
        "--duzce-dir",
        type=Path,
        default=Path("data/ground_truth_150"),
        help="Düzce labelled frames folder (images/ + labels/); held-out frames are excluded automatically",
    )
    parser.add_argument(
        "--heldout-dir",
        type=Path,
        default=Path("data/heldout_eval"),
        help="Held-out evaluation directory strictly excluded from training/validation",
    )
    parser.add_argument(
        "--external-only",
        action="store_true",
        help="Prepare only the open-source dataset (old behaviour, no Düzce frames)",
    )
    parser.add_argument(
        "--duzce-positive-repeat",
        type=int,
        default=8,
        help="How many times each Düzce positive frame is repeated in training",
    )
    parser.add_argument(
        "--duzce-negative-repeat",
        type=int,
        default=2,
        help="How many times each Düzce empty negative frame is repeated in training",
    )
    parser.add_argument(
        "--duzce-val-negatives",
        type=int,
        default=8,
        help="How many Düzce empty negative frames go to validation",
    )
    parser.add_argument("--val-ratio", type=float, default=0.15, help="Validation split ratio")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for split")
    parser.add_argument(
        "--prepare-only",
        action="store_true",
        help="Only validate, deduplicate against held-out test set, and write dataset.yaml",
    )
    parser.add_argument("--model", default="yolov8n.pt", help="Base YOLOv8 weights")
    parser.add_argument("--epochs", type=int, default=50, help="Fine-tuning epochs")
    parser.add_argument("--imgsz", type=int, default=640, help="Training image size")
    parser.add_argument("--batch", type=int, default=16, help="Training batch size")
    parser.add_argument("--patience", type=int, default=100, help="Early stopping patience")
    parser.add_argument("--close-mosaic", type=int, default=10, help="Disable mosaic for last N epochs")
    parser.add_argument("--lr0", type=float, default=0.01, help="Initial learning rate")
    parser.add_argument("--mosaic", type=float, default=1.0, help="Mosaic augmentation probability")
    parser.add_argument("--workers", type=int, default=4, help="Data loader workers")
    parser.add_argument("--device", default="cpu", help="Ultralytics device (cpu or 0)")
    parser.add_argument(
        "--project",
        default="runs/train",
        help="Output project dir (runs/train/accessibility_finetune is the path the web app loads)",
    )
    parser.add_argument(
        "--name",
        default="accessibility_finetune",
        help="Run name under --project",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.roboflow_url:
        ensure_no_path_overlap(args.source_dir, args.heldout_dir)
        download_and_extract_zip(args.roboflow_url, args.source_dir)

    if not args.source_dir.exists():
        raise FileNotFoundError(
            f"Source dataset directory '{args.source_dir}' not found. "
            "Provide an extracted Project Sidewalk / Roboflow Universe YOLO dataset "
            "via --source-dir or pass --roboflow-url."
        )

    if args.external_only:
        dataset_yaml, manifest = prepare_finetune_dataset(
            source_dir=args.source_dir,
            output_dir=args.output_dir,
            heldout_dir=args.heldout_dir,
            source_name=args.source_name,
            license_name=args.license,
            val_ratio=args.val_ratio,
            seed=args.seed,
        )
    else:
        if not args.duzce_dir.exists():
            raise FileNotFoundError(f"Düzce dataset directory '{args.duzce_dir}' not found.")
        dataset_yaml, manifest = prepare_combined_dataset(
            output_dir=args.output_dir,
            external_source_dir=args.source_dir,
            duzce_source_dir=args.duzce_dir,
            heldout_dir=args.heldout_dir,
            license_name=args.license,
            val_ratio=args.val_ratio,
            seed=args.seed,
            duzce_positive_repeat=args.duzce_positive_repeat,
            duzce_negative_repeat=args.duzce_negative_repeat,
            duzce_val_negatives=args.duzce_val_negatives,
        )
    print(json.dumps(manifest, indent=2, ensure_ascii=False))

    if args.prepare_only:
        print(f"[OK] Dataset prepared without training: {dataset_yaml}")
        return

    run_finetune(
        dataset_yaml=dataset_yaml,
        base_weights=args.model,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        project=args.project,
        name=args.name,
        patience=args.patience,
        close_mosaic=args.close_mosaic,
        lr0=args.lr0,
        mosaic=args.mosaic,
        seed=args.seed,
        workers=args.workers,
        device=args.device,
    )


if __name__ == "__main__":
    main()
