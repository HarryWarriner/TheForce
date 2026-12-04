import serial
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib.widgets import Button
from collections import deque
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

WINDOW = 200
UPDATE_MS = 50

ALPHA = 0.98
CALIBRATION_SAMPLES = 100

NUM_IMUS = 4

IMU_NAMES = [
    "Thumb",
    "Index Finger",
    "Middle Finger",
    
    "Back of Hand"
]

# ==========================================
# SERIAL CONNECTION
# ==========================================

ser = serial.Serial(PORT, BAUD, timeout=0.01)

time.sleep(2)
ser.reset_input_buffer()

print(f"Connected to ESP32 on {PORT}")

# ==========================================
# DATA STORAGE
# ==========================================

angles = np.zeros((NUM_IMUS, 3))
offsets = np.zeros((NUM_IMUS, 3))
gyro_bias = np.zeros((NUM_IMUS, 3))

data = [
    [deque(maxlen=WINDOW) for _ in range(3)]
    for _ in range(NUM_IMUS)
]

time_data = deque(maxlen=WINDOW)

valid_packets = 0
sample_count = 0

calibrating = True
calibration_data = []

serial_buffer = bytearray()

# ==========================================
# ANGLE CALCULATIONS
# ==========================================

def wrap_angle(angle):
    return (angle + 180) % 360 - 180


def accelerometer_angles(ax, ay, az):

    roll = math.degrees(
        math.atan2(ay, az)
    )

    pitch = math.degrees(
        math.atan2(
            -ax,
            math.sqrt(ay**2 + az**2)
        )
    )

    return roll, pitch


def calculate_angles(imu, values):

    ax, ay, az, gx, gy, gz = values

    # Remove stationary gyroscope bias
    gx -= gyro_bias[imu][0]
    gy -= gyro_bias[imu][1]
    gz -= gyro_bias[imu][2]

    # Calculate accelerometer orientation
    acc_roll, acc_pitch = accelerometer_angles(
        ax, ay, az
    )

    # Previous estimated orientation
    roll, pitch, yaw = angles[imu]

    # Convert to radians for Euler rate calculation
    r = math.radians(roll)
    p = math.radians(pitch)

    # Avoid division by zero near pitch = +/-90 degrees
    cos_p = math.cos(p)

    if abs(cos_p) < 0.01:
        cos_p = math.copysign(0.01, cos_p)

    tan_p = math.sin(p) / cos_p

    # Convert body-frame gyro rates to Euler angle rates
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

    # Gyroscope integration
    roll_gyro = roll + roll_rate * DT
    pitch_gyro = pitch + pitch_rate * DT
    yaw_gyro = yaw + yaw_rate * DT

    # Complementary filter
    roll_error = wrap_angle(acc_roll - roll_gyro)
    pitch_error = acc_pitch - pitch_gyro

    roll = roll_gyro + (1 - ALPHA) * roll_error
    pitch = pitch_gyro + (1 - ALPHA) * pitch_error

    # Yaw has no accelerometer reference
    yaw = yaw_gyro

    angles[imu] = [
        wrap_angle(roll),
        pitch,
        yaw
    ]

    # Orientation relative to calibration
    relative_angles = angles[imu] - offsets[imu]

    relative_angles[0] = wrap_angle(relative_angles[0])

    return relative_angles


# ==========================================
# CALIBRATION
# ==========================================

def calibrate(event=None):

    global calibrating
    global calibration_data

    calibrating = True
    calibration_data = []

    status_text.set_text(
        "Calibrating... Keep your hand still."
    )

    status_text.set_color("orange")

    print("Calibrating. Keep your hand still.")


def finish_calibration():

    global calibrating
    global sample_count

    samples = np.array(calibration_data)

    # Average stationary sensor readings
    averages = np.mean(samples, axis=0)

    for imu in range(NUM_IMUS):

        ax, ay, az, gx, gy, gz = averages[imu]

        # Store gyroscope bias
        gyro_bias[imu] = [gx, gy, gz]

        # Initialise orientation using gravity
        roll, pitch = accelerometer_angles(
            ax, ay, az
        )

        angles[imu] = [roll, pitch, 0]

        # Set current orientation as zero
        offsets[imu] = angles[imu].copy()

        for channel in range(3):
            data[imu][channel].clear()

    time_data.clear()
    sample_count = 0

    calibrating = False

    status_text.set_text("Calibrated - Receiving IMU data")
    status_text.set_color("green")

    print("Calibration complete")


