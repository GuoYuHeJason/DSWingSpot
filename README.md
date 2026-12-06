<a id="readme-top"></a>

<!-- PROJECT LOGO -->
<br />
<div align="center">
  <a href="https://github.com/GuoYuHeJason/wing_spot_detection">
    <img src="logo.png" alt="Logo" height="160">
  </a>

<h3 align="center">DSwingSpot</h3>

  <p align="center">
    A tool for detecting and analyzing wings and wing spots of Drosophila suzukii and other winged insects.
    <br />
    <a href="https://github.com/GuoYuHeJason/wing_spot_detection"><strong>Explore the codebase »</strong></a>
    <br />
    <br />
  </p>
</div>

<!-- TABLE OF CONTENTS -->
<details>
  <summary>Table of Contents</summary>
  <ol>
    <li>
      <a href="#about-the-project">About The Project</a>
    </li>
    <li>
      <a href="#getting-started">Getting Started</a>
      <ul>
        <li><a href="#prerequisites">Prerequisites</a></li>
        <li><a href="#installation">Installation</a></li>
      </ul>
    </li>
    <li><a href="#usage">Usage</a></li>
    <li><a href="#training-a-custom-shape-predictor">Training a Custom Shape Predictor</a></li>
    <li><a href="#testing--ci">Testing & CI</a></li>
    <li>
      <a href="#inputs">Inputs</a>
      <ul>
        <li><a href="#required-files">Required Files</a></li>
        <li><a href="#parameters">Parameters</a></li>
      </ul>
    </li>
    <li><a href="#processing-pipeline">Processing Pipeline</a></li>
    <li><a href="#output">Output</a></li>
    <li><a href="#troubleshooting">Troubleshooting</a></li>
    <li><a href="#contributing">Contributing</a></li>
    <li><a href="#license">License</a></li>
    <li><a href="#contact">Contact</a></li>
    <li><a href="#acknowledgments">Acknowledgments</a></li>
  </ol>
</details>

<!-- ABOUT THE PROJECT -->
## About The Project

DSwingSpot is a desktop application that estimates the area of wings and wing spots of *Drosophila suzukii* and other winged insects. It uses image processing and machine learning techniques to automatically detect wing contours, predict anatomical landmarks, and analyze wing spots from microscopy images.

### Key Features

- **Automatic Scale Calibration**: Detects scale bars in images and normalizes measurements to real-world units (micrometers).
- **Background Removal**: Uses U²-Net deep learning model to isolate wings from image backgrounds.
- **Landmark Prediction**: Predicts anatomical landmarks using dlib shape predictor models.
- **Wing and Spot Detection**: Detects wing contours and wing spots using computer vision algorithms.
- **Batch Processing**: Process multiple images at once with parallel multi-threading support.
- **Configurable Parameters**: Customize detection parameters for different specimen types or imaging conditions.
- **Extensibility**: Train custom dlib models with manually labeled landmarks to measure general wing-like structures.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- GETTING STARTED -->
## Getting Started

### Installation

#### From Source

##### Prerequisites

- Python 3.10 or higher
- pip (Python package manager)
- Recommended: A virtual environment (venv, conda, etc.)

1. Clone the repository:
   ```sh
   git clone https://github.com/GuoYuHeJason/wing_spot_detection.git
   cd wing_spot_detection
   ```

