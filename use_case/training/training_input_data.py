from entity.shape_predictor.trainer import TrainingOptions


class TrainingInputData:
    def __init__(
        self,
        xml_path: str,
        image_root: str,
        output_dir: str,
        model_name: str,
        train_fraction: float,
        split_seed: int,
        options: TrainingOptions,
        use_after_training: bool = True,
        overwrite: bool = False,
    ):
        self.xml_path = xml_path
        self.image_root = image_root
        self.output_dir = output_dir
        self.model_name = model_name
        self.train_fraction = train_fraction
        self.split_seed = split_seed
        self.options = options
        self.use_after_training = use_after_training
        self.overwrite = overwrite
