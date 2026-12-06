class TrainingInputBoundary:
    def execute(self, input_data):
        raise NotImplementedError

    def cancel(self):
        raise NotImplementedError