2. (Optional) Create and activate a virtual environment:
   ```sh
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. Install the required dependencies:
   ```sh
   pip install -r requirements.txt
   ```

4. Download the required assets (model files):
   - Download `assets.zip` from the [Releases](https://github.com/GuoYuHeJason/DSwingSpot/releases/tag/v1.0.0_wins) page
   - Extract the contents to a known location on your system

#### Windows

1. Download the binary release for Windows 
   - Download `DSwingSpot.zip` from the [Releases](https://github.com/GuoYuHeJason/DSwingSpot/releases/tag/v1.0.0_win) page
   - Extract the contents to a known location on your system

4. Download the required assets (model files):
   - Download `assets.zip` from the [Releases](https://github.com/GuoYuHeJason/DSwingSpot/releases/tag/v1.0.0_win) page
   - Extract the contents to a known location on your system

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- USAGE EXAMPLES -->
## Usage

### Running the Application

1. Start the application:
   ```sh
   python main.py
   ```
   or run the executable DSwingSpot.exe if you downloaded a binary release.

2. The window guides you through five pages (listed in the sidebar):

   1. **Images & models**: choose (or drag in) the folder with your wing images. The results folder defaults to `DSwingSpot_results` inside it.
      Choose the model files individually, or click **Load from folder…** and pick the extracted `assets` folder.
      An `assets` folder next to the application is picked up automatically, and all paths are remembered between sessions.
   2. **Parameters**: the defaults suit typical *D. suzukii* images. Hover over any setting for an explanation (see [Parameters](#parameters)).
      Parameters can be saved and loaded as presets, including from a previous run's `run_settings.json`.
   3. **Run detection**: check the summary and click **Start detection**. Progress for each stage and a log are shown, and a run can be cancelled.
   4. **Results**: review the measurements per image and click a row to see the detected outlines (wing in blue, spot in red).
      Images that could not be measured are listed with the reason.
   5. **Train model**: prepare images for annotation, then train and manage your own shape predictor (see [Training a Custom Shape Predictor](#training-a-custom-shape-predictor)).

<!-- TRAINING -->
## Training a Custom Shape Predictor

The bundled `.dat` model was trained on *Drosophila suzukii* wings. If your species, camera or lighting differs, you can train your own landmark model from a handful of annotated images without leaving the application.

> **Train on the preprocessed images, not the raw photos.**
> During detection, every image is resized with the scale bar and its background is removed *before* the shape predictor runs. A model trained on raw photos learns the wrong appearance and places landmarks in the wrong place. The export in step 1 produces exactly the images the predictor sees at prediction time.

### 1. Prepare the images in the GUI

1. On **Images & models**, fill in the **Scale bar template** and the **Background removal model**. On **Parameters**, set `bar_length` and `target_scale` to the values you use for detection. The export uses the same settings, so the annotated images match the prediction images.
2. Open **Train model** in the sidebar (or **Tools → Train shape predictor…**).
3. In the **Prepare images for annotation** card, click **Prepare images…**, choose the folder containing the raw images, then choose where to save the export.

The GUI creates an `annotation_dataset` folder containing:

| Item | Description |
|------|-------------|
| `images/` | Every image resized and background-removed exactly as during detection. **Annotate these images.** |
| `annotation_template.xml` | A dlib dataset with one box per exported image and no landmarks yet. |
| `preprocess_settings.json` | The source folder and a list of images that were skipped and why. |

Images are skipped when no wing contour can be found; check the scale bar template and the background removal model, or exclude that image. Re-exporting into an existing `annotation_dataset` overwrites images and masks with the same names, but never replaces an XML template that already contains landmarks — a timestamped `annotation_template_<date>.xml` is written instead.

### 2. Annotate the images

Open `annotation_template.xml` in a dlib-compatible annotation tool such as [imglab](https://github.com/davisking/dlib/tree/master/tools/imglab) (or write the XML yourself, see the template below) and add landmarks inside each box.

The trainer enforces these rules:

- Exactly **one `<box>`** per image, drawn around the whole wing.
- Every image must have the **same number of parts**.
- Parts must be named `0`, `1`, `2`, … with **no gaps or duplicates**.
- At least **two parts** per image.

**10–20 annotated images is a good starting point.** More images — and variation in wing orientation and size — make the model more reliable.

### 3. Example XML structure

A complete dataset with two images and two landmarks looks like this:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<dataset>
  <name>wing_landmarks</name>
  <comment>Landmarks on resized, background-removed images</comment>
  <images>
    <image file="C:/data/annotation_dataset/images/wing_001.png">
      <box top="40" left="30" width="420" height="300">
        <part name="0" x="120" y="90"/>
        <part name="1" x="300" y="100"/>
      </box>
    </image>
    <image file="C:/data/annotation_dataset/images/wing_002.png">
      <box top="35" left="28" width="430" height="310">
        <part name="0" x="118" y="95"/>
        <part name="1" x="305" y="105"/>
      </box>
    </image>
  </images>
</dataset>
```

