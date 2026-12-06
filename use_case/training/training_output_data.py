class TrainingOutputData:
    def __init__(
        self,
        model_path: str,
        metadata_path: str,
        output_dir: str,
        part_count: int,
        train_images: int,
        test_images: int,
        excluded_images: int,
        train_error: float | None,
        test_error: float | None,
        cancelled: bool = False,
    ):
        self.model_path = model_path
        self.metadata_path = metadata_path
        self.output_dir = output_dir
        self.part_count = part_count
        self.train_images = train_images
        self.test_images = test_images
        self.excluded_images = excluded_images
        self.train_error = train_error
        self.test_error = test_error
        self.cancelled = cancelled
