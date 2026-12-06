# Testing

Development tests use the Python controller. Embedded tests use standalone glove firmware; the terminal logger cannot stop the robot. Keep motors physically disconnected for sensing, command-only and radio tests. Follow the prompts and use an accessible physical cutoff for any permitted motion tests.

Run from the repository root with dependencies installed and Serial Monitor closed.

## Development

```powershell
python -m testing.development.runner --help
python -m testing.development.runner --test stationary --port COM10
python -m testing.development.runner --test threshold_validation --port COM10
```

Tests: stationary, gyro_calibration, coordinate_alignment, relative_orientation, sensor_fusion, threshold_validation. Additional legacy protocols remain selectable: control_accuracy, communication, failsafe, trajectory, daily_recordings, efficiency. The development daily protocol is a timed representative-use hold, not the separate labelled GUI mentioned in the old README (that source was not supplied).

Complete calibration, follow GUI prompts, Enter starts a step, P/F records observations and Space disarms. Output: `data/raw/<test>/<timestamp>/`.

## Embedded

```powershell
python -m testing.embedded.runner --help
python -m testing.embedded.runner --test control_accuracy --port COM10 --repeats 3
python -m testing.embedded.runner --test communication --port COM10 --receiver-port COM6
python -m testing.embedded.runner --test failsafe --port COM10
python -m testing.embedded.runner --test daily_recordings --port COM10 --minutes 15
python -m testing.embedded.runner --test efficiency --port COM10
python -m testing.embedded.radio_probe --receiver-port COM6 --condition "0.5 m LOS" --repeats 1
```

Output: `data/standalone/<test>/<timestamp>/`. Trajectory is retained as an unfinished protocol. Radio diagnostics require the diagnostic firmware; restore operating firmware afterwards. Ordinary receiver logs are not packet delivery evidence. Embedded telemetry is decimated; device and host timestamps differ.

## Analysis

```powershell
python -m analysis.embedded_analysis --root data/standalone --out figures/standalone
python -m analysis.plot_communication
```

Select individual firmware cohorts for directional accuracy, rather than pooling versions. Keep original threshold optimisation session splits. Old numbered recording folders remain supported by the supplied analysis updates; do not keep duplicate copies under the data roots.

## AI acknowledgement

These scripts were developed and reorganised using generative AI (ChatGPT, OpenAI) through author-directed prompting and iterative refinement.
