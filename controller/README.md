# Python Controller

## Config
Contains all the configuration variables, thresholds and serial communication settings.

## Serial Manager
Handles communication between the Python controller and the glove's ESP32. Receives IMU measurements, validates them and sends control commands back.

## Calibration
Goes through three stages of calibration:
- Static calibration - determines the gyroscope bias.
- Dynamic calibration - determines the relative mounting orientations of the IMUs.
- Zero calibration - establishes the initial hand orientation.

## Sensor Fusion
Combines accelerometer and gyroscope measurements to compensate for their individual weaknesses (Sensor Fusion).

    Gyroscope + Bias Compensation
                    +
    Accelerometer + Magnitude Validation
                    |
               Sensor Fusion
                    |
    Relative Finger Angles and Hand Roll, Pitch, Yaw

## Control Logic
Converts the processed IMU data into movement commands for the robot using angle thresholds and hysteresis. Also handles arming, disarming and safety conditions.

## Data Logger
Handles the collection and storage of experimental data. It does not directly affect the sensor fusion or control algorithms.

Stores:
- imu_data.csv
- processed_data.csv
- commands.csv
- events.csv
- metadata.json
- Calibration results

Saves recordings to the data/raw directory.

## Visualisation
Displays live IMU orientation measurements, calibration instructions, hand configuration and the current robot command. Also provides keyboard controls and a recalibration button.

## Main
Coordinates all the other files. Runs calibration, sensor fusion and control logic, whilst recording data and updating the visualisation.

Sends movement commands back to the glove's ESP32 through serial communication, which are then transmitted to the robot using ESP-NOW.