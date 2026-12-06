import os

from app.parameters import ParameterGroup, ParameterSpec

TRAINING_GROUPS: list[ParameterGroup] = [
    ParameterGroup(
        "Speed",
        "How long dlib may spend training. More threads use more CPU but finish sooner.",
        [
            ParameterSpec(
                "num_threads", "CPU threads", "int", os.cpu_count() or 1,
                "Number of CPU threads used by dlib while training.",
                minimum=1, maximum=64,
            ),
            ParameterSpec(
                "oversampling_amount", "Oversampling", "int", 20,
                "How many times each image is re-sampled per cascade level. "
                "Higher values usually improve accuracy but slow training down.",
                minimum=1, maximum=500,
            ),
        ],
    ),
    ParameterGroup(
        "Model capacity",
        "The defaults match dlib's recommendations and work well for 10-20 images. "
        "Change them only when you have a larger dataset or training is too slow.",
        [
            ParameterSpec(
                "cascade_depth", "Cascade depth", "int", 15,
                "Number of cascade stages. More stages can model finer detail.",
                minimum=1, maximum=30,
            ),
            ParameterSpec(
                "tree_depth", "Tree depth", "int", 4,
                "Depth of the regression trees in each cascade stage.",
                minimum=1, maximum=10,
            ),
            ParameterSpec(
                "num_trees_per_cascade_level", "Trees per stage", "int", 500,
                "Number of regression trees trained per cascade stage.",
                minimum=10, maximum=5000, step=10,
            ),
            ParameterSpec(
                "feature_pool_size", "Feature pool", "int", 400,
                "Number of candidate pixel features sampled at each stage.",
                minimum=10, maximum=5000, step=10,
            ),
            ParameterSpec(
                "nu", "Learning rate", "float", 0.1,
                "Shrinkage applied to each regression step.",
                minimum=0.01, maximum=1.0, step=0.01, decimals=2,
            ),
            ParameterSpec(
                "regularization", "Regularization", "float", 0.1,
                "L2 regularization strength. Increase it if the model overfits a small dataset.",
                minimum=0.001, maximum=10.0, step=0.01, decimals=3,
            ),
        ],
        advanced=True,
    ),
]


def default_training_values() -> dict:
    values = {}
    for group in TRAINING_GROUPS:
        for spec in group.parameters:
            values[spec.key] = spec.default
    return values
