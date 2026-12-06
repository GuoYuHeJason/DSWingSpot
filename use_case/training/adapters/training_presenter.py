from PyQt5 import QtCore

from use_case.training.training_output_boundary import TrainingOutputBoundary


class TrainingSignals(QtCore.QObject):
    progress = QtCore.pyqtSignal(str, int, int)
    succeeded = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)


class TrainingPresenter(TrainingOutputBoundary):
    def __init__(self, signals: TrainingSignals):
        self._signals = signals

    def prepare_progress_view(self, stage: str, completed: int, total: int):
        self._signals.progress.emit(stage, completed, total)

    def prepare_success_view(self, output_data):
        self._signals.succeeded.emit(output_data)

    def prepare_fail_view(self, message: str):
        self._signals.failed.emit(message)