# ==========================================
# GRAPH SETUP
# ==========================================

fig, axes = plt.subplots(
    2, 2,
    figsize=(14, 9)
)

fig.suptitle(
    "Robotic Glove - Live IMU Orientation",
    fontsize=16
)

plots = []

for imu, ax in enumerate(axes.flat):

    lines = [
        ax.plot(
            [],
            [],
            color="red",
            label="Roll (X)",
            linewidth=1.5
        )[0],

        ax.plot(
            [],
            [],
            color="green",
            label="Pitch (Y)",
            linewidth=1.5
        )[0],

        ax.plot(
            [],
            [],
            color="blue",
            label="Yaw (Z)",
            linewidth=1.5
        )[0]
    ]

    ax.set_title(IMU_NAMES[imu])

    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Angle (degrees)")

    ax.set_xlim(0, WINDOW / SAMPLE_RATE)
    ax.set_ylim(-180, 180)

    ax.set_yticks(
        [-180, -135, -90, -45, 0, 45, 90, 135, 180]
    )

    ax.axhline(
        0,
        color="grey",
        linestyle="--",
        alpha=0.5
    )

    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper left")

    plots.append((ax, lines))


# ==========================================
# CALIBRATION BUTTON
# ==========================================

plt.tight_layout(
    rect=[0, 0.09, 1, 0.95]
)

button_ax = fig.add_axes(
    [0.40, 0.025, 0.20, 0.045]
)

calibration_button = Button(
    button_ax,
    "Recalibrate"
)

calibration_button.on_clicked(calibrate)

status_text = fig.text(
    0.02,
    0.04,
    "Calibrating... Keep your hand still.",
    color="orange",
    fontsize=10
)

# ==========================================
# PROCESS SERIAL PACKET
# ==========================================

def process_packet(raw):

    global valid_packets
    global sample_count

    try:

        raw = raw.decode(
            "utf-8",
            errors="ignore"
        ).strip()

        raw = raw.strip("'\"")

        values = [float(v) for v in raw.split(",")]

        if len(values) != 24:
            return

        if not np.all(np.isfinite(values)):
            return

    except ValueError:
        return

    valid_packets += 1

    values = np.array(values).reshape(NUM_IMUS, 6)

    # Collect stationary calibration readings
    if calibrating:

        calibration_data.append(values)

        if len(calibration_data) >= CALIBRATION_SAMPLES:
            finish_calibration()

        return

    # Calculate sample time
    sample_time = sample_count * DT

    time_data.append(sample_time)
    sample_count += 1

    # Calculate angles for each IMU
    for imu in range(NUM_IMUS):

        relative_angles = calculate_angles(
            imu,
            values[imu]
        )

        for channel in range(3):

            data[imu][channel].append(
                relative_angles[channel]
            )


# ==========================================
# LIVE GRAPH UPDATE
# ==========================================

def update(frame):

    try:

        # Read available bytes without blocking
        waiting = ser.in_waiting

        if waiting:

            serial_buffer.extend(
                ser.read(waiting)
            )

        # Process complete CSV lines only
        while b"\n" in serial_buffer:

            raw, _, remaining = serial_buffer.partition(
                b"\n"
            )

            serial_buffer[:] = remaining

            process_packet(raw)

    except serial.SerialException as e:

        print("Serial error:", e)
        plt.close(fig)

        return []

    artists = []

    times = list(time_data)

    for imu, (ax, lines) in enumerate(plots):

        for channel, line in enumerate(lines):

            y = list(data[imu][channel])

            line.set_data(times, y)

            artists.append(line)

        # Scroll along the time axis
        if times:

            end_time = max(
                WINDOW / SAMPLE_RATE,
                times[-1]
            )

            start_time = max(
                0,
                end_time - WINDOW / SAMPLE_RATE
            )

            ax.set_xlim(
                start_time,
                end_time
            )

    return artists


# ==========================================
# START ANIMATION
# ==========================================

ani = FuncAnimation(
    fig,
    update,
    interval=UPDATE_MS,
    blit=False,
    cache_frame_data=False
)

try:

    plt.show()

finally:

    ser.close()
    print("Serial connection closed")