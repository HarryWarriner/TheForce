# TheForce offline analysis

Extract into the repository root, alongside controller/ and testing/. No firmware or controller changes. Python dependencies: numpy, pandas, scipy, matplotlib. Run from repository root:

    python -m pip install numpy pandas scipy matplotlib
    python -m analysis.generate_all_figures

Optional paths: `--data data/raw --out data/processed --figures figures/report`. `--data` may also point at a single complete session folder. Each session should retain the original filenames, including processed_data.csv (rename browser duplicate suffixes if needed). Individual modules can be run with `python -m analysis.threshold_analysis`, etc. No hardware needed. Tables are CSV, plots PDF and PNG. Raw inputs are read only. Use separate output paths for different datasets to avoid mixing old figures with new runs; existing output files of the same name are overwritten, and unavailable plots from earlier runs are not deleted. See analysis_notes_all.txt for missing prerequisites. Representative time-series and histograms may use the first eligible session; tables include all eligible sessions.

## Inputs and interpretation
- Daily labels: action_labels.csv. Guided tests: test_steps.csv start/end events; aborted steps excluded. Labels use the host elapsed clock; intervals are [start,end). Sample-level accuracy includes transitions and is not independent trial accuracy. The command matrix uses majority serial write during armed intervals, not robot receipt. Disarmed intervals are excluded. Inspect interval tables for repeatability and label quality.
- Sensor noise: explicitly stationary intervals, first second excluded. Calibration before/after: independent stationary hold, not fitting samples. Alignment validation: independent rigid-hand motion; calibration fit errors reported separately.
- Fusion: test 05 pitch-only jig holds, first second excluded; compares recorded fusion with bias-corrected gyro integration and gravity-based pitch. Reference is the manually specified jig angle, not continuous ground truth. Align physical reference to calibrated neutral and verify pitch sign. Yaw accuracy cannot be inferred. 
- Timing metrics use host parse timestamps, not acquisition timestamps. Host sample IDs do not measure sensor or radio loss. Processing time excludes other pipeline stages.
- Additional optional CSVs, placed inside relevant session folders (headers below). Enter only independently measured values. Communication counts must represent matching wireless transmissions and receptions, not host serial writes; latency_ms optional. Robot positions use +x right, +y forward. Trajectory script measures net displacement, not full path. Fail-safe manual pass/fail is not a measured stopping time.

    communication_measurements.csv: condition,sent_packets,received_packets,latency_ms
    trajectory_measurements.csv: direction,dx_m,dy_m,duration_s,rotation_deg
    failsafe_measurements.csv: action,manual_observation,stop_time_ms

The existing receiver logger captures serial lines, not packet counters; it cannot establish PDR without instrumented firmware. Manual measurements are optional and missing data are reported, not invented. No formal user generalisation, power measurement or automated video tracking is implemented.
