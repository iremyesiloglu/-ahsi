import importlib.util
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = PROJECT_ROOT / "scripts" / "export_detections.py"
SPEC = importlib.util.spec_from_file_location("export_detections", MODULE_PATH)
export_detections = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(export_detections)


def test_exported_results_shape():
    records = export_detections.export_ground_truth()

    assert len(records) == 147
    for record in records:
        assert "image" in record
        assert "status" in record
        assert isinstance(record["detections"], list)
        for detection in record["detections"]:
            assert detection["class_id"] in export_detections.CLASS_NAMES
            assert len(detection["bbox"]) == 4
