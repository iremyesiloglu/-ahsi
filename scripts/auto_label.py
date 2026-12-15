import argparse
import json
import os
from pathlib import Path

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def create_negative_labels(image_dir: Path, label_dir: Path) -> int:
    """Create an empty YOLO label for images that contain no target objects."""
    label_dir.mkdir(parents=True, exist_ok=True)
    created = 0
    for image_path in sorted(image_dir.iterdir()):
        if image_path.is_file() and image_path.suffix.lower() in IMAGE_EXTENSIONS:
            label_path = label_dir / f"{image_path.stem}.txt"
            if not label_path.exists():
                label_path.touch()
                created += 1
    return created


def auto_label_images(image_dir: Path, label_dir: Path, model_path: Path, confidence: float):
    """Create pseudo-YOLO labels while preserving every existing held-out label."""
    if not model_path.exists():
        raise FileNotFoundError(f"Model weights not found: {model_path}")

    os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
    from PIL import Image
    from ultralytics import YOLO

    label_dir.mkdir(parents=True, exist_ok=True)
    model = YOLO(str(model_path))
    created = 0
    skipped = 0
    preserved_stems = []
    boxes_by_class = {0: 0, 1: 0, 2: 0, 3: 0}
    pseudo_stems = []
    project_root = label_dir.parent.parent.parent
    report_path = project_root / "results" / "pseudo_label_report.json"
    prior_report = {}
    if report_path.exists():
        prior_report = json.loads(report_path.read_text(encoding="utf-8"))
    prior_heldout_stems = set(prior_report.get("heldout_stems", []))

    for image_path in sorted(image_dir.iterdir()):
        if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue

        label_path = label_dir / f"{image_path.stem}.txt"
        if label_path.exists():
            skipped += 1
            if prior_heldout_stems:
                if image_path.stem in prior_heldout_stems:
                    preserved_stems.append(image_path.stem)
            else:
                preserved_stems.append(image_path.stem)
            continue

        with Image.open(image_path) as image:
            width, height = image.size

        results = model.predict(source=str(image_path), conf=confidence, verbose=False)
        lines = []
        if results:
            names = results[0].names
            for box in results[0].boxes:
                class_id = int(box.cls.item())
                if class_id not in boxes_by_class:
                    continue
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                cx = ((x1 + x2) / 2) / width
                cy = ((y1 + y2) / 2) / height
                bw = (x2 - x1) / width
                bh = (y2 - y1) / height
                if not all(0.0 <= value <= 1.0 for value in (cx, cy, bw, bh)):
                    continue
                lines.append(f"{class_id} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
                boxes_by_class[class_id] += 1

        label_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        pseudo_stems.append(image_path.stem)
        created += 1

    return {
        "model": str(model_path),
        "confidence": confidence,
        "created": created,
        "preserved_existing_labels": skipped,
        "heldout_stems": preserved_stems,
        "pseudo_stems": pseudo_stems or prior_report.get("pseudo_stems", []),
        "preserved_stems": preserved_stems,
        "boxes_by_class": boxes_by_class,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Auto-label unlabeled city images with the fine-tuned model.")
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--model", type=Path)
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent
    image_dir = project_root / "data" / "ground_truth_150" / "images"
    label_dir = project_root / "data" / "ground_truth_150" / "labels"
    model_path = args.model or project_root / "runs" / "train" / "accessibility_finetune" / "weights" / "best.pt"
    if not model_path.is_absolute():
        model_path = project_root / model_path

    report = auto_label_images(image_dir, label_dir, model_path, args.confidence)
    report_path = project_root / "results" / "pseudo_label_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))