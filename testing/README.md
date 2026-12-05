# TheForce guided testing

Extract the `testing` directory into the repository root next to `controller`. No replacement controller or firmware is included. Requires the Phase 1 controller with the interfaces in the original ZIP and its Python dependencies.

From the repository root in the active virtual environment:

```
python -m testing.01_stationary --port COM10
python -m testing.11_daily_recording --port COM10 --minutes 15
python -m testing.04_relative_orientation --port COM10 --repeats 2
```

Complete the normal three-stage calibration. The test prompt is above the normal status line. Prepare the indicated pose/setup BEFORE pressing Enter. Enter starts the timed step (or a manual step); timed steps end automatically, Enter can end early. For manual steps Enter ends the step. P/F records your subjective pass/fail after a step; Enter records not assessed and advances. The next step does not start until Enter again. M saves a marker; Space stops/disarms. Close the window to finish. For recalibration steps the program starts calibration and ends when it succeeds. Record failed attempts rather than discarding them. Initial calibration is included in logs; tests 2 and 3 additionally repeat calibration. Static bias evaluation uses independent hold data; use the raw gyro and corrected gyro on the same independent hold.

Motion is blocked by default. For tests 7, 9, 10 or 11 only, `--allow-motion` permits E to arm manually in an active step; each step begins and ends disarmed. Keep motors physically disabled for sensing tests and communication tests. For command-only testing, disconnect motor power and use --allow-motion to allow command generation. For actual movement use low speed, clear floor, accessible physical power cutoff, verify STOP independently first. Fail-safe tests require manual intervention; keep wheels raised for initial trials. Do not rely on this test runner as a safety system. For the recalibration fail-safe use the UI button during the active manual step. Do not disconnect the computer USB serial cable for sensor-stream interruption unless willing to terminate the run; use a controlled firmware interruption if possible. For the before-arming test do not press E. For trajectory tests the 2-second window is a logging window, not a guaranteed 2-second motor actuation; use video to measure actual motion duration. For daily usage leave disarmed for sensing-only or arm once in the active step for normal control.

## Files

All sessions go to `data/raw/<test>/<timestamp>/` using the controller's existing logger. `test_steps.csv` records labelled start/end/aborted and observation events with the same elapsed clock. `test_protocol.json` stores planned steps. Timed steps label intended poses, not independently measured ground truth; exclude transition periods or annotate with M/video. Raw files include data between steps and calibration. Use start/end events to segment. Keep independent angle jig readings and video measurements alongside each session. Tests 7/9/10/11 with motion permission still require manual arming with an open hand before closing it. Test 7 randomises order (seed configurable). Test 5 uses pitch reference holds, not continuous ground truth; align the jig to the controller's zero and verify sign. Test 6's partial pose label is an operator intention, not a measured angle. Test 12 records existing processing_ms, not CPU utilisation or energy.

Optional receiver capture (second terminal, different COM port, close Arduino Serial Monitor):

```
python -m testing.receiver_logger --port COM6 --output data/receiver_run01.csv
```

This records printed lines only; the existing robot firmware prints command changes, NOT every wireless packet. Test 8 is a distance/condition recording protocol, not an automatic packet delivery measurement. True packet delivery ratio requires sender/receiver counters or sequence IDs in firmware. End-to-end latency and physical trajectories require synchronised video or separate instrumentation. Host parse timestamps cannot establish exact sensor acquisition jitter. No offline analysis scripts or fabricated measurements are included.
