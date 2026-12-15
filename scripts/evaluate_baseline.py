import os
import json
import argparse
import yaml

try:
    from ultralytics import YOLO
    ULTRALYTICS_AVAILABLE = True
except Exception:
    ULTRALYTICS_AVAILABLE = False

def load_yolo_model():
    """Load the trained YOLOv8 model if available, otherwise fall back to the pretrained yolov8n.pt.
    Handles PyTorch 2.6 strict loading by allowing safe globals.
    """
    # Path to the model produced by the latest training run
    trained_path = os.path.abspath('runs/train/accessibility_finetune/weights/best.pt')
    if os.path.exists(trained_path):
        try:
            os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
            model = YOLO(trained_path)
            return model
        except Exception as e:
            print(f"Failed to load trained model: {e}. Falling back to pretrained yolov8n.pt")
    # Fallback to pretrained model bundled with ultralytics
    if ULTRALYTICS_AVAILABLE:
        import torch
        import torch.nn as nn
        from ultralytics.nn.tasks import DetectionModel
        from ultralytics.nn.modules.conv import Conv, Concat
        from ultralytics.nn.modules.block import Bottleneck, C2f, SPPF, DFL
        from ultralytics.nn.modules.head import Detect
        torch.serialization.add_safe_globals([
            DetectionModel, Conv, Concat, Bottleneck, C2f, SPPF, DFL, Detect,
            nn.Sequential, nn.ModuleList, nn.BatchNorm2d, nn.Conv2d,
            nn.SiLU, nn.Upsample, nn.MaxPool2d,
        ])
        return YOLO('yolov8n.pt')
    else:
        import torch
        model_path = 'yolov5n.pt'
        if not os.path.exists(model_path):
            torch.hub.download_url_to_file(
                'https://github.com/ultralytics/yolov5/releases/download/v7.0/yolov5n.pt',
                model_path
            )
        return torch.hub.load('ultralytics/yolov5', 'custom', path=model_path, force_reload=False)

def build_dataset_yaml(images_dir, labels_dir, yaml_path):
    """Create a minimal YOLO‑compatible dataset yaml file for validation.
    The `val` key points to the image directory; labels are expected in a sibling `labels` folder.
    """
    dataset = {
        'path': os.path.abspath(images_dir),
        'train': '',  # not used for validation
        'val': os.path.abspath(images_dir),
        'test': '',
        'names': [
            'curb_ramp',
            'missing_ramp',
            'obstacle',
            'surface_problem'
        ]
    }
    # Ultralytics expects the label files to be located alongside images in a folder named `labels`
    # which is exactly what our structure provides.
    with open(yaml_path, 'w') as f:
        yaml.safe_dump(dataset, f)
    return yaml_path

def run_evaluation(model, dataset_yaml, output_path):
    """Run validation and write selected metrics to a JSON file.
    Supports both ultralytics YOLO (v8) and YOLOv5 via torch hub.
    """
    if ULTRALYTICS_AVAILABLE:
        # ultralytics' val returns a DetMetrics object exposing results_dict
        results = model.val(data=dataset_yaml, imgsz=640, batch=8, save_json=False, verbose=True)
        metrics = getattr(results, 'results_dict', None)
        if not isinstance(metrics, dict):
            metrics = results.results if hasattr(results, 'results') else results
        if isinstance(metrics, dict):
            precision = metrics.get('metrics/precision(B)', metrics.get('metrics/precision'))
            recall = metrics.get('metrics/recall(B)', metrics.get('metrics/recall'))
            map_05 = metrics.get('metrics/mAP50(B)', metrics.get('metrics/mAP_0.5'))
            map_0595 = metrics.get('metrics/mAP50-95(B)', metrics.get('metrics/mAP_0.5:0.95'))
        else:
            # Older versions may store in attributes directly
            precision = getattr(metrics, 'precision', None)
            recall = getattr(metrics, 'recall', None)
            map_05 = getattr(metrics, 'map50', None)
            map_0595 = getattr(metrics, 'map', None)

        per_class = {}
        target_names = ['curb_ramp', 'missing_ramp', 'obstacle', 'surface_problem']
        ap_indices = list(getattr(results, 'ap_class_index', []))
        for cls_id, cls_name in enumerate(target_names):
            if cls_id in ap_indices:
                pos = ap_indices.index(cls_id)
                p_c, r_c, ap50_c, ap_c = results.class_result(pos)
                per_class[cls_name] = {
                    'class_id': cls_id,
                    'precision': float(p_c),
                    'recall': float(r_c),
                    'mAP@0.5': float(ap50_c),
                    'mAP@0.5:0.95': float(ap_c),
                }
            else:
                per_class[cls_name] = {
                    'class_id': cls_id,
                    'precision': 0.0,
                    'recall': 0.0,
                    'mAP@0.5': 0.0,
                    'mAP@0.5:0.95': 0.0,
                }
    else:
        # YOLOv5 model has a .val() method returning a dict with `metrics` key
        results = model.val(data=dataset_yaml, imgsz=640, batch=8, verbose=False)
        metrics = results.get('metrics', {}) if isinstance(results, dict) else {}
        precision = metrics.get('precision')
        recall = metrics.get('recall')
        map_05 = metrics.get('mAP_0.5')
        map_0595 = metrics.get('mAP_0.5:0.95')
        per_class = {}

    report = {
        'precision': float(precision) if precision is not None else None,
        'recall': float(recall) if recall is not None else None,
        'mAP@0.5': float(map_05) if map_05 is not None else None,
        'mAP@0.5:0.95': float(map_0595) if map_0595 is not None else None,
        'per_class': per_class,
    }
    # Ensure output directory exists
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, 'w') as f:
        json.dump(report, f, indent=2)
    print(f'Baseline metrics written to {output_path}')

def main():
    parser = argparse.ArgumentParser(description='Run baseline YOLO evaluation on the 150‑image test set')
    parser.add_argument('--images', default='data/ground_truth_150/images', help='Directory with test images')
    parser.add_argument('--labels', default='data/ground_truth_150/labels', help='Directory with YOLO .txt label files')
    parser.add_argument('--output', default='results/baseline_metrics.json', help='Path for the metrics JSON output')
    args = parser.parse_args()

    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tmp_yaml = os.path.join(project_root, 'data', 'ground_truth_150', 'tmp_dataset.yaml')
    build_dataset_yaml(args.images, args.labels, tmp_yaml)
    model = load_yolo_model()
    run_evaluation(model, tmp_yaml, args.output)

if __name__ == '__main__':
    main()