Notes:

- Add one `<image>` element per annotated image, and repeat the same part names on every image.
- `file` may be an absolute path or a path relative to the XML file (or to the image folder you choose in step 4).
- `box` is `top`, `left`, `width`, `height` in pixels. `part` coordinates are absolute pixels in the same image.
- If you need more landmarks, keep numbering them `2`, `3`, … and use the same count on every image.

### 4. Train in the GUI

On the **Train model** page:

1. **Dataset**: choose the annotated `.xml` file. If the XML stores relative image paths, also choose the folder that contains the annotated images. Click **Check dataset**; each problem is listed with the file it belongs to. Images with errors are skipped, and you can train on the remaining images after confirming.
2. **Train / test split**: `0.80` is a good default. The remaining images are only used to report an error estimate.
3. **Training options**: the defaults follow dlib's recommendations and work well for small datasets. The advanced group exposes dlib's trainer settings.
4. **Output**: choose a model name and folder. The default folder is `trained_models` next to the application. Existing models are never replaced silently: replacing a file requires confirmation, and all other models stay on disk.
5. Click **Start training**. Progress, a log and the final training/test error are shown. Training runs in a separate process, so the window stays responsive and **Cancel** stops it.

Training writes:

| File | Description |
|------|-------------|
| `<name>.dat` | The new shape predictor. The bundled default model is not modified. |
| `<name>.json` | Metadata: landmark count, split, options, training/test error and dlib version. |
| `training_settings.json` | The same information plus every dataset issue that was found. |
| `training_split/train.xml`, `test.xml` | The exact data used for training and evaluation. |

### 5. Switch between models

Open **Images & models** and choose a model from the dropdown in the **Models & calibration** card header, or set the **Shape predictor** field directly. The bundled `.dat` and every newly trained model stay available; switching never deletes or replaces another model.

A new model can have a different number of landmarks. Set `landmark1` and `landmark2` on the **Parameters** page to the part indices that cut the wing at the hinge. If you switch to a model with fewer landmarks than those indices, the GUI warns you and offers to open the Parameters page.

### Training problems and fixes

If training fails, a dialog shows a short summary and the full dlib output under **Show Details**.

| Message | Meaning / fix |
|---------|---------------|
| `Image file not found` | The XML points at a file that does not exist. Choose the correct image folder or re-export the dataset. |
| `No <box> element ...` | Draw exactly one box around the whole wing on that image. |
| `N landmarks found but M are expected` | Every image must have the same number of parts. |
| `Landmark parts must be named 0, 1, 2, ...` | Rename the parts so they start at `0` and have no gaps or duplicates. |
| `Only one landmark part was found` | Add at least a second landmark (part `1`). |
| `No numbered landmarks were found` | The XML has no parts (or parts without numeric names). Annotate the images first. |
| `has no x/y coordinate` | A `<part>` is missing `x` or `y`. Every landmark needs both values. |
| `... already exists` | A model with that name is already on disk. Choose another name or confirm replacement. |
| `dlib could not open one of the image files` | A path in the XML is wrong, or it points at raw photos instead of the prepared images. |
| `The training process exited without a result` | dlib crashed while reading an image. Check that the prepared images open normally and try again. |
| `The training split is empty` | Too few images for the chosen training fraction. Add images or raise the fraction. |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Testing & CI

