import xml.etree.ElementTree as ET
from pathlib import Path

import cv2
import dlib
import numpy as np
import pytest

from entity.shape_predictor.trainer import (
    TrainingOptions,
    build_dlib_options,
    explain_training_error,
    run_training_process,
    safe_model_name,
)


def test_options_round_trip_through_dict():
    options = TrainingOptions(cascade_depth=5, regularization=0.25)

    rebuilt = TrainingOptions(**options.to_dict())

    assert rebuilt == options


def test_build_dlib_options_applies_values():
    values = TrainingOptions(cascade_depth=3, tree_depth=2, num_trees_per_cascade_level=20).to_dict()

    options = build_dlib_options(values)

    assert isinstance(options, dlib.shape_predictor_training_options)
    assert options.cascade_depth == 3
    assert options.tree_depth == 2
    assert options.num_trees_per_cascade_level == 20
    assert options.be_verbose is False
    regularization = None
    for attribute in ("lambda_param", "lambda_", "lambda"):
        if hasattr(options, attribute):
            regularization = getattr(options, attribute)
            break
    assert regularization == pytest.approx(0.1)


def test_safe_model_name_removes_extension_and_separators():
    assert safe_model_name("") == "wing_predictor"
    assert safe_model_name("predictor.dat") == "predictor"
    assert safe_model_name("my:model?.dat") == "my_model_"
    assert "/" not in safe_model_name("folder/model")


def test_explain_training_error_mentions_images_and_keeps_details():
    message = explain_training_error("Unable to open file: missing.png")

    assert "image files listed in the XML" in message
    assert "Unable to open file: missing.png" in message


def test_explain_training_error_has_a_fallback():
    message = explain_training_error("something unexpected")

    assert "full dlib output" in message
    assert "something unexpected" in message


class _FakeQueue:
    def __init__(self):
        self.messages = []

    def put(self, item):
        self.messages.append(item)

    def close(self):
        pass

    def join_thread(self):
        pass


def _tiny_dataset(folder: Path, count: int = 5) -> str:
    images = ET.Element("images")
    for index in range(count):
        image_path = folder / f"wing_{index}.png"
        image = np.full((120, 160, 3), 255, dtype=np.uint8)
        cv2.circle(image, (80, 60), 30, (0, 0, 0), -1)
        cv2.imwrite(str(image_path), image)
        element = ET.SubElement(images, "image", {"file": str(image_path).replace("\\", "/")})
        box = ET.SubElement(element, "box", {"top": "30", "left": "50", "width": "60", "height": "60"})
        ET.SubElement(box, "part", {"name": "0", "x": "55", "y": "60"})
        ET.SubElement(box, "part", {"name": "1", "x": "105", "y": "60"})
    root = ET.Element("dataset")
    root.append(images)
    xml_path = folder / "dataset.xml"
    ET.ElementTree(root).write(xml_path, encoding="utf-8", xml_declaration=True)
    return str(xml_path)


def test_run_training_process_trains_and_evaluates_a_model(tmp_path):
    xml_path = _tiny_dataset(tmp_path)
    partial_path = tmp_path / "tiny.dat.partial"
    options = TrainingOptions(
        cascade_depth=1,
        tree_depth=1,
        num_trees_per_cascade_level=4,
        oversampling_amount=1,
        feature_pool_size=4,
    )
    events = _FakeQueue()

    run_training_process(
        {
            "train_xml": xml_path,
            "test_xml": xml_path,
            "partial_model_path": str(partial_path),
            "options": options.to_dict(),
        },
        events,
    )

    kind, payload = events.messages[0]
    assert kind == "done"
    assert payload["train_error"] >= 0
    assert payload["test_error"] >= 0
    assert partial_path.is_file()


def test_run_training_process_reports_a_missing_training_file(tmp_path):
    events = _FakeQueue()

    run_training_process(
        {
            "train_xml": str(tmp_path / "missing.xml"),
            "test_xml": None,
            "partial_model_path": str(tmp_path / "m.dat.partial"),
            "options": TrainingOptions().to_dict(),
        },
        events,
    )

    kind, payload = events.messages[0]
    assert kind == "error"
    assert "not found" in payload
