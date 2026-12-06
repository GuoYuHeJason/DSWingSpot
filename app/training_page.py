import json
import os
from datetime import datetime
from typing import Callable, Optional

from PyQt5 import QtCore, QtGui, QtWidgets

from app.parameters import ParameterSpec
from app.resources import trained_models_dir
from app.training_parameters import TRAINING_GROUPS, default_training_values
from app.training_worker import PrepareWorker, TrainingWorker
from app.widgets import Card, PathField, StageList, StatusLabel, page_header
from entity.shape_predictor.trainer import TrainingOptions, safe_model_name
from entity.shape_predictor.training_dataset import TrainingDataset, load_training_dataset
from use_case.training.training_input_data import TrainingInputData
from use_case.training.training_interactor import STAGES
from use_case.training.training_output_data import TrainingOutputData


class TrainingPage(QtWidgets.QWidget):
    """Import a dlib XML dataset, train a shape predictor and register the result."""

    busyChanged = QtCore.pyqtSignal(bool)
    modelTrained = QtCore.pyqtSignal(str, bool)

    def __init__(self, signals=None, settings: Optional[QtCore.QSettings] = None, parent=None):
        super().__init__(parent)
        self._signals = signals
        self._settings = settings
        self._controller = None
        self._worker: Optional[TrainingWorker] = None
        self._prepare_worker: Optional[PrepareWorker] = None
        self._dataset: Optional[TrainingDataset] = None
        self._dataset_key: Optional[tuple[str, str]] = None
        self._training_busy = False
        self._prepare_busy = False
        self._last_output_dir = ""
        self._last_export_dir = ""
        self._started_at = 0.0
        self._current_stage = ""
        self._setup_errors: list[str] = []
        self._prepare_context: Callable[[], dict] = lambda: {}
        self._detection_busy: Callable[[], bool] = lambda: False
        self._option_specs: dict[str, ParameterSpec] = {}
        self._option_widgets: dict[str, QtWidgets.QWidget] = {}
        self._advanced_containers: list[QtWidgets.QWidget] = []
        self._input_cards: list[QtWidgets.QWidget] = []

        self._build()
        self._connect()
        self._restore_settings()
        self._validate()

    # ------------------------------------------------------------------ setup

    def set_controller(self, controller) -> None:
        self._controller = controller

    def set_prepare_context(self, provider: Callable[[], dict]) -> None:
        self._prepare_context = provider

    def set_detection_busy(self, provider: Callable[[], bool]) -> None:
        self._detection_busy = provider

    def _build(self) -> None:
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        body_widget = QtWidgets.QWidget()
        body = QtWidgets.QVBoxLayout(body_widget)
        body.setContentsMargins(32, 26, 32, 20)
        body.setSpacing(16)

        body.addWidget(page_header("Train shape predictor"))
        intro = QtWidgets.QLabel(
            "Annotate prepared images in a dlib-compatible tool such as imglab, then train a new "
            "shape predictor here. The XML must point at the resized, background-removed images "
            "used by detection — not at the raw photos — otherwise the model learns the wrong appearance."
        )
        intro.setObjectName("hint")
        intro.setWordWrap(True)
        body.addWidget(intro)

        body.addWidget(self._build_dataset_card())
        body.addWidget(self._build_split_card())
        body.addWidget(self._build_options_card())
        body.addWidget(self._build_output_card())
        body.addWidget(self._build_prepare_card())
        body.addWidget(self._build_run_card())
        body.addStretch(1)

        scroll.setWidget(body_widget)
        outer.addWidget(scroll)

    def _build_dataset_card(self) -> QtWidgets.QWidget:
        card = Card(
            "1. Dataset",
            "A dlib XML file produced by your annotation tool, plus the images it references.",
        )
        self.xml_field = PathField(
            "Dataset XML",
            select_directory=False,
            file_filter="dlib dataset (*.xml);;All files (*)",
            placeholder="dataset.xml",
            tooltip="The XML file that lists every image and the landmark positions you annotated.\n"
                    "Parts must be named 0, 1, 2, ... and every image must have the same number of parts.",
        )
        self.image_root_field = PathField(
            "Image folder",
            select_directory=True,
            placeholder="Defaults to the folder that contains the XML",
            tooltip="Only needed when the XML stores relative image paths. The folder must contain the "
                    "preprocessed images used for annotation.",
        )
        card.body.addWidget(self.xml_field)
        card.body.addWidget(self.image_root_field)

        row = QtWidgets.QHBoxLayout()
        self.check_button = QtWidgets.QPushButton("Check dataset")
        row.addWidget(self.check_button)
        row.addStretch(1)
        self.dataset_status = StatusLabel()
        row.addWidget(self.dataset_status)
        card.body.addLayout(row)

        self.dataset_issues = QtWidgets.QPlainTextEdit()
        self.dataset_issues.setReadOnly(True)
        self.dataset_issues.setMaximumHeight(150)
        self.dataset_issues.setVisible(False)
        self.dataset_issues.setObjectName("log")
        card.body.addWidget(self.dataset_issues)

        self._input_cards.append(card)
        return card

    def _build_split_card(self) -> QtWidgets.QWidget:
        card = Card("2. Train / test split", "A held-out subset gives an honest error estimate.")
        form = QtWidgets.QFormLayout()
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(8)
        self.train_fraction = QtWidgets.QDoubleSpinBox()
        self.train_fraction.setDecimals(2)
        self.train_fraction.setRange(0.50, 0.99)
        self.train_fraction.setSingleStep(0.05)
        self.train_fraction.setValue(0.80)
        self.train_fraction.setToolTip(
            "Fraction of images used for training. The rest is used only to measure the error."
        )
        self.split_seed = QtWidgets.QSpinBox()
        self.split_seed.setRange(0, 2_147_483_647)
        self.split_seed.setValue(42)
        self.split_seed.setToolTip("Same seed and same dataset produce the same split.")
        form.addRow(QtWidgets.QLabel("Training fraction"), self.train_fraction)
        form.addRow(QtWidgets.QLabel("Split seed"), self.split_seed)
        card.body.addLayout(form)
        card.body.addWidget(self._hint("With 10-20 images, 0.80 is a good starting point."))
        self._input_cards.append(card)
        return card

    def _build_options_card(self) -> QtWidgets.QWidget:
        card = Card("3. Training options", "Defaults follow dlib's recommendations and work well for small datasets.")
        self.advanced_checkbox = QtWidgets.QCheckBox("Show advanced options")
        self.restore_options_button = QtWidgets.QPushButton("Restore defaults")
        card.header_actions.addWidget(self.restore_options_button)
        card.header_actions.addWidget(self.advanced_checkbox)

        for group in TRAINING_GROUPS:
            container = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout(container)
            layout.setContentsMargins(0, 8, 0, 0)
            layout.setSpacing(6)
            title = QtWidgets.QLabel(group.title)
            title.setStyleSheet("font-weight: 600;")
            layout.addWidget(title)
            layout.addWidget(self._hint(group.description))
            form = QtWidgets.QFormLayout()
            form.setHorizontalSpacing(24)
            form.setVerticalSpacing(6)
            for spec in group.parameters:
                self._option_specs[spec.key] = spec
                widget = self._make_option_widget(spec)
                self._option_widgets[spec.key] = widget
                form.addRow(QtWidgets.QLabel(spec.label), widget)
            layout.addLayout(form)
            card.body.addWidget(container)
            if group.advanced:
                container.setVisible(False)
                self._advanced_containers.append(container)

        self._input_cards.append(card)
        return card

    def _build_output_card(self) -> QtWidgets.QWidget:
        card = Card(
            "4. Output",
            "Each trained model is kept; switch between them later on the Images & models page.",
        )
        self.model_name_field = QtWidgets.QLineEdit(datetime.now().strftime("wing_predictor_%Y%m%d_%H%M"))
        self.model_name_field.setToolTip("The .dat file is saved under this name. A .json file with the settings is saved next to it.")
        self.output_dir_field = PathField(
            "Output folder",
            select_directory=True,
            placeholder=trained_models_dir(),
            tooltip="Where the new .dat and its metadata .json are stored. Existing models are never overwritten silently.",
        )
        self.apply_checkbox = QtWidgets.QCheckBox("Use this model after training")
        self.apply_checkbox.setChecked(True)
        self.apply_checkbox.setToolTip("Fills the Shape predictor field with the new model. The previous model stays on disk.")
        form = QtWidgets.QFormLayout()
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(8)
        form.addRow(QtWidgets.QLabel("Model name"), self.model_name_field)
        card.body.addLayout(form)
        card.body.addWidget(self.output_dir_field)
        card.body.addWidget(self.apply_checkbox)
        self._input_cards.append(card)
        return card

    def _build_prepare_card(self) -> QtWidgets.QWidget:
        card = Card(
            "Prepare images for annotation",
            "Exports resized, background-removed masks and a box-only XML, so landmarks are placed "
            "on exactly the images the predictor will see.",
        )
        row = QtWidgets.QHBoxLayout()
        self.prepare_button = QtWidgets.QPushButton("Prepare images…")
        self.open_export_button = QtWidgets.QPushButton("Open export folder")
        self.open_export_button.setEnabled(False)
        row.addWidget(self.prepare_button)
        row.addWidget(self.open_export_button)
        row.addStretch(1)
        card.body.addLayout(row)
        self.prepare_status = StatusLabel()
        card.body.addWidget(self.prepare_status)
        self.prepare_bar = QtWidgets.QProgressBar()
        self.prepare_bar.setVisible(False)
        card.body.addWidget(self.prepare_bar)
        self._input_cards.append(card)
        return card

    def _build_run_card(self) -> QtWidgets.QWidget:
        card = Card("5. Train")
        row = QtWidgets.QHBoxLayout()
        self.start_button = QtWidgets.QPushButton("Start training")
        self.start_button.setObjectName("primaryButton")
        self.cancel_button = QtWidgets.QPushButton("Cancel")
        self.cancel_button.setObjectName("dangerButton")
        self.cancel_button.setEnabled(False)
        self.open_output_button = QtWidgets.QPushButton("Open model folder")
        self.open_output_button.setEnabled(False)
        row.addWidget(self.start_button)
        row.addWidget(self.cancel_button)
        row.addWidget(self.open_output_button)
        row.addStretch(1)
        card.body.addLayout(row)

        self.run_status = StatusLabel()
        card.body.addWidget(self.run_status)

        self.stage_list = StageList(STAGES)
        card.body.addWidget(self.stage_list)
        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        card.body.addWidget(self.progress_bar)
        self.progress_label = QtWidgets.QLabel("Not started")
        self.progress_label.setObjectName("hint")
        card.body.addWidget(self.progress_label)

        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setObjectName("log")
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(140)
        self.log_view.setMaximumBlockCount(5000)
        card.body.addWidget(self.log_view)
        return card

    # ------------------------------------------------------------------ wiring

    def _connect(self) -> None:
        self.xml_field.changed.connect(self._on_dataset_source_changed)
        self.image_root_field.changed.connect(self._on_dataset_source_changed)
        self.check_button.clicked.connect(self._reload_dataset)
        self.output_dir_field.changed.connect(lambda _: self._validate())
        self.model_name_field.textChanged.connect(lambda _: self._validate())
        self.apply_checkbox.toggled.connect(lambda _: self._validate())
        self.train_fraction.valueChanged.connect(lambda _: self._validate())
        self.split_seed.valueChanged.connect(lambda _: self._validate())
        for spec in TRAINING_GROUPS:
            for parameter in spec.parameters:
                widget = self._option_widgets[parameter.key]
                if isinstance(widget, QtWidgets.QSpinBox):
                    widget.valueChanged.connect(lambda _: self._validate())
                elif isinstance(widget, QtWidgets.QDoubleSpinBox):
                    widget.valueChanged.connect(lambda _: self._validate())
        self.advanced_checkbox.toggled.connect(self._toggle_advanced)
        self.restore_options_button.clicked.connect(self.restore_defaults)
        self.start_button.clicked.connect(self.start_training)
        self.cancel_button.clicked.connect(self.cancel_training)
        self.open_output_button.clicked.connect(self._open_output_folder)
        self.prepare_button.clicked.connect(self._prepare_images)
        self.open_export_button.clicked.connect(self._open_export_folder)
        if self._signals is not None:
            self._signals.progress.connect(self._on_progress)
            self._signals.succeeded.connect(self._on_succeeded)
            self._signals.failed.connect(self._on_failed)

    def _toggle_advanced(self, visible: bool) -> None:
        for container in self._advanced_containers:
            container.setVisible(visible)

    def restore_defaults(self) -> None:
        for key, value in default_training_values().items():
            widget = self._option_widgets[key]
            if isinstance(widget, QtWidgets.QSpinBox):
                widget.setValue(int(value))
            elif isinstance(widget, QtWidgets.QDoubleSpinBox):
                widget.setValue(float(value))

    # ------------------------------------------------------------------ dataset checking

    def _on_dataset_source_changed(self, _value: str = "") -> None:
        self._reload_dataset()

    def _reload_dataset(self) -> None:
        xml_path = self.xml_field.path()
        image_root = self.image_root_field.path()
        key = (xml_path, image_root)
        if key == self._dataset_key and self._dataset is not None:
            self._validate()
            return
        self._dataset_key = key

        if not xml_path:
            self._dataset = None
            self.dataset_status.set_status("", "")
            self.dataset_issues.clear()
            self.dataset_issues.setVisible(False)
            self._validate()
            return

        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            self._dataset = load_training_dataset(xml_path, image_root or None)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

        dataset = self._dataset
        if dataset is None:
            self._validate()
            return

        usable = dataset.usable_count
        if usable >= 2 and dataset.part_count >= 2:
            text = f"{usable} usable image{'s' if usable != 1 else ''} · {dataset.part_count} landmarks"
            if dataset.excluded_count:
                text += f" · {dataset.excluded_count} excluded"
            self.dataset_status.set_status("warn" if dataset.errors else "ok", text)
        else:
            self.dataset_status.set_status("error", "Dataset cannot be used yet")

        lines = []
        for issue in dataset.issues:
            prefix = "Error: " if issue.level == "error" else "Warning: "
            lines.append(prefix + issue.format())
        self.dataset_issues.setPlainText("\n".join(lines))
        self.dataset_issues.setVisible(bool(lines))
        self._validate()

    # ------------------------------------------------------------------ validation

    def _validate(self) -> None:
        errors: list[str] = []
        xml_path = self.xml_field.path()
        if not xml_path:
            self.xml_field.set_status("", "")
            errors.append("choose the dataset XML")
        elif not os.path.isfile(xml_path):
            self.xml_field.set_status("error", "File not found")
            errors.append("dataset XML not found")
        else:
            self.xml_field.set_status("ok", os.path.basename(xml_path))

        image_root = self.image_root_field.path()
        if image_root and not os.path.isdir(image_root):
            self.image_root_field.set_status("error", "Folder not found")
            errors.append("image folder not found")
        else:
            self.image_root_field.set_status("", "")

        dataset = self._dataset if self._dataset_key == (xml_path, image_root) else None
        if dataset is not None:
            if dataset.usable_count < 2:
                errors.append("at least two usable images are required")
            if dataset.part_count < 2:
                errors.append("at least two numbered landmarks are required")

        output_dir = self.output_dir_field.path() or trained_models_dir()
        model_name = safe_model_name(self.model_name_field.text())
        model_path = os.path.join(output_dir, model_name + ".dat")
        parent = os.path.dirname(os.path.abspath(output_dir))
        if not os.path.isdir(parent):
            self.output_dir_field.set_status("error", "Parent folder not found")
            errors.append("output folder location not found")
        elif os.path.isfile(model_path):
            self.output_dir_field.set_status("warn", "Model name already exists (you will be asked)")
        else:
            self.output_dir_field.set_status("ok", model_name + ".dat")

        self._setup_errors = errors
        busy = self._training_busy or self._prepare_busy
        self.start_button.setEnabled(not errors and not busy and not self._detection_busy())
        self.cancel_button.setEnabled(self._training_busy)

        if busy:
            self.run_status.set_status("", "")
        elif self._detection_busy():
            self.run_status.set_status("warn", "Detection is running; training starts when it finishes.")
        elif errors:
            self.run_status.set_status("error", "Before training: " + "; ".join(errors) + ".")
        else:
            self.run_status.set_status("ok", "Ready to train")

    # ------------------------------------------------------------------ training

    def start_training(self) -> None:
        if self._training_busy or self._worker is not None:
            return
        if self._controller is None:
            QtWidgets.QMessageBox.warning(self, "Training unavailable", "The training controller is not connected.")
            return
        if self._detection_busy():
            QtWidgets.QMessageBox.information(
                self, "Detection is running", "Wait for the current detection run to finish before training."
            )
            return

        self._reload_dataset()
        if self._setup_errors:
            QtWidgets.QMessageBox.warning(
                self, "Dataset is not ready", "Before training:\n\n• " + "\n• ".join(self._setup_errors)
            )
            return

        dataset = self._dataset
        if dataset is None:
            return
        if dataset.errors:
            preview = "\n".join(f"• {issue.format()}" for issue in dataset.errors[:8])
            remaining = len(dataset.errors) - 8
            if remaining > 0:
                preview += f"\n• ...and {remaining} more"
            answer = QtWidgets.QMessageBox.question(
                self,
                "Some images will be skipped",
                f"{dataset.excluded_count} image(s) will not be used:\n\n{preview}\n\nContinue with "
                f"{dataset.usable_count} usable images?",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No,
            )
            if answer != QtWidgets.QMessageBox.Yes:
                return

        output_dir = self.output_dir_field.path() or trained_models_dir()
        model_name = safe_model_name(self.model_name_field.text())
        os.makedirs(output_dir, exist_ok=True)
        model_path = os.path.join(output_dir, model_name + ".dat")
        overwrite = False
        if os.path.isfile(model_path):
            answer = QtWidgets.QMessageBox.question(
                self,
                "Replace existing model?",
                f"{model_name}.dat already exists in:\n{output_dir}\n\nReplace it? Other models are kept.",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No,
            )
            if answer != QtWidgets.QMessageBox.Yes:
                return
            overwrite = True

        input_data = TrainingInputData(
            xml_path=self.xml_field.path(),
            image_root=self.image_root_field.path(),
            output_dir=output_dir,
            model_name=model_name,
            train_fraction=float(self.train_fraction.value()),
            split_seed=int(self.split_seed.value()),
            options=TrainingOptions(**self._option_values()),
            use_after_training=self.apply_checkbox.isChecked(),
            overwrite=overwrite,
        )

        self._save_settings()
        self.log_view.clear()
        self.stage_list.reset()
        self._current_stage = ""
        self._started_at = QtCore.QDateTime.currentMSecsSinceEpoch() / 1000.0
        self.open_output_button.setEnabled(False)
        self._log(f"Dataset: {self.xml_field.path()}")
        self._log(f"Model: {model_path}")
        self._set_training_busy(True)

        self._worker = TrainingWorker(self._controller, input_data, self)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def cancel_training(self) -> None:
        if self._worker is None:
            return
        self._worker.cancel()
        self.cancel_button.setEnabled(False)
        self.cancel_button.setText("Cancelling…")
        self._log("Cancelling training…")

    def _on_progress(self, stage: str, completed: int, total: int) -> None:
        if not self._training_busy:
            return
        if stage != self._current_stage:
            if self._current_stage:
                self._log(f"Finished: {self._current_stage}")
            self._log(f"{stage}…")
            self._current_stage = stage
        detail = f"{completed} / {total}" if total > 1 else ""
        self.stage_list.activate(stage, detail)
        if total == 0:
            self.progress_bar.setRange(0, 0)
        else:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(completed)
        elapsed = int(QtCore.QDateTime.currentMSecsSinceEpoch() / 1000.0 - self._started_at)
        self.progress_label.setText(f"{stage}  ·  {elapsed // 60}:{elapsed % 60:02d} elapsed")

    def _on_succeeded(self, output: TrainingOutputData) -> None:
        if output.cancelled:
            self.stage_list.finish_active("cancelled")
            self._log("Cancelled. No model was saved.")
            self._finish_training("Cancelled")
            return

        self.stage_list.activate(STAGES[-1])
        self.stage_list.finish_active("done")
        self._log(
            f"Finished: {output.train_images} training image(s), {output.test_images} test image(s), "
            f"{output.excluded_images} excluded."
        )
        self._log(f"Training error: {self._format_error(output.train_error)}")
        self._log(f"Test error: {self._format_error(output.test_error)}")
        self._log(f"Model saved: {output.model_path}")
        self._log(f"Metadata: {output.metadata_path}")
        self._last_output_dir = output.output_dir
        self.open_output_button.setEnabled(os.path.isdir(output.output_dir))
        self._finish_training("Done")
        self.modelTrained.emit(output.model_path, self.apply_checkbox.isChecked())
        QtWidgets.QApplication.alert(self)

    def _on_failed(self, message: str) -> None:
        if not self._training_busy:
            return
        self.stage_list.finish_active("error")
        summary = next((line for line in message.strip().splitlines() if line.strip()), "Unknown error")
        self._log(f"Error: {summary}")
        self._finish_training("Training failed")
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Critical)
        box.setWindowTitle("Training failed")
        box.setText("The shape predictor could not be trained.")
        box.setInformativeText(message[:700] + ("…" if len(message) > 700 else ""))
        box.setDetailedText(message)
        box.exec_()

    def _finish_training(self, status: str) -> None:
        elapsed = int(QtCore.QDateTime.currentMSecsSinceEpoch() / 1000.0 - self._started_at)
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(1 if status == "Done" else 0)
        self.progress_label.setText(f"{status}  ·  {elapsed // 60}:{elapsed % 60:02d}")
        self.cancel_button.setText("Cancel")
        self._set_training_busy(False)
        self._validate()

    def _on_worker_finished(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.deleteLater()
        if self._training_busy:
            self._set_training_busy(False)
        self._validate()

    def _set_training_busy(self, busy: bool) -> None:
        self._training_busy = busy
        for card in self._input_cards:
            card.setEnabled(not busy)
        self.cancel_button.setEnabled(busy)
        self.start_button.setEnabled(False if busy else not self._setup_errors)
        self.busyChanged.emit(busy)

    def _format_error(self, value: Optional[float]) -> str:
        if value is None:
            return "not available (the test split was empty)"
        return f"{value:.6f} (lower is better; dlib normalised units)"

    def _option_values(self) -> dict:
        values = {}
        for key, spec in self._option_specs.items():
            widget = self._option_widgets[key]
            if isinstance(widget, QtWidgets.QSpinBox):
                values[key] = int(widget.value())
            elif isinstance(widget, QtWidgets.QDoubleSpinBox):
                values[key] = float(widget.value())
        return values

    # ------------------------------------------------------------------ preprocessing export

    def _prepare_images(self) -> None:
        if self._prepare_busy or self._training_busy:
            return
        context = self._prepare_context() or {}
        template = context.get("scale_bar_template", "")
        bg_model = context.get("bg_removal_model", "")
        missing = []
        if not template or not os.path.isfile(template):
            missing.append("the scale bar template")
        if not bg_model or not os.path.isfile(bg_model):
            missing.append("the background removal model")
        if missing:
            QtWidgets.QMessageBox.warning(
                self,
                "Models not ready",
                "Before exporting images, set " + " and ".join(missing) +
                " on the Images & models page. The export must use the same models as detection.",
            )
            return

        image_dir = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Choose the folder with the raw images", os.path.expanduser("~")
        )
        if not image_dir:
            return
        parent = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Choose where to save the prepared images", image_dir
        )
        if not parent:
            return
        output_dir = os.path.join(parent, "annotation_dataset")
        if os.path.isdir(output_dir) and os.listdir(output_dir):
            answer = QtWidgets.QMessageBox.question(
                self,
                "Folder already exists",
                f"{output_dir}\n\nalready contains files. Exported images with the same names will be "
                "overwritten. An already-annotated XML template is never replaced; a new "
                "timestamped template is written instead. Continue?",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No,
            )
            if answer != QtWidgets.QMessageBox.Yes:
                return

        self._prepare_busy = True
        self.prepare_status.set_status("info", "Exporting images…")
        self.prepare_bar.setVisible(True)
        self.prepare_bar.setRange(0, 0)
        self.prepare_button.setEnabled(False)
        self.start_button.setEnabled(False)
        self.busyChanged.emit(True)

        self._prepare_worker = PrepareWorker(
            image_dir,
            output_dir,
            template,
            bg_model,
            float(context.get("bar_length", 500)),
            float(context.get("target_scale", 1)),
            self,
        )
        self._prepare_worker.progress.connect(self._on_prepare_progress)
        self._prepare_worker.succeeded.connect(self._on_prepare_succeeded)
        self._prepare_worker.failed.connect(self._on_prepare_failed)
        self._prepare_worker.finished.connect(self._on_prepare_finished)
        self._prepare_worker.start()

    def _on_prepare_progress(self, stage: str, completed: int, total: int) -> None:
        self.prepare_status.set_status("info", f"{stage}: {completed} / {total}")
        self.prepare_bar.setRange(0, total)
        self.prepare_bar.setValue(completed)

    def _on_prepare_succeeded(self, result: dict) -> None:
        self._prepare_busy = False
        self._last_export_dir = result["output_dir"]
        self.open_export_button.setEnabled(True)
        skipped = result.get("skipped", [])
        text = f"{result['count']} image(s) exported"
        if skipped:
            text += f", {len(skipped)} skipped"
        self.prepare_status.set_status("warn" if skipped else "ok", text)
        message = (
            f"Prepared {result['count']} image(s) in:\n{result['images_dir']}\n\n"
            f"Open this file in your annotation tool:\n{result['xml_path']}\n\n"
            "Add landmarks named 0, 1, 2, ... inside each box (at least two, always the same "
            "number on every image), save the XML, then choose it as the dataset above."
        )
        if skipped:
            details = "\n".join(f"• {name}: {reason}" for name, reason in skipped[:10])
            message += f"\n\nSkipped images:\n{details}"
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Information)
        box.setWindowTitle("Images prepared")
        box.setText("The annotation dataset is ready.")
        box.setInformativeText(message)
        box.exec_()
        self.busyChanged.emit(False)
        self._validate()

    def _on_prepare_failed(self, message: str) -> None:
        self._prepare_busy = False
        self.prepare_status.set_status("error", "Export failed")
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Critical)
        box.setWindowTitle("Could not prepare images")
        box.setText("The images could not be prepared for annotation.")
        box.setInformativeText(message.splitlines()[-1] if message else "Unknown error")
        box.setDetailedText(message)
        box.exec_()
        self.busyChanged.emit(False)
        self._validate()

    def _on_prepare_finished(self) -> None:
        worker = self._prepare_worker
        self._prepare_worker = None
        if worker is not None:
            worker.deleteLater()
        self._prepare_busy = False
        self.prepare_bar.setVisible(False)
        self.prepare_button.setEnabled(True)
        self.busyChanged.emit(False)
        self._validate()

    def _open_output_folder(self) -> None:
        if self._last_output_dir and os.path.isdir(self._last_output_dir):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self._last_output_dir))

    def _open_export_folder(self) -> None:
        if self._last_export_dir and os.path.isdir(self._last_export_dir):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self._last_export_dir))

    # ------------------------------------------------------------------ settings and lifecycle

    def _restore_settings(self) -> None:
        if self._settings is None:
            self.output_dir_field.set_path(trained_models_dir())
            return
        self.xml_field.set_path(str(self._settings.value("training/xml", "")))
        self.image_root_field.set_path(str(self._settings.value("training/image_root", "")))
        self.output_dir_field.set_path(str(self._settings.value("training/output_dir", trained_models_dir())))
        saved_name = str(self._settings.value("training/model_name", ""))
        if saved_name:
            self.model_name_field.setText(saved_name)
        self.train_fraction.setValue(float(self._settings.value("training/train_fraction", 0.80)))
        self.split_seed.setValue(int(self._settings.value("training/split_seed", 42)))
        apply_value = self._settings.value("training/apply", True, type=bool)
        self.apply_checkbox.setChecked(bool(apply_value))
        raw_options = str(self._settings.value("training/options", ""))
        if raw_options:
            try:
                values = json.loads(raw_options)
            except ValueError:
                values = {}
            for key, value in values.items():
                widget = self._option_widgets.get(key)
                if isinstance(widget, QtWidgets.QSpinBox):
                    widget.setValue(int(value))
                elif isinstance(widget, QtWidgets.QDoubleSpinBox):
                    widget.setValue(float(value))

    def save_settings(self) -> None:
        if self._settings is None:
            return
        self._settings.setValue("training/xml", self.xml_field.path())
        self._settings.setValue("training/image_root", self.image_root_field.path())
        self._settings.setValue("training/output_dir", self.output_dir_field.path())
        self._settings.setValue("training/model_name", self.model_name_field.text())
        self._settings.setValue("training/train_fraction", float(self.train_fraction.value()))
        self._settings.setValue("training/split_seed", int(self.split_seed.value()))
        self._settings.setValue("training/apply", self.apply_checkbox.isChecked())
        self._settings.setValue("training/options", json.dumps(self._option_values()))

    def shutdown(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            self._worker.wait(10_000)
        if self._prepare_worker is not None:
            self._prepare_worker.cancel()
            self._prepare_worker.wait()
        self.save_settings()

    def _log(self, message: str) -> None:
        self.log_view.appendPlainText(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")

    @staticmethod
    def _hint(text: str) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(text)
        label.setObjectName("hint")
        label.setWordWrap(True)
        return label

    def _make_option_widget(self, spec: ParameterSpec) -> QtWidgets.QWidget:
        if spec.kind == "int":
            widget = QtWidgets.QSpinBox()
            widget.setRange(int(spec.minimum), int(spec.maximum))
            widget.setSingleStep(int(spec.step))
            widget.setValue(int(spec.default))
        else:
            widget = QtWidgets.QDoubleSpinBox()
            widget.setRange(float(spec.minimum), float(spec.maximum))
            widget.setSingleStep(float(spec.step))
            widget.setDecimals(int(spec.decimals))
            widget.setValue(float(spec.default))
        if spec.unit:
            widget.setSuffix(f" {spec.unit}")
        widget.setToolTip(spec.tooltip)
        widget.setMinimumWidth(120)
        return widget
