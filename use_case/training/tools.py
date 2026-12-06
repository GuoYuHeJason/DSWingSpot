import json
import os
import shutil
import threading
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Callable, Optional

import cv2

from entity.bg_remover.engine import U2NetBGRemover
from entity.image_resizing.resizer import ImageResizer
from entity.shape_predictor.tools import find_contour, images_from_path
from use_case.detection.batch_helper import bg_removal_helper, image_resize_helper


def prepare_for_annotation(
    image_dir: str,
    output_dir: str,
    resizer: ImageResizer,
    bg_remover: U2NetBGRemover,
    on_progress: Optional[Callable[[str, int, int], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> dict:
    """Turn a folder of raw images into masks plus a box-only dlib XML.

    The exported images are produced with the same resizing and background
    removal used during detection, so landmarks drawn on them are in the
    coordinate system the shape predictor will see later.
    """
    if not os.path.isdir(image_dir):
        raise ValueError(f"The image folder was not found:\n{image_dir}")
    images = images_from_path(image_dir, full_path=True)
    if not images:
        raise ValueError(
            f"No supported images were found in:\n{image_dir}\n"
            "Supported formats: JPG, PNG, BMP, TIFF."
        )

    resized_dir = os.path.join(output_dir, "resized")
    masks_dir = os.path.join(output_dir, "images")
    os.makedirs(resized_dir, exist_ok=True)
    os.makedirs(masks_dir, exist_ok=True)

    total = len(images) * 2
    completed = 0
    entries: list[tuple[str, int, int, int, int]] = []
    skipped: list[tuple[str, str]] = []
    used_ids: set[str] = set()

    try:
        for image_path, filename in images:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("The export was cancelled.")
            image_id = os.path.splitext(filename)[0]
            if image_id in used_ids:
                # avoid one mask silently overwriting another with the same stem
                suffix = 2
                while f"{image_id}_{suffix}" in used_ids:
                    suffix += 1
                image_id = f"{image_id}_{suffix}"
            used_ids.add(image_id)
            completed += 1
            if on_progress:
                on_progress("Resize images", completed, total)
            try:
                resized_path, _ = image_resize_helper(resizer, image_path, image_id, resized_dir, format="png")
            except Exception as error:
                skipped.append((filename, f"Could not resize: {error}"))
                completed += 1
                continue

            completed += 1
            if on_progress:
                on_progress("Remove backgrounds", completed, total)
            try:
                mask_path, _ = bg_removal_helper(bg_remover, resized_path, image_id, masks_dir, format="png")
            except Exception as error:
                skipped.append((filename, f"Background removal failed: {error}"))
                continue

            mask = cv2.imread(mask_path)
            contour = find_contour(mask)
            if contour is None:
                skipped.append((filename, "No wing contour was found; the mask may be empty."))
                continue
            x, y, width, height = cv2.boundingRect(contour)
            if width <= 0 or height <= 0:
                skipped.append((filename, "The detected wing box is empty."))
                continue
            entries.append((mask_path, x, y, width, height))
    finally:
        shutil.rmtree(resized_dir, ignore_errors=True)

    if not entries:
        raise ValueError(
            "None of the images produced a usable wing mask, so there is nothing to annotate.\n"
            "Check that the scale bar template and the background removal model are correct."
        )

    xml_path = _write_annotation_template(output_dir, entries)
    _write_json(
        os.path.join(output_dir, "preprocess_settings.json"),
        {
            "source_image_dir": os.path.abspath(image_dir),
            "exported_images": len(entries),
            "skipped": [{"image": name, "reason": reason} for name, reason in skipped],
            "note": "These images were resized and background-removed exactly as during detection.",
        },
    )
    return {
        "output_dir": output_dir,
        "images_dir": masks_dir,
        "xml_path": xml_path,
        "count": len(entries),
        "skipped": skipped,
    }


def _write_annotation_template(output_dir: str, entries: list[tuple[str, int, int, int, int]]) -> str:
    xml_path = os.path.join(output_dir, "annotation_template.xml")
    if _xml_has_parts(xml_path):
        # Never overwrite a template the user has already annotated.
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        xml_path = os.path.join(output_dir, f"annotation_template_{stamp}.xml")

    root = ET.Element("dataset")
    ET.SubElement(root, "name").text = "wing_landmarks"
    ET.SubElement(
        root,
        "comment",
    ).text = (
        "Add landmarks named 0, 1, 2, ... inside each box, then save this file. "
        "Every image must have the same number of parts."
    )
    images = ET.SubElement(root, "images")
    for path, x, y, width, height in entries:
        image = ET.SubElement(images, "image", {"file": os.path.abspath(path).replace("\\", "/")})
        ET.SubElement(
            image,
            "box",
            {"top": str(y), "left": str(x), "width": str(width), "height": str(height)},
        )

    tree = ET.ElementTree(root)
    if hasattr(ET, "indent"):
        ET.indent(tree, space="  ")
    tree.write(xml_path, encoding="utf-8", xml_declaration=True)
    return xml_path


def _xml_has_parts(path: str) -> bool:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return False
    return root.find(".//part") is not None


def _write_json(path: str, payload: dict) -> None:
    with open(path, "w", encoding="utf-8") as file:
        json.dump(payload, file, indent=2, ensure_ascii=False)