[![CI](https://github.com/GuoYuHeJason/DSWingSpot/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/GuoYuHeJason/DSWingSpot/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/GuoYuHeJason/DSWingSpot/branch/main/graph/badge.svg)](https://codecov.io/gh/GuoYuHeJason/DSWingSpot)

### Testing Approach

This project uses [pytest](https://pytest.org/) for unit and integration testing.

### Running Tests Locally

```bash
git clone https://GuoYuHeJason/DSWingSpot/your-repo.git
pip install -r requirements.txt
pip install -r requirements-dev.txt
pytest --cov --cov-report=term-missing --cov-report=xml
```

### Continuous Integration

Every push and pull request triggers the CI pipeline
([`.github/workflows/ci.yml`](.github/workflows/ci.yml)), which:

- Runs the test suite across Linux, macOS, and Windows on Python 3.10–3.12.
- Uploads coverage to Codecov.

### Contributing Tests

New functionality should include corresponding tests under `tests/`.
All CI checks must pass before a PR can be merged into `main`.


<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- INPUTS -->
## Inputs

### Required Files

The application requires the following asset files to be provided:

| File | Description |
|------|-------------|
| **Shape Predictor Model** (`.dat`) | A dlib shape predictor model trained to detect anatomical landmarks on wings. Included in `assets.zip`. |
| **Background Removal Model** (`.pth`) | A U²-Net model for background segmentation. Included in `assets.zip`. |
| **Scale Bar Template** (image file) | A cropped, high-contrast image of the scale bar from your microscope. Used for template matching to detect scale bars in input images. |

### Parameters

The following parameters can be configured in the application:

#### Scale & Measurement Parameters

| Parameter | Description | Example |
|-----------|-------------|---------|
| `bar_length` | The real-world length of the scale bar in micrometers (μm) | `500` for a 500μm scale bar |
| `target_scale` | The target scale ratio for output measurements. Set to `1` to measure areas in μm² | `1` |

#### Landmark Parameters

| Parameter | Description | Default |
|-----------|-------------|---------|
| `landmark1` | Index of the first landmark used to split the wing contour | `1` |
| `landmark2` | Index of the second landmark used to split the wing contour | `7` |

#### Spot Detection Parameters

| Parameter | Description | Recommended Range |
|-----------|-------------|-------------------|
| `bin_thresh` | Binary threshold for spot detection. Lower values detect larger spots | `100` - `130` |
| `min_black_pixels` | Minimum number of dark pixels to qualify as a spot | Varies by image |
| `min_black_width` | Minimum width of dark region to qualify as a spot | Varies by image |
| `median_blur_ksize` | Kernel size for median blur preprocessing | Odd numbers (3, 5, 7) |
| `close_kernel_hori` | Horizontal kernel size for morphological closing | Varies by image |
| `close_kernel_vert` | Vertical kernel size for morphological closing | Varies by image |
| `open_kernel_hori` | Horizontal kernel size for morphological opening | Varies by image |
| `open_kernel_vert` | Vertical kernel size for morphological opening | Varies by image |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- PROCESSING PIPELINE -->
## Processing Pipeline

DSwingSpot processes images through the following stages:

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         HIGH-LEVEL PROCEDURE                            │
└─────────────────────────────────────────────────────────────────────────┘

1. IMAGE LOADING
   └── Load images from the input directory

2. SCALE CALIBRATION & RESIZING
   └── Detect scale bar using template matching
   └── Resize images to normalize pixel-to-micrometer ratio

3. BACKGROUND REMOVAL
   └── Apply U²-Net model to segment the wing from the background
   └── Output: transparent PNG with isolated wing

4. LANDMARK PREDICTION
   └── Run dlib shape predictor on background-removed images
   └── Identify anatomical landmarks on the wing

5. WING DETECTION
   └── Extract wing contour from the segmented image
   └── Split contour at landmark points to isolate the wing region

6. SPOT DETECTION
   └── Apply thresholding and morphological operations
   └── Detect dark spots within the wing region

7. AREA CALCULATION
   └── Calculate wing area from contour
   └── Calculate spot area from detected spots
   └── Compute spot-to-wing ratio

8. OUTPUT GENERATION
   └── Save results to CSV and JSON files
   └── Save debug images (landmarks, contours) to output directory
```

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- OUTPUT -->
## Output

The application generates the following output files:

| File | Description |
|------|-------------|
| `wing_spot_results.csv` | Tabular results with image ID, wing area, spot area, and spot ratio |
| `wing_spot_results.json` | Same results in JSON format |
| `landmarks_debug.csv` | Predicted landmark coordinates for each image (useful for debugging) |
| `run_settings.json` | Input folder, model files and parameters used for the run (can be loaded as a preset) |
| Debug images | Annotated images showing detected contours and landmarks (in output directory) |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- TROUBLESHOOTING -->
## Troubleshooting

### Common Issues and Solutions

| Issue | Possible Cause | Solution |
|-------|---------------|----------|
| **"No scale bar detected"** | Scale bar template doesn't match | Create a new scale bar template image cropped from one of your input images |
| **Poor background segmentation** | U²-Net model not suited for your images | Train a custom U²-Net model on your image type, or manually edit images [U²-Net](https://github.com/xuebinqin/U-2-Net)|
| **Incorrect wing cropping** | Landmark prediction is inaccurate | Train a new dlib shape predictor model with manually labeled landmarks from your images (see [Training a Custom Shape Predictor](#training-a-custom-shape-predictor)) |
| **Spots not detected / over-detected** | `bin_thresh` parameter needs adjustment | Increase `bin_thresh` to detect lighter spots; decrease for darker spots |
| **Spots not detected / spot cropped in half** | Wing position/orientation issue | Tip of the wing needs to be on left side, remove excessive white space so that the wing is approximately centered horizontally|
| **Application crashes on start** | Missing dependencies | Ensure all packages in `requirements.txt` are installed correctly |
| **PIL exceeds pixel size limit** | Image too large | change target scale from 1 to 10 |
| **KeyError: 'image_id'** | Images already measured before | delete files in the output dir, and restart app |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- CONTRIBUTING -->
## Contributing

Contributions are what make the open source community such an amazing place to learn, inspire, and create. Any contributions you make are **greatly appreciated**.

If you have a suggestion that would make this better, please fork the repo and create a pull request. You can also simply open an issue with the tag "enhancement".
Don't forget to give the project a star! Thanks again!

1. Fork the Project
2. Create your Feature Branch (`git checkout -b feature/AmazingFeature`)
3. Commit your Changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the Branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- LICENSE -->
## License

Distributed under the MIT License. See `LICENSE.txt` for more information.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- CONTACT -->
## Contact

Repository: [https://github.com/GuoYuHeJason/DSWingSpot](https://github.com/GuoYuHeJason/DSWingSpot)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- ACKNOWLEDGMENTS -->
## Acknowledgments

- [PyQt5](https://riverbankcomputing.com/software/pyqt/intro) - GUI framework
- [OpenCV](https://opencv.org/) - Computer vision library
- [NumPy](https://numpy.org/) - Numerical computing
- [Pandas](https://pandas.pydata.org/) - Data manipulation
- [Dlib](http://dlib.net/) - Machine learning and shape prediction
- [PyTorch](https://pytorch.org/) - Deep learning framework
- [Pillow](https://python-pillow.org/) - Image processing
- [Joblib](https://joblib.readthedocs.io/) - Parallel processing
- [U²-Net](https://github.com/xuebinqin/U-2-Net) - Background removal model
- [scikit-image](https://scikit-image.org/) - Image processing algorithms

<p align="right">(<a href="#readme-top">back to top</a>)</p>
