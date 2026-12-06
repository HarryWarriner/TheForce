# Offline analysis

Run from the repository root after installing numpy, pandas, scipy and matplotlib. No hardware is needed. Scripts read original recordings and write CSV metrics and PDF/PNG plots. Do not overwrite frozen report outputs without keeping a snapshot; old plots may remain if a later run has no eligible data.

| Modules | Investigation |
|---|---|
| `core`, `run_analysis`, `generate_report_figures` | Common infrastructure and figure generation |
| `sensor_noise`, `sampling_analysis`, `calibration_analysis`, `alignment_analysis` | Acquisition and calibration |
| `orientation_analysis`, `fusion_comparison`, `accelerometer_analysis` | Orientation and acceleration |
| `threshold_analysis`, `threshold_optimisation`, `command_accuracy` | Rule-based control |
| `communication_analysis`, `plot_communication`, `efficiency_analysis`, `failsafe_analysis`, `trajectory_analysis` | System evaluation (trajectory not completed) |
| `dataset_summary`, `dataset_coverage` | Dataset totals and temporal coverage |

```powershell
python -m analysis.run_analysis
python -m analysis.generate_report_figures
python -m analysis.accelerometer_analysis
python -m analysis.dataset_coverage
```

Shared analyses are implemented in `core.py` and run through `run_analysis.py`. Run all tasks (default), or select a single task with `--task`, for example:

```powershell
python -m analysis.run_analysis --task dataset_summary
python -m analysis.run_analysis --task sensor_noise
python -m analysis.run_analysis --help
```

The shared runner accepts `--data data/raw --out data/processed --figures figures/report`. Task names in the table above refer to functions in `core.py` except for the separately runnable modules (`accelerometer_analysis`, `threshold_optimisation`, `plot_communication`, `dataset_coverage`, `generate_report_figures`). The report generator overlaps with the shared runner; run it when you specifically need report plots and supporting metrics. The report generator accepts `--data` and `--out`; optional `--session`, `--start`, `--end` select representative plot excerpts. Check `--help` per script.

## Reproduce the original threshold validation

Preserve the three original held-out daily sessions and the original controlled development recordings. The reported grid search used 15,023 development samples and 15,541 validation samples, 1° increments, minimum 15° separation, false-closed weight 5. Use the original session split recorded in `figures/report/threshold_optimisation/session_split.csv`; later daily recordings should not silently change the original experiment. Example command using the three original held-out sessions:

```powershell
python -m analysis.threshold_optimisation --validation 20261204T225422_804748Z --validation 20261204T230339_992561Z --validation 20261204T231020_158241Z --out figures/reproduction/threshold
```

If later data are present, use a separate input snapshot (`--data`) containing only the original sessions. The selected thresholds were 35°/80°. Report original development-set and held-out results separately.

## Embedded analysis

```powershell
python -m analysis.embedded_analysis --root data/standalone --out figures/standalone
python -m analysis.plot_communication
```

The first command recursively searches recorded processed data. Its combined command accuracy is not a valid single-firmware result when multiple cohorts are present. Generate directional cohort outputs separately as documented in [data](../data/README.md). Preserve the retrospective correction outputs as a distinct replay, not an independent experiment.

## Interpretation

- Stationary gyro RMSE uses independent validation holds, alignment NRMSE uses independent rigid-hand intervals; fitting error is separate.
- Fusion uses nominal pitch reference holds, excluding the first second; no continuous dynamic ground truth or yaw reference.
- Host parsing intervals do not establish device acquisition jitter. Embedded processing timing excludes acquisition and communication.
- Radio PDR is diagnostic sequence delivery, not physical robot control reliability. Manual fail-safe observations are not physical stop latency.
- Missing inputs are not fabricated; inspect notes and session tables. The proposed trajectory analysis remains unused.

Output locations are documented in [figures](../figures/) and [data](../data/).

## AI Acknowledgement

The scripts within this directory were developed using generative AI (ChatGPT, OpenAI), through author-directed prompting and iterative refinement. See the main repository README for further details.
