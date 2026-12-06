import os
import traceback
from dataclasses import asdict, dataclass
from typing import Any

import dlib

# Every image is annotated with the same landmark indices the detection stage
# uses later (landmark1 / landmark2 in the parameter page).


@dataclass
class TrainingOptions:
    cascade_depth: int = 15
    tree_depth: int = 4
    num_trees_per_cascade_level: int = 500
    nu: float = 0.1
    oversampling_amount: int = 20
    feature_pool_size: int = 400
    regularization: float = 0.1
    num_threads: int = 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def dlib_version() -> str:
    return str(getattr(dlib, "__version__", "unknown"))


def safe_model_name(name: str) -> str:
    """Turn user input into a file name that is safe on every platform."""
    cleaned = os.path.basename((name or "").strip())
    if cleaned.lower().endswith(".dat"):
        cleaned = cleaned[:-4]
    for character in '<>:"/\\|?*':
        cleaned = cleaned.replace(character, "_")
    cleaned = cleaned.strip(" .")
    return cleaned or "wing_predictor"


def build_dlib_options(values: dict[str, Any]):
    options = dlib.shape_predictor_training_options()
    options.cascade_depth = int(values["cascade_depth"])
    options.tree_depth = int(values["tree_depth"])
    options.num_trees_per_cascade_level = int(values["num_trees_per_cascade_level"])
    options.nu = float(values["nu"])
    options.oversampling_amount = int(values["oversampling_amount"])
    options.feature_pool_size = int(values["feature_pool_size"])
    options.num_threads = int(values["num_threads"])
    options.be_verbose = False
    # The C++ member "lambda" is exposed under different names depending on the
    # dlib build, and "lambda" is a reserved word in Python.
    for attribute in ("lambda_param", "lambda_", "lambda"):
        if hasattr(options, attribute):
            setattr(options, attribute, float(values["regularization"]))
            break
    return options


def train_model(train_xml: str, model_path: str, options: TrainingOptions) -> None:
    """Train a shape predictor synchronously. Used by the child process and by tests."""
    if not os.path.isfile(train_xml):
        raise FileNotFoundError(f"The training XML was not found:\n{train_xml}")
    dlib.train_shape_predictor(train_xml, model_path, build_dlib_options(options.to_dict()))


def evaluate_model(model_path: str, xml_path: str) -> float:
    # dlib expects the dataset first and the predictor second.
    return float(dlib.test_shape_predictor(xml_path, model_path))


def run_training_process(job: dict, events) -> None:
    """Entry point of the training child process.

    Kept at module level so it can be pickled by the spawn start method.
    """
    try:
        options = TrainingOptions(**job["options"])
        train_model(job["train_xml"], job["partial_model_path"], options)
        result = {
            "train_error": evaluate_model(job["partial_model_path"], job["train_xml"]),
            "test_error": None,
        }
        if job.get("test_xml"):
            result["test_error"] = evaluate_model(job["partial_model_path"], job["test_xml"])
        events.put(("done", result))
    except BaseException:
        try:
            if os.path.isfile(job["partial_model_path"]):
                os.remove(job["partial_model_path"])
        except OSError:
            pass
        events.put(("error", traceback.format_exc()))
    finally:
        try:
            events.close()
            events.join_thread()
        except (OSError, ValueError):
            pass


def explain_training_error(text: str) -> str:
    """Turn common dlib failures into something the user can act on."""
    lower = text.lower()
    hints = []
    if "unable to open file" in lower or "can't open file" in lower or "cannot open" in lower:
        hints.append(
            "dlib could not open one of the image files listed in the XML. Check that each "
            '<image file="..."> path exists and points at the preprocessed images, not the raw photos.'
        )
    if "landmark" in lower or "part" in lower:
        hints.append(
            "Every image must contain the same number of landmark parts, named 0, 1, 2, ... "
            "with no gaps or duplicates."
        )
    if "xml" in lower and ("parse" in lower or "expected" in lower or "parse_error" in lower):
        hints.append(
            "The training XML could not be parsed. Re-export it from your annotation tool and "
            "make sure the image paths are valid."
        )
    if "no such file" in lower or "filenotfound" in lower:
        hints.append("A file used for training is missing. Check the XML paths and the output folder.")
    if not hints:
        hints.append(
            "dlib could not finish training. The full dlib output is shown below and usually "
            "names the image or landmark that caused the problem."
        )
    return "\n".join(hints) + "\n\n--- dlib output ---\n" + text.strip()
