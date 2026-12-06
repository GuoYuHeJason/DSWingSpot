import xml.etree.ElementTree as ET

import cv2
import numpy as np

from entity.shape_predictor.dlib_xml import dlib_xml_to_pandas
from entity.shape_predictor.training_dataset import load_training_dataset


def _make_image(folder, name, size=(200, 150)):
    path = folder / f"{name}.png"
    image = np.full((size[1], size[0], 3), 255, dtype=np.uint8)
    cv2.imwrite(str(path), image)
    return path


def _write_xml(path, entries):
    """entries: list of (file, box or None, parts dict or None)."""
    root = ET.Element("dataset")
    ET.SubElement(root, "name").text = "test"
    images = ET.SubElement(root, "images")
    for file, box, parts in entries:
        image = ET.SubElement(images, "image", {"file": file})
        if box is None:
            continue
        top, left, width, height = box
        box_element = ET.SubElement(
            image,
            "box",
            {"top": str(top), "left": str(left), "width": str(width), "height": str(height)},
        )
        for name, (x, y) in (parts or {}).items():
            ET.SubElement(box_element, "part", {"name": str(name), "x": str(x), "y": str(y)})
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    return str(path)


BOX = (10, 10, 120, 100)
PARTS = {"0": (20, 20), "1": (100, 90)}


def _dataset(tmp_path, count=3):
    entries = []
    for index in range(count):
        image = _make_image(tmp_path, f"wing_{index}")
        entries.append((str(image).replace("\\", "/"), BOX, dict(PARTS)))
    return _write_xml(tmp_path / "dataset.xml", entries)


def test_valid_dataset_is_usable(tmp_path):
    dataset = load_training_dataset(_dataset(tmp_path))

    assert dataset.usable_count == 3
    assert dataset.part_count == 2
    assert dataset.excluded_count == 0
    assert dataset.errors == []


def test_missing_image_is_reported_and_excluded(tmp_path):
    _make_image(tmp_path, "wing_0")
    _make_image(tmp_path, "wing_1")
    missing = str(tmp_path / "missing.png").replace("\\", "/")
    xml = _write_xml(
        tmp_path / "dataset.xml",
        [
            (str(tmp_path / "wing_0.png").replace("\\", "/"), BOX, dict(PARTS)),
            (missing, BOX, dict(PARTS)),
        ],
    )

    dataset = load_training_dataset(xml)

    assert dataset.usable_count == 1
    assert dataset.excluded_count == 1
    assert any("not found" in issue.message for issue in dataset.errors)


def test_no_box_is_an_error(tmp_path):
    good = _make_image(tmp_path, "wing_0")
    no_box = _make_image(tmp_path, "wing_1")
    xml = _write_xml(
        tmp_path / "dataset.xml",
        [
            (str(good).replace("\\", "/"), BOX, dict(PARTS)),
            (str(no_box).replace("\\", "/"), None, None),
        ],
    )

    dataset = load_training_dataset(xml)

    assert dataset.usable_count == 1
    assert any("No <box> element" in issue.message for issue in dataset.errors)


def test_parts_must_be_numbered_from_zero(tmp_path):
    image = _make_image(tmp_path, "wing_0")
    xml = _write_xml(
        tmp_path / "dataset.xml",
        [(str(image).replace("\\", "/"), BOX, {"1": (20, 20), "2": (90, 80)})],
    )

    dataset = load_training_dataset(xml)

    assert dataset.usable_count == 0
    assert any("named 0, 1, 2" in issue.message for issue in dataset.errors)


def test_inconsistent_part_counts_are_rejected(tmp_path):
    first = _make_image(tmp_path, "wing_0")
    second = _make_image(tmp_path, "wing_1")
    xml = _write_xml(
        tmp_path / "dataset.xml",
        [
            (str(first).replace("\\", "/"), BOX, {"0": (20, 20), "1": (90, 80)}),
            (str(second).replace("\\", "/"), BOX, {"0": (20, 20), "1": (90, 80), "2": (60, 60)}),
        ],
    )

    dataset = load_training_dataset(xml)

    assert dataset.part_count == 3
    assert dataset.usable_count == 1
    assert any("same number of parts" in issue.message for issue in dataset.errors)


def test_zero_size_box_is_rejected(tmp_path):
    image = _make_image(tmp_path, "wing_0")
    xml = _write_xml(
        tmp_path / "dataset.xml",
        [(str(image).replace("\\", "/"), (10, 10, 0, 80), dict(PARTS))],
    )

    dataset = load_training_dataset(xml)

    assert dataset.usable_count == 0
    assert any("zero width or height" in issue.message for issue in dataset.errors)


def test_few_images_produce_a_starting_point_warning(tmp_path):
    dataset = load_training_dataset(_dataset(tmp_path, count=3))

    assert any("10-20" in issue.message for issue in dataset.warnings)


def test_less_than_two_landmarks_is_an_error(tmp_path):
    image = _make_image(tmp_path, "wing_0")
    xml = _write_xml(
        tmp_path / "dataset.xml",
        [(str(image).replace("\\", "/"), BOX, {"0": (20, 20)})],
    )

    dataset = load_training_dataset(xml)

    assert dataset.part_count == 1
    assert dataset.usable_count == 0
    assert any("Only one landmark part" in issue.message for issue in dataset.errors)


def test_invalid_xml_reports_parse_error(tmp_path):
    xml = tmp_path / "broken.xml"
    xml.write_text("<dataset><images>", encoding="utf-8")

    dataset = load_training_dataset(str(xml))

    assert dataset.usable_count == 0
    assert "not valid XML" in dataset.errors[0].message


def test_part_without_coordinates_reports_a_hint(tmp_path):
    image = _make_image(tmp_path, "wing_0")
    root = ET.Element("dataset")
    images = ET.SubElement(root, "images")
    element = ET.SubElement(images, "image", {"file": str(image).replace("\\", "/")})
    box = ET.SubElement(element, "box", {"top": "10", "left": "10", "width": "120", "height": "100"})
    ET.SubElement(box, "part", {"name": "0", "x": "20", "y": "20"})
    ET.SubElement(box, "part", {"name": "1", "x": "100"})
    xml_path = tmp_path / "dataset.xml"
    ET.ElementTree(root).write(xml_path, encoding="utf-8", xml_declaration=True)

    dataset = load_training_dataset(str(xml_path))

    assert dataset.usable_count == 0
    assert "has no x/y coordinate" in dataset.errors[0].message


def test_split_and_write_round_trip(tmp_path):
    dataset = load_training_dataset(_dataset(tmp_path, count=5))
    train, test = dataset.split(0.6, seed=42)

    assert len(train) == 3
    assert len(test) == 2

    train_xml = tmp_path / "train.xml"
    test_xml = tmp_path / "test.xml"
    dataset.write_xml(train, str(train_xml), "training split")
    dataset.write_xml(test, str(test_xml), "test split")

    written = dlib_xml_to_pandas(str(train_xml))
    assert len(written) == 3
    for _, row in written.iterrows():
        assert row["box_top"] == BOX[0]
        assert row["box_left"] == BOX[1]
        assert row["box_width"] == BOX[2]
        assert row["box_height"] == BOX[3]
        assert row["X0"] == PARTS["0"][0]
        assert row["Y1"] == PARTS["1"][1]
