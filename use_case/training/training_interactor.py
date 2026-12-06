import json
import multiprocessing
import os
import queue
import threading
import traceback
from datetime import datetime
from typing import Any, Optional

from entity.shape_predictor.trainer import (
    dlib_version,
    explain_training_error,
    run_training_process,
    safe_model_name,
)
from entity.shape_predictor.training_dataset import TrainingDataset, load_training_dataset
from use_case.training.training_input_boundary import TrainingInputBoundary
from use_case.training.training_input_data import TrainingInputData
from use_case.training.training_output_boundary import TrainingOutputBoundary
from use_case.training.training_output_data import TrainingOutputData

STAGE_CHECK = "Check dataset"
STAGE_PREPARE = "Write training files"
STAGE_TRAIN = "Train model"
STAGE_SAVE = "Save model"
STAGES = [STAGE_CHECK, STAGE_PREPARE, STAGE_TRAIN, STAGE_SAVE]


class TrainingInteractor(TrainingInputBoundary):
    def __init__(self, output_boundary: TrainingOutputBoundary):
        self._output = output_boundary
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def execute(self, input_data: TrainingInputData) -> None:
        self._cancel_event.clear()
        partial_model_path: Optional[str] = None
        try:
            self._output.prepare_progress_view(STAGE_CHECK, 0, 1)
            dataset = load_training_dataset(input_data.xml_path, input_data.image_root)
            self._output.prepare_progress_view(STAGE_CHECK, 1, 1)

            if dataset.part_count < 2 or dataset.usable_count < 2:
                self._output.prepare_fail_view(self._dataset_message(dataset))
                return

            output_dir = os.path.abspath(input_data.output_dir)
            os.makedirs(output_dir, exist_ok=True)
            split_dir = os.path.join(output_dir, "training_split")
            os.makedirs(split_dir, exist_ok=True)

            model_name = safe_model_name(input_data.model_name)
            model_path = os.path.join(output_dir, model_name + ".dat")
            if os.path.exists(model_path) and not input_data.overwrite:
                self._output.prepare_fail_view(
                    f'A model named "{model_name}.dat" already exists in:\n{output_dir}\n\n'
                    "Choose a different model name, or confirm that the existing file may be replaced."
                )
                return

            self._output.prepare_progress_view(STAGE_PREPARE, 0, 2)
            train_frame, test_frame = dataset.split(input_data.train_fraction, input_data.split_seed)
            if train_frame.empty:
                self._output.prepare_fail_view(
                    "The training split is empty. Reduce the test fraction or add more annotated images."
                )
                return

            train_xml = os.path.join(split_dir, "train.xml")
            test_xml = os.path.join(split_dir, "test.xml")
            comment = (
                "Written by DSwingSpot for shape predictor training. "
                "Image paths point at the images used for annotation."
            )
            dataset.write_xml(train_frame, train_xml, comment)
            self._output.prepare_progress_view(STAGE_PREPARE, 1, 2)

            if test_frame.empty:
                test_xml = None
            else:
                dataset.write_xml(test_frame, test_xml, comment)
            self._output.prepare_progress_view(STAGE_PREPARE, 2, 2)

            partial_model_path = model_path + ".partial"
            job = {
                "train_xml": train_xml,
                "test_xml": test_xml,
                "partial_model_path": partial_model_path,
                "options": input_data.options.to_dict(),
            }

            self._output.prepare_progress_view(STAGE_TRAIN, 0, 0)
            status, payload, error = _run_child_process(job, self._cancel_event)

            if status == "cancelled":
                self._remove_file(partial_model_path)
                self._output.prepare_success_view(
                    TrainingOutputData(
                        model_path="",
                        metadata_path="",
                        output_dir=output_dir,
                        part_count=dataset.part_count,
                        train_images=len(train_frame),
                        test_images=len(test_frame),
                        excluded_images=dataset.excluded_count,
                        train_error=None,
                        test_error=None,
                        cancelled=True,
                    )
                )
                return

            if status == "error":
                self._remove_file(partial_model_path)
                self._output.prepare_fail_view(explain_training_error(error or "Training failed without an error message."))
                return

            self._output.prepare_progress_view(STAGE_SAVE, 0, 1)
            os.replace(partial_model_path, model_path)

            metadata_path = os.path.splitext(model_path)[0] + ".json"
            metadata = self._build_metadata(input_data, dataset, model_name, train_frame, test_frame, payload, model_path)
            _write_json(metadata_path, metadata)
            _write_json(
                os.path.join(output_dir, "training_settings.json"),
                {
                    **metadata,
                    "model_path": model_path,
                    "issues": [
                        {"level": issue.level, "file": issue.file, "message": issue.message}
                        for issue in dataset.issues
                    ],
                },
            )
            self._output.prepare_progress_view(STAGE_SAVE, 1, 1)

            self._output.prepare_success_view(
                TrainingOutputData(
                    model_path=model_path,
                    metadata_path=metadata_path,
                    output_dir=output_dir,
                    part_count=dataset.part_count,
                    train_images=len(train_frame),
                    test_images=len(test_frame),
                    excluded_images=dataset.excluded_count,
                    train_error=payload.get("train_error"),
                    test_error=payload.get("test_error"),
                )
            )
        except Exception:
            if partial_model_path:
                self._remove_file(partial_model_path)
            self._output.prepare_fail_view(
                "The training run could not be completed.\n\n" + traceback.format_exc()
            )

    def _build_metadata(
        self,
        input_data: TrainingInputData,
        dataset: TrainingDataset,
        model_name: str,
        train_frame,
        test_frame,
        payload: dict[str, Any],
        model_path: str,
    ) -> dict[str, Any]:
        return {
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "dlib_version": dlib_version(),
            "model": os.path.basename(model_path),
            "model_name": model_name,
            "source_xml": os.path.abspath(input_data.xml_path),
            "image_root": (
                os.path.abspath(input_data.image_root)
                if input_data.image_root
                else os.path.dirname(os.path.abspath(input_data.xml_path))
            ),
            "part_count": dataset.part_count,
            "usable_images": dataset.usable_count,
            "excluded_images": dataset.excluded_count,
            "train_images": len(train_frame),
            "test_images": len(test_frame),
            "train_fraction": input_data.train_fraction,
            "split_seed": input_data.split_seed,
            "options": input_data.options.to_dict(),
            "train_error": payload.get("train_error"),
            "test_error": payload.get("test_error"),
        }

    def _dataset_message(self, dataset: TrainingDataset) -> str:
        lines = [
            "The dataset cannot be used for training yet.",
            "",
            f"Images in the XML: {dataset.image_count}",
            f"Usable images: {dataset.usable_count}",
            f"Landmarks per image: {dataset.part_count}",
        ]
        if dataset.part_count < 2:
            lines.append("")
            lines.append("At least two numbered landmarks (parts 0 and 1) are required.")
        if dataset.errors:
            lines.append("")
            lines.append("Problems found:")
            for issue in dataset.errors[:15]:
                lines.append(f"- {issue.format()}")
            remaining = len(dataset.errors) - 15
            if remaining > 0:
                lines.append(f"- ...and {remaining} more problem(s).")
        if dataset.usable_count < 2:
            lines.append("")
            lines.append("At least two usable images are required to train a model.")
        return "\n".join(lines)

    @staticmethod
    def _remove_file(path: str) -> None:
        try:
            if path and os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass


