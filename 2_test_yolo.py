import os
import cv2
import torch
import torchvision
from pathlib import Path

# Helper to map COCO class IDs to names (optional, limited list)
COCO_INSTANCE_CATEGORY_NAMES = [
    '__background__', 'person', 'bicycle', 'car', 'motorcycle', 'airplane', 'bus',
    'train', 'truck', 'boat', 'traffic light', 'fire hydrant', 'stop sign',
    'parking meter', 'bench', 'bird', 'cat', 'dog', 'horse', 'sheep', 'cow',
    'elephant', 'bear', 'zebra', 'giraffe', 'backpack', 'umbrella', 'handbag',
    'tie', 'suitcase', 'frisbee', 'skis', 'snowboard', 'sports ball', 'kite',
    'baseball bat', 'baseball glove', 'skateboard', 'surfboard', 'tennis racket',
    'bottle', 'wine glass', 'cup', 'fork', 'knife', 'spoon', 'bowl', 'banana',
    'apple', 'sandwich', 'orange', 'broccoli', 'carrot', 'hot dog', 'pizza',
    'donut', 'cake', 'chair', 'couch', 'potted plant', 'bed', 'dining table',
    'toilet', 'tv', 'laptop', 'mouse', 'remote', 'keyboard', 'cell phone',
    'microwave', 'oven', 'toaster', 'sink', 'refrigerator', 'book', 'clock',
    'vase', 'scissors', 'teddy bear', 'hair drier', 'toothbrush']

def load_model():
    """Load a pretrained Faster R-CNN model (CPU)."""
    model = torchvision.models.detection.fasterrcnn_resnet50_fpn(pretrained=True)
    model.eval()
    return model

def run_accessibility_detection():
    model = load_model()
    image_dir = "data/raw_images"
    output_dir = "data/test_results"
    os.makedirs(output_dir, exist_ok=True)

    if not os.path.isdir(image_dir) or not os.listdir(image_dir):
        print("[!] No images found in 'data/raw_images'. Run the fetch script first.")
        return

    print("[*] Running inference on images with Faster R-CNN (CPU)...")
    for file_name in os.listdir(image_dir):
        if not file_name.lower().endswith('.jpg'):
            continue
        img_path = os.path.join(image_dir, file_name)
        img = cv2.imread(img_path)
        if img is None:
            print(f"[!] Could not read {file_name}, skipping.")
            continue
        # Convert BGR to RGB and to tensor
        img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        img_tensor = torchvision.transforms.functional.to_tensor(img_rgb)
        with torch.no_grad():
            outputs = model([img_tensor])[0]
        # Threshold confidence
        scores = outputs['scores'].numpy()
        keep_idx = scores >= 0.25
        boxes = outputs['boxes'][keep_idx].numpy()
        labels = outputs['labels'][keep_idx].numpy()
        # Draw boxes
        for box, label in zip(boxes, labels):
            x1, y1, x2, y2 = map(int, box)
            class_name = COCO_INSTANCE_CATEGORY_NAMES[label]
            cv2.rectangle(img, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(img, class_name, (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX,
                        0.5, (0, 255, 0), 1)
        out_path = os.path.join(output_dir, f"detected_{file_name}")
        cv2.imwrite(out_path, img)
        print(f"[✓] Processed {file_name}, saved to {out_path} ({{len(boxes)}} detections)")
    print(f"[✓] Inference finished. Results are in '{output_dir}'.")

if __name__ == "__main__":
    run_accessibility_detection()
