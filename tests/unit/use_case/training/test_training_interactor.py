import json
import xml.etree.ElementTree as ET
from pathlib import Path

import cv2
import numpy as np

import use_case.training.training_interactor as interactor_module
from entity.shape_predictor.trainer import TrainingOptions
from use_case.training.training_input_data import TrainingInputData
from use_case.training.training_interactor import TrainingInteractor

BOX = {"top": 10, "left": 10, "width": 120, "height": 100}
PARTS = {"0": (20, 20), "1": (100, 90)}


class RecordingBoundary:
    def __init__(self):
        self.progress = []
        self.success = None
        self.failure = None

    def prepare_progress_view(self, stage, completed, total):
        self.progress.append((stage, completed, total))

    def prepare_success_view(self, output_data):
        self.success = output_data

    def prepare_fail_view(self, message):
        self.failure = message


def _dataset_xml(folder, count=4):
    root = ET.Element("dataset")
    ET.SubElement(root, "name").text = "test"
    images = ET.SubElement(root, "images")
    for index in range(count):
        image_path = folder / f"wing_{index}.png"
        cv2.imwrite(str(image_path), np.full((150, 200, 3), 255, dtype=np.uint8))
        image = ET.SubElement(images, "image", {"file": str(image_path).replace("\\", "/")})
        box = ET.SubElement(image, "box", {key: str(value) for key, value in BOX.items()})
        for name, (x, y) in PARTS.items():
            ET.SubElement(box, "part", {"name": name, "x": str(x), "y": str(y)})
    xml_path = folder / "dataset.xml"
    ET.ElementTree(root).write(xml_path, encoding="utf-8", xml_declaration=True)
    return str(xml_path)


def _input_data(xml_path, output_dir, **overrides):
    values = dict(
        xml_path=xml_path,
        image_root="",
        output_dir=str(output_dir),
        model_name="test_model",
        train_fraction=0.75,
        split_seed=1,
        options=TrainingOptions(cascade_depth=3),
    )
    values.update(overrides)
    return TrainingInputData(**values)


def _fake_child(job, cancel_event):
    Path(job["partial_model_path"]).write_bytes(b"trained-model")
    return "done", {"train_error": 0.5, "test_error": 0.75}, None


def test_execute_writes_model_metadata_and_splits(tmp_path, monkeypatch):
    xml_path = _dataset_xml(tmp_path)
    output_dir = tmp_path / "models"
    boundary = RecordingBoundary()
    monkeypatch.setattr(interactor_module, "_run_child_process", _fake_child)

    TrainingInteractor(boundary).execute(_input_data(xml_path, output_dir))

    assert boundary.failure is None
    output = boundary.success
    assert output is not None and output.cancelled is False
    assert Path(output.model_path).read_bytes() == b"trained-model"
    assert output.train_images == 3
    assert output.test_images == 1
    assert output.train_error == 0.5
    assert output.test_error == 0.75

    metadata = json.loads(Path(output.metadata_path).read_text(encoding="utf-8"))
    assert metadata["part_count"] == 2
    assert metadata["train_images"] == 3
    assert metadata["test_images"] == 1

    split_dir = output_dir / "training_split"
    assert (split_dir / "train.xml").is_file()
    assert (split_dir / "test.xml").is_file()
    assert (output_dir / "training_settings.json").is_file()


def test_execute_refuses_to_overwrite_an_existing_model(tmp_path, monkeypatch):
    xml_path = _dataset_xml(tmp_path)
    output_dir = tmp_path / "models"
    output_dir.mkdir()
    existing = output_dir / "test_model.dat"
    existing.write_bytes(b"older-model")
    boundary = RecordingBoundary()
    monkeypatch.setattr(interactor_module, "_run_child_process", _fake_child)

    TrainingInteractor(boundary).execute(_input_data(xml_path, output_dir))

    assert boundary.success is None
    assert "already exists" in boundary.failure
    assert existing.read_bytes() == b"older-model"


def test_execute_replaces_model_when_overwrite_is_allowed(tmp_path, monkeypatch):
    xml_path = _dataset_xml(tmp_path)
    output_dir = tmp_path / "models"
    output_dir.mkdir()
    existing = output_dir / "test_model.dat"
    existing.write_bytes(b"older-model")
    boundary = RecordingBoundary()
    monkeypatch.setattr(interactor_module, "_run_child_process", _fake_child)

    TrainingInteractor(boundary).execute(_input_data(xml_path, output_dir, overwrite=True))

    assert boundary.failure is None
    assert existing.read_bytes() == b"trained-model"


def test_execute_reports_an_unusable_dataset(tmp_path, monkeypatch):
    xml_path = _dataset_xml(tmp_path, count=1)
    boundary = RecordingBoundary()
    monkeypatch.setattr(interactor_module, "_run_child_process", _fake_child)

    TrainingInteractor(boundary).execute(_input_data(xml_path, tmp_path / "models"))

    assert boundary.success is None
    assert "cannot be used" in boundary.failure
    assert "At least two usable images" in boundary.failure


def test_execute_reports_a_missing_xml(tmp_path):
    boundary = RecordingBoundary()

    TrainingInteractor(boundary).execute(_input_data(str(tmp_path / "missing.xml"), tmp_path / "models"))

    assert boundary.success is None
    assert "was not found" in boundary.failure


def test_cancelled_training_does_not_leave_a_model(tmp_path, monkeypatch):
    xml_path = _dataset_xml(tmp_path)
    output_dir = tmp_path / "models"

    def cancelled_child(job, cancel_event):
        Path(job["partial_model_path"]).write_bytes(b"partial")
        return "cancelled", None, None

    boundary = RecordingBoundary()
    monkeypatch.setattr(interactor_module, "_run_child_process", cancelled_child)

    TrainingInteractor(boundary).execute(_input_data(xml_path, output_dir))

    assert boundary.failure is None
    assert boundary.success is not None and boundary.success.cancelled is True
    assert not (output_dir / "test_model.dat").exists()
    assert not (output_dir / "test_model.dat.partial").exists()


def test_training_error_is_explained(tmp_path, monkeypatch):
    xml_path = _dataset_xml(tmp_path)

    def failing_child(job, cancel_event):
        return "error", None, "Unable to open file: broken.png"

    boundary = RecordingBoundary()
    monkeypatch.setattr(interactor_module, "_run_child_process", failing_child)

    TrainingInteractor(boundary).execute(_input_data(xml_path, tmp_path / "models"))

    assert boundary.success is None
    assert "image files listed in the XML" in boundary.failure
    assert "Unable to open file: broken.png" in boundary.failure
