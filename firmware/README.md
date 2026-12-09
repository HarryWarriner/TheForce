# Firmware

This directory contains the Arduino firmware used during the
development, testing and operation of the glove and omnidirectional
robot.

## Directory Structure

| Directory           | Description                                                                                                                                       |
|---------------------|---------------------------------------------------------------------------------------------------------------------------------------------------|
| `glove/`            | Original glove firmware used with the Python-based controller during development.                                                                 |
| `glove_standalone/` | Final glove firmware, handling sensor acquisition, calibration, sensor fusion, control logic and wireless communication directly on the ESP32-S3. |
| `robot/`            | Robot firmware responsible for receiving wireless commands and controlling the three omnidirectional wheels.                                      |
| `radio_probe/`      | Diagnostic sender and receiver firmware used to evaluate ESP-NOW communication reliability.                                                       |

## Final System

Normal operation requires only the `glove_standalone/` and `robot/`
firmware. The system operates independently without requiring a computer
or Python controller.

The remaining firmware is retained for experimental reproducibility and
to document the development process.
