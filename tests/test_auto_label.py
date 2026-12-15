import importlib.util
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = PROJECT_ROOT / "scripts" / "auto_label.py"
SPEC = importlib.util.spec_from_file_location("auto_label", MODULE_PATH)
auto_label = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(auto_label)


def test_create_negative_labels(tmp_path):
    images = tmp_path / "images"
    labels = tmp_path / "labels"
    images.mkdir()
    (images / "a.jpg").touch()
    (images / "b.png").touch()
    (images / "ignored.txt").touch()

    created = auto_label.create_negative_labels(images, labels)

    assert created == 2
    assert (labels / "a.txt").exists()
    assert (labels / "b.txt").read_text() == ""
    assert not (labels / "ignored.txt").exists()


def test_create_negative_labels_does_not_overwrite(tmp_path):
    images = tmp_path / "images"
    labels = tmp_path / "labels"
    images.mkdir()
    labels.mkdir()
    (images / "a.jpg").touch()
    (labels / "a.txt").write_text("0 0.5 0.5 0.2 0.2\n")

    created = auto_label.create_negative_labels(images, labels)

    assert created == 0
    assert (labels / "a.txt").read_text().startswith("0 ")
