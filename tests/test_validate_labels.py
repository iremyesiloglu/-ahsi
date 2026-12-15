import importlib.util
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = PROJECT_ROOT / "scripts" / "validate_labels.py"
SPEC = importlib.util.spec_from_file_location("validate_labels", MODULE_PATH)
validate_labels = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validate_labels)


def test_validate_valid_label(tmp_path):
    label = tmp_path / "image.txt"
    label.write_text("0 0.5 0.5 0.2 0.2\n")
    assert validate_labels.validate_label_file(label) == (True, "ok")


def test_validate_rejects_invalid_class(tmp_path):
    label = tmp_path / "image.txt"
    label.write_text("9 0.5 0.5 0.2 0.2\n")
    assert validate_labels.validate_label_file(label)[0] is False


def test_validate_rejects_empty_file(tmp_path):
    label = tmp_path / "image.txt"
    label.write_text("")
    assert validate_labels.validate_label_file(label) == (True, "valid empty negative label")
