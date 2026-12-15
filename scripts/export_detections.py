import json
from pathlib import Path

from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parent.parent
IMAGE_DIR = PROJECT_ROOT / "data" / "ground_truth_150" / "images"
LABEL_DIR = PROJECT_ROOT / "data" / "ground_truth_150" / "labels"
OUTPUT_PATH = PROJECT_ROOT / "results" / "detections.json"
PSEUDO_LABEL_REPORT = PROJECT_ROOT / "results" / "pseudo_label_report.json"

CLASS_NAMES = {
    0: "curb_ramp",
    1: "missing_ramp",
    2: "obstacle",
    3: "surface_problem",
}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def export_ground_truth():
    records = []
    report_stems = set()
    if PSEUDO_LABEL_REPORT.exists():
        report = json.loads(PSEUDO_LABEL_REPORT.read_text(encoding="utf-8"))
        report_stems = set(report.get("heldout_stems", report.get("preserved_stems", [])))
    for image_path in sorted(IMAGE_DIR.iterdir()):
        if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue

        with Image.open(image_path) as image:
            width, height = image.size

        detections = []
        label_path = LABEL_DIR / f"{image_path.stem}.txt"
        if label_path.exists():
            for index, raw_line in enumerate(label_path.read_text(encoding="utf-8").splitlines()):
                parts = raw_line.strip().split()
                if len(parts) != 5:
                    continue
                class_id = int(parts[0])
                x_center, y_center, box_width, box_height = map(float, parts[1:])
                if class_id not in CLASS_NAMES:
                    continue
                detections.append({
                    "id": f"{image_path.stem}-{index}",
                    "class_id": class_id,
                    "class_name": CLASS_NAMES[class_id],
                    "confidence": 1.0 if image_path.stem in report_stems else 0.25,
                    "source": "ground_truth" if image_path.stem in report_stems else "pseudo_label",
                    "bbox": [
                        (x_center - box_width / 2) * width,
                        (y_center - box_height / 2) * height,
                        (x_center + box_width / 2) * width,
                        (y_center + box_height / 2) * height,
                    ],
                })

        records.append({
            "image": str(image_path.relative_to(PROJECT_ROOT).as_posix()),
            "city": "Sakarya" if image_path.stem.startswith("sakarya_") else "Düzce",
            "status": "Beklemede",
            "detections": detections,
        })

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    return records


if __name__ == "__main__":
    records = export_ground_truth()
    print(f"Exported {len(records)} image records to {OUTPUT_PATH}")
