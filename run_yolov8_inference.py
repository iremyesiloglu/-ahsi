# run_yolov8_inference.py
"""Run YOLOv8 inference on the downloaded Düzce images and print raw detections.

The script:
1. Loads the pretrained YOLOv8 model (default `yolov8m.pt`).
2. Iterates over all ``.jpg`` files in ``data/raw_images``.
3. Runs inference and prints each image's detections (class, confidence, and bbox coordinates)
   to the console.
4. Optionally you can replace the model path with a custom checkpoint.
"""

import os
from pathlib import Path
from ultralytics import YOLO

# Load model – you can change to a custom weight file if desired
model = YOLO("yolov8m.pt")

raw_dir = Path(__file__).parent / "data" / "raw_images"
if not raw_dir.exists():
    raise RuntimeError(f"Raw images directory not found: {raw_dir}")

print("[*] Running YOLOv8 inference on downloaded images …")
for img_path in raw_dir.glob("*.jpg"):
    # Perform inference – results is a list with one element per image
    results = model(str(img_path))
    # `results[0]` holds detections for this image
    det = results[0]
    if not det.boxes:
        print(f"[!] No detections in {img_path.name}")
        continue
    print(f"[+] {img_path.name} detections:")
    for box in det.boxes:
        cls_id = int(box.cls)
        conf = float(box.conf)
        # bbox format: (x1, y1, x2, y2)
        x1, y1, x2, y2 = box.xyxy[0].tolist()
        class_name = det.names.get(cls_id, "unknown")
        print(f"    - {class_name} (id={cls_id}) confidence={conf:.2f} bbox=[{x1:.0f},{y1:.0f},{x2:.0f},{y2:.0f}]")

print("[✓] Inference completed.")
