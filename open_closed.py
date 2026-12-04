import serial
import numpy as np
import math
import time

# ==========================================
# CONFIGURATION
# ==========================================

PORT = "COM10"
BAUD = 115200

SAMPLE_RATE = 50
DT = 1.0 / SAMPLE_RATE
ALPHA = 0.98

NUM_IMUS = 4
CALIBRATION_SAMPLES = 100

THUMB = 0
INDEX = 1
MIDDLE = 2
HAND = 3

CLOSED_THRESHOLD = 75
OPEN_THRESHOLD = 35

# Number of consecutive samples required
# before confirming a gesture
CONFIRM_SAMPLES = 5

# ==========================================
# SERIAL CONNECTION
# ==========================================

ser = serial.Serial(PORT, BAUD, timeout=1)

time.sleep(2)
ser.reset_input_buffer()

# ==========================================
# VARIABLES
# ==========================================

angles = np.zeros((NUM_IMUS, 3))
offsets = np.zeros((NUM_IMUS, 3))
gyro_bias = np.zeros((NUM_IMUS, 3))

last_state = None
candidate_state = None
state_count = 0

# ==========================================
# READ IMU DATA
# ==========================================

def read_imus():

    try:
        raw = ser.readline().decode(
            "utf-8", errors="ignore"
        ).strip()

        raw = raw.strip("'\"")

        values = [float(v) for v in raw.split(",")]

        if len(values) != 24:
            return None

        if not np.all(np.isfinite(values)):
            return None

        return np.array(values).reshape(NUM_IMUS, 6)

    except ValueError:
        return None


# ==========================================
# ANGLE CALCULATIONS
# ==========================================

def wrap_angle(angle):
    return (angle + 180) % 360 - 180

def relative_angle(finger_angle, hand_angle):
    return wrap_angle(finger_angle - hand_angle)

def accelerometer_angles(ax, ay, az):

    roll = math.degrees(
        math.atan2(ay, az)
    )

    pitch = math.degrees(
        math.atan2(-ax, math.sqrt(ay**2 + az**2))
    )

    return roll, pitch


def calculate_angles(imu, values):

    ax, ay, az, gx, gy, gz = values

    gx, gy, gz = (
        np.array([gx, gy, gz]) - gyro_bias[imu]
    )

    acc_roll, acc_pitch = accelerometer_angles(
        ax, ay, az
    )

    roll, pitch, yaw = angles[imu]

    r = math.radians(roll)
    p = math.radians(pitch)

    cos_p = math.cos(p)

    if abs(cos_p) < 0.01:
        cos_p = math.copysign(0.01, cos_p)

    tan_p = math.sin(p) / cos_p

    roll_rate = (
        gx
        + gy * math.sin(r) * tan_p
        + gz * math.cos(r) * tan_p
    )

    pitch_rate = (
        gy * math.cos(r)
        - gz * math.sin(r)
    )

    yaw_rate = (
        gy * math.sin(r) / cos_p
        + gz * math.cos(r) / cos_p
    )

    roll_gyro = roll + roll_rate * DT
    pitch_gyro = pitch + pitch_rate * DT

    roll = roll_gyro + (1 - ALPHA) * wrap_angle(
        acc_roll - roll_gyro
    )

    pitch = pitch_gyro + (1 - ALPHA) * (
        acc_pitch - pitch_gyro
    )

    yaw += yaw_rate * DT

    angles[imu] = [wrap_angle(roll), pitch, yaw]

    relative = angles[imu] - offsets[imu]
    relative[0] = wrap_angle(relative[0])

    return relative


# ==========================================
# CALIBRATION
# ==========================================

def calibrate():

    print("Hold your hand open and still...")
    print("Calibrating...")

    samples = []

    while len(samples) < CALIBRATION_SAMPLES:

        values = read_imus()

        if values is not None:
            samples.append(values)

    averages = np.mean(samples, axis=0)

    for imu in range(NUM_IMUS):

        ax, ay, az, gx, gy, gz = averages[imu]

        gyro_bias[imu] = [gx, gy, gz]

        roll, pitch = accelerometer_angles(
            ax, ay, az
        )

        angles[imu] = [roll, pitch, 0]
        offsets[imu] = angles[imu].copy()

    print("Calibration complete!\n")


# ==========================================
# GESTURE DETECTION
# ==========================================

def detect_gesture(index_x, middle_x):

    fingers = [index_x, middle_x]

    if all(x > CLOSED_THRESHOLD for x in fingers):
        return "HAND_CLOSED"

    if all(-OPEN_THRESHOLD <= x <= OPEN_THRESHOLD
           for x in fingers):
        return "HAND_OPEN"

    return "HAND_UNKNOWN"


# ==========================================
# MAIN LOOP
# ==========================================

try:

    calibrate()

    while True:

        values = read_imus()

        if values is None:
            continue

        orientations = np.array([
            calculate_angles(imu, values[imu])
            for imu in range(NUM_IMUS)
        ])

        # Individual IMU X angles
        hand_x = orientations[HAND][0]
        index_x = orientations[INDEX][0]
        middle_x = orientations[MIDDLE][0]

        # Finger angles relative to the hand
        index_relative = relative_angle(index_x, hand_x)
        middle_relative = relative_angle(middle_x, hand_x)

        # Detect gesture using relative angles
        state = detect_gesture(
            index_relative,
            middle_relative
        )

        # Confirm gesture over consecutive samples
        if state == candidate_state:
            state_count += 1
        else:
            candidate_state = state
            state_count = 1

        if state_count >= CONFIRM_SAMPLES:

            if state != last_state:

                print(
                    f"{state} | "
                    f"Hand: {hand_x:.1f}° | "
                    f"Index Relative: {index_relative:.1f}° | "
                    f"Middle Relative: {middle_relative:.1f}°"
                )

                last_state = state

except KeyboardInterrupt:

    print("\nStopping...")

finally:

    ser.close()