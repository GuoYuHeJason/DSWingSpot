class TrainingController:
    def __init__(self, interactor):
        self._interactor = interactor

    def run(self, input_data):
        self._interactor.execute(input_data)

    def cancel(self):
        self._interactor.cancel()