def _run_child_process(job: dict, cancel_event: threading.Event) -> tuple[str, Optional[dict], Optional[str]]:
    """Run dlib training in a child process so the GUI stays responsive and cancel works."""
    context = multiprocessing.get_context("spawn")
    events = context.Queue()
    process = context.Process(target=run_training_process, args=(job, events), daemon=True)
    process.start()

    payload = None
    error = None
    while True:
        if cancel_event.is_set():
            process.terminate()
            process.join(5)
            if process.is_alive():
                process.kill()
                process.join()
            return "cancelled", None, None
        try:
            kind, data = events.get(timeout=0.2)
        except queue.Empty:
            if not process.is_alive():
                break
            continue
        if kind == "done":
            payload = data
        else:
            error = data
        break

    process.join(10)
    if process.is_alive():
        process.kill()
        process.join()
        return "error", None, f"The training process did not exit (exit code {process.exitcode})."

    if error is not None:
        return "error", None, error
    if payload is None:
        return (
            "error",
            None,
            f"The training process exited without a result (exit code {process.exitcode}). "
            "This usually means dlib crashed while reading an image or the training data.",
        )
    return "done", payload, None


def _write_json(path: str, payload: dict) -> None:
    with open(path, "w", encoding="utf-8") as file:
        json.dump(payload, file, indent=2, ensure_ascii=False)
