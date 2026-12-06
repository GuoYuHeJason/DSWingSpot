class TrainingOutputBoundary:
    def prepare_progress_view(self, stage: str, completed: int, total: int):
        raise NotImplementedError

    def prepare_success_view(self, output_data):
        raise NotImplementedError

    def prepare_fail_view(self, message: str):
        raise NotImplementedError
