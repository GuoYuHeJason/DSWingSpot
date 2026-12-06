import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Optional

import pandas as pd

from entity.shape_predictor.dlib_xml import (
    dlib_xml_to_pandas,
    pandas_split_for_dlib,
    pandas_to_dlib_xml,
)

_PART_COLUMN = re.compile(r'^[XY](\d+)$')
_BOX_TOLERANCE = 2


@dataclass
class DatasetIssue:
    """One problem found while checking a dlib dataset."""
    level: str  # "error" or "warning"
    file: str
    message: str

    def format(self) -> str:
        name = os.path.basename(self.file) if self.file else "dataset"
        return f"{name}: {self.message}"


@dataclass
class TrainingDataset:
    """A validated dlib dataset, ready to be split and written back out."""
    df: pd.DataFrame
    part_count: int
    landmark_cols: list[tuple[str, str]]
    issues: list[DatasetIssue] = field(default_factory=list)
    image_count: int = 0

    @property
    def usable_count(self) -> int:
        return len(self.df)

    @property
    def excluded_count(self) -> int:
        return max(0, self.image_count - len(self.df))

    @property
    def errors(self) -> list[DatasetIssue]:
        return [issue for issue in self.issues if issue.level == "error"]

    @property
    def warnings(self) -> list[DatasetIssue]:
        return [issue for issue in self.issues if issue.level == "warning"]

    def split(self, train_fraction: float, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
        return pandas_split_for_dlib(self.df, train_fraction, seed)

    def write_xml(self, frame: pd.DataFrame, out_file: str, comment: str) -> None:
        if frame.empty:
            raise ValueError("The split is empty, so there is nothing to write.")
        # pandas_to_dlib_xml expects plain box column names; the dataset uses box_*.
        rows = frame.rename(
            columns={"box_top": "top", "box_left": "left", "box_width": "width", "box_height": "height"}
        )
        pandas_to_dlib_xml(
            name_element_text=os.path.splitext(os.path.basename(out_file))[0],
            comment_element_text=comment,
            df=rows,
            out_file=out_file,
            landmark_cols=self.landmark_cols,
            file_col="file",
        )
        written = _count_images(out_file)
        if written != len(frame):
            raise ValueError(
                f"Wrote {written} images to {os.path.basename(out_file)} but expected {len(frame)}. "
                "Check that every row has a box and all landmark columns filled."
            )


def load_training_dataset(xml_path: Optional[str], image_root: Optional[str] = None) -> TrainingDataset:
    """Read a dlib XML dataset and check it can be used for training.

    Bad images are reported and excluded instead of aborting, so the user can
    still train on the rest of the dataset.
    """
    issues: list[DatasetIssue] = []

    def empty(message: str) -> TrainingDataset:
        issues.append(DatasetIssue("error", xml_path or "", message))
        return TrainingDataset(pd.DataFrame(), 0, [], issues, 0)

    if not xml_path:
        return empty("No dataset XML was chosen. Choose the .xml file exported by your annotation tool.")
    if not os.path.isfile(xml_path):
        return empty(f"The dataset XML was not found:\n{xml_path}")

    try:
        entries = _scan_structure(xml_path)
    except ET.ParseError as error:
        return empty(f"The dataset XML is not valid XML ({error}). Re-export it from your annotation tool.")

    if not entries:
        return empty(
            "The XML contains no images. A dlib dataset needs an <images> section "
            "with at least one <image> element."
        )
    for entry in entries:
        if entry["bad_part"] is not None:
            name = os.path.basename(entry["file"]) if entry["file"] else "an image"
            return empty(
                f"A landmark part on {name} has no x/y coordinate. Every <part> needs both values, "
                "for example <part name=\"0\" x=\"120\" y=\"90\"/>."
            )

    try:
        frame = dlib_xml_to_pandas(xml_path, default_landmarks=0)
    except Exception as error:
        return empty(f"The XML could not be read as a dlib dataset ({error}).")

    if frame.empty:
        return empty("The XML contains no images.")

    landmark_indices = set()
    for column in frame.columns:
        match = _PART_COLUMN.match(str(column))
        if match:
            landmark_indices.add(int(match.group(1)))
    part_count = max(landmark_indices) + 1 if landmark_indices else 0
    landmark_cols = [(f"X{i}", f"Y{i}") for i in range(part_count)]

    if part_count < 2:
        if part_count == 0:
            message = (
                "No numbered landmarks were found. Name the parts 0, 1, 2, ... "
                "(imglab writes them this way) and make sure each image has at least two parts."
            )
        else:
            message = (
                "Only one landmark part was found. Add at least a second landmark and name the "
                "parts 0 and 1 (then 2, 3, ... for any further landmarks)."
            )
        issues.append(DatasetIssue("error", xml_path, message))
        return TrainingDataset(frame.iloc[0:0], part_count, landmark_cols, issues, len(entries))

    occurrences: dict[str, int] = {}
    for entry in entries:
        occurrences[entry["file"]] = occurrences.get(entry["file"], 0) + 1

    reasons: dict[str, list[str]] = {}

    def reject(raw_file: str, message: str) -> None:
        reasons.setdefault(raw_file, []).append(message)

    for entry in entries:
        raw_file = entry["file"]
        if not raw_file:
            reject(raw_file, "The <image> element has no file attribute.")
            continue
        if occurrences.get(raw_file, 0) > 1:
            reject(raw_file, "This file appears more than once in the XML.")
        if entry["box_count"] == 0:
            reject(raw_file, "No <box> element. Each image must have exactly one box around the wing.")
        elif entry["box_count"] > 1:
            reject(raw_file, f"{entry['box_count']} <box> elements found; exactly one box per image is supported.")
        else:
            names = entry["part_names"][0]
            expected_for_image = {str(i) for i in range(len(names))}
            if len(set(names)) != len(names) or set(names) != expected_for_image:
                reject(
                    raw_file,
                    "Landmark parts must be named 0, 1, 2, ... with no gaps or duplicates.",
                )
            elif len(names) != part_count:
                reject(
                    raw_file,
                    f"{len(names)} landmarks found but {part_count} are expected. "
                    "Every image must have the same number of parts.",
                )

    kept_rows: list[dict] = []
    for _, row in frame.iterrows():
        raw_file = str(row["file"])
        if raw_file in reasons:
            for message in reasons[raw_file]:
                issues.append(DatasetIssue("error", raw_file, message))
            continue

        top = float(row["box_top"])
        left = float(row["box_left"])
        width = float(row["box_width"])
        height = float(row["box_height"])
        if width <= 0 or height <= 0:
            issues.append(
                DatasetIssue("error", raw_file, "The box has zero width or height. Draw a box around the whole wing.")
            )
            continue

        missing = []
        for i in range(part_count):
            x = row.get(f"X{i}")
            y = row.get(f"Y{i}")
            if x is None or y is None or pd.isna(x) or pd.isna(y):
                missing.append(str(i))
        if missing:
            issues.append(
                DatasetIssue(
                    "error",
                    raw_file,
                    f"Missing landmark(s): {', '.join(missing)}. All {part_count} landmarks are required on every image.",
                )
            )
            continue

        resolved = _resolve_image_path(raw_file, image_root, xml_path)
        if not os.path.isfile(resolved):
            issues.append(
                DatasetIssue(
                    "error",
                    raw_file,
                    f"Image file not found:\n{resolved}\nPoint the image folder at the folder that contains your images.",
                )
            )
            continue

        outside = []
        for i in range(part_count):
            x = float(row[f"X{i}"])
            y = float(row[f"Y{i}"])
            if (
                x < left - _BOX_TOLERANCE
                or x > left + width + _BOX_TOLERANCE
                or y < top - _BOX_TOLERANCE
                or y > top + height + _BOX_TOLERANCE
            ):
                outside.append(str(i))
        if outside:
            issues.append(
                DatasetIssue(
                    "warning",
                    raw_file,
                    f"Landmark(s) {', '.join(outside)} lie outside the box. "
                    "Check that the box covers the whole wing.",
                )
            )

        record = row.to_dict()
        record["file"] = resolved
        record["id"] = os.path.splitext(os.path.basename(resolved))[0]
        kept_rows.append(record)

    clean = pd.DataFrame(kept_rows, columns=list(frame.columns))

    if not clean.empty:
        duplicate_ids = clean.loc[clean["id"].duplicated(), "id"].unique().tolist()
        if duplicate_ids:
            preview = ", ".join(str(name) for name in duplicate_ids[:5])
            issues.append(
                DatasetIssue(
                    "warning",
                    "",
                    f"Several images share the same file name stem ({preview}). "
                    "Keep file names unique so results stay unambiguous.",
                )
            )

    usable = len(clean)
    if usable == 0:
        issues.append(DatasetIssue("error", xml_path, "No usable images are left after checking the dataset."))
    elif usable < 10:
        issues.append(
            DatasetIssue(
                "warning",
                "",
                f"Only {usable} usable image(s). 10-20 annotated images is a good starting point; "
                "more images make the model more reliable.",
            )
        )

    return TrainingDataset(
        df=clean.reset_index(drop=True),
        part_count=part_count,
        landmark_cols=landmark_cols,
        issues=issues,
        image_count=len(entries),
    )


def _scan_structure(xml_path: str) -> list[dict]:
    root = ET.parse(xml_path).getroot()
    entries = []
    for image in root.findall("images/image"):
        boxes = image.findall("box")
        entries.append(
            {
                "file": image.attrib.get("file", ""),
                "box_count": len(boxes),
                "part_names": [[part.attrib.get("name", "") for part in box.findall("part")] for box in boxes],
                "bad_part": next(
                    (
                        part.attrib.get("name", "?")
                        for box in boxes
                        for part in box.findall("part")
                        if "x" not in part.attrib or "y" not in part.attrib
                    ),
                    None,
                ),
            }
        )
    return entries


def _count_images(xml_path: str) -> int:
    return len(ET.parse(xml_path).getroot().findall("images/image"))


def _resolve_image_path(raw_file: str, image_root: Optional[str], xml_path: str) -> str:
    candidate = os.path.expanduser(raw_file)
    if os.path.isabs(candidate):
        return os.path.normpath(candidate)
    base = image_root or os.path.dirname(os.path.abspath(xml_path))
    if os.sep != "\\":
        candidate = candidate.replace("\\", os.sep)
    return os.path.normpath(os.path.join(base, candidate))
