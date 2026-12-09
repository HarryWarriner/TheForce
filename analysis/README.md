# Experimental Analysis

This directory contains the Python scripts used to analyse the experimental recordings and evaluate the glove and omnidirectional robot.

## Reproducing the Results

Install the required dependencies from the repository root:

```powershell
python -m pip install -r requirements.txt
```

Run the complete analysis:

```powershell
python -m analysis.reproduce_report --out figures/reproduced
```

This generates the experimental figures, numerical results and supporting tables in `figures/reproduced/`. If the directory already exists, a new numbered directory is created.

No hardware is required, and the original recordings in `data/` are not modified.

See [REPRODUCE_REPORT.md](../REPRODUCE_REPORT.md) for further details.

## Analysis Scripts

| Script | Description |
|---|---|
| `reproduce_report.py` | Runs the complete analysis pipeline and performs additional analysis and plotting. |
| `core.py` | Shared experimental analysis and plotting functions. |
| `run_analysis.py` | Runs the core experimental analyses. |
| `dataset_selection.py` | Selects recordings for analysis. |
| `dataset_coverage.py` | Calculates recording duration and dataset coverage. |
| `accelerometer_analysis.py` | Analyses acceleration magnitude and gravity correction. |
| `daily_recordings.py` | Evaluates hand configuration agreement during extended recordings. |
| `embedded_analysis.py` | Evaluates standalone controller performance. |
| `extended_commands.py` | Compares intended actions with recorded movement commands. |
| `threshold_optimisation.py` | Evaluates hand configuration thresholds. |
| `generate_report_figures.py` | Generates the main report figures. |
| `plot_appendix_figures.py` | Generates supplementary figures. |
| `plot_communication.py` | Generates wireless communication figures. |

## Figure Generation

Figure styling is defined within the individual analysis scripts using Matplotlib. Colours, labels, font sizes and figure dimensions can be edited directly in the corresponding script.

The reproduction script also generates additional figures, including the retrospective directional confusion matrix (`direction_replay.pdf`).

All generated figures and processed results are stored within the reproduction output directory.

## Interpretation

Original and retrospectively corrected directional control results are analysed separately. Hand configuration agreement and movement command agreement are also evaluated independently.

Command agreement measures the controller's recorded output against the intended action, rather than the physical accuracy of the robot's movement.

