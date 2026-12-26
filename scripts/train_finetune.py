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
) -> None:
    """Fine-tune YOLOv8 on the prepared open-source dataset (never on held-out test)."""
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
        "--heldout-dir",
        type=Path,
        default=Path("data/ground_truth_150"),
        help="Held-out evaluation directory strictly excluded from training/validation",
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

    dataset_yaml, manifest = prepare_finetune_dataset(
        source_dir=args.source_dir,
        output_dir=args.output_dir,
        heldout_dir=args.heldout_dir,
        source_name=args.source_name,
        license_name=args.license,
        val_ratio=args.val_ratio,
        seed=args.seed,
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
    )


if __name__ == "__main__":
    main()
