import threading
import traceback

from PyQt5 import QtCore
from PIL import Image

from entity.bg_remover.engine import U2NetBGRemover
from entity.image_resizing.resizer import ImageResizer
from use_case.training.tools import prepare_for_annotation


class TrainingWorker(QtCore.QThread):
    failed = QtCore.pyqtSignal(str)

    def __init__(self, controller, input_data, parent=None):
        super().__init__(parent)
        self._controller = controller
        self._input_data = input_data

    def run(self) -> None:
        try:
            self._controller.run(self._input_data)
        except Exception:
            self.failed.emit(traceback.format_exc())

    def cancel(self) -> None:
        self._controller.cancel()


class PrepareWorker(QtCore.QThread):
    progress = QtCore.pyqtSignal(str, int, int)
    succeeded = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)

    def __init__(
        self,
        image_dir: str,
        output_dir: str,
        scale_template: str,
        bg_model: str,
        bar_length: float,
        target_scale: float,
        parent=None,
    ):
        super().__init__(parent)
        self._image_dir = image_dir
        self._output_dir = output_dir
        self._scale_template = scale_template
        self._bg_model = bg_model
        self._bar_length = bar_length
        self._target_scale = target_scale
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            template = Image.open(self._scale_template)
            resizer = ImageResizer(template.copy(), self._bar_length, self._target_scale)
            bg_remover = U2NetBGRemover(self._bg_model)
            result = prepare_for_annotation(
                self._image_dir,
                self._output_dir,
                resizer,
                bg_remover,
                on_progress=lambda stage, completed, total: self.progress.emit(stage, completed, total),
                cancel_event=self._cancel_event,
            )
            self.succeeded.emit(result)
        except Exception:
            self.failed.emit(traceback.format_exc())
