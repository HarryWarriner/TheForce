"""
3dGlove.py

ESP32 + TCA9548A + 4 MPU6050 sensors

ESP32 sensor order:
    Channel 0 = Index
    Channel 1 = Middle
    Channel 2 = Thumb
    Channel 3 = Hand

Each sensor sends:
    AX, AY, AZ (g)
    GX, GY, GZ (degrees/second)

Controls:
    C = Recalibrate glove
    R = Reset camera
"""

import argparse
import csv
import math
import threading
import time

from datetime import datetime
from pathlib import Path

import numpy as np
import serial

from vpython import (
    canvas,
    vector,
    cylinder,
    sphere,
    color,
    rate,
    label,
    wtext,
    button,
)


# ============================================================
# CONFIGURATION
# ============================================================

RAW_NAMES = (
    "index",
    "middle",
    "thumb",
    "hand",
)

NAMES = (
    "hand",
    "thumb",
    "index",
    "middle",
)

REORDER = [3, 2, 0, 1]

SENSOR_CHANNELS = {
    "hand": 3,
    "thumb": 2,
    "index": 0,
    "middle": 1,
}

SNAPSHOT_FILE = Path("glove_snapshots.csv")

CAMERA_FORWARD = vector(-1.5, -1.4, -1.7)

ACCEL_GAIN = 1.7

BEND_DEADZONE = math.radians(3)

MAX_BEND = math.radians(90)

BEND_SMOOTHING = 0.3

CALIBRATION_SAMPLES = 50


# ============================================================
# SENSOR MOUNTING ROTATIONS
# ============================================================

ROT_0 = np.array([
    [1., 0., 0.],
    [0., 1., 0.],
    [0., 0., 1.]
])

ROT_90 = np.array([
    [0., -1., 0.],
    [1.,  0., 0.],
    [0.,  0., 1.]
])

ROT_NEG_90 = np.array([
    [ 0., 1., 0.],
    [-1., 0., 0.],
    [ 0., 0., 1.]
])

ROT_180 = np.array([
    [-1.,  0., 0.],
    [ 0., -1., 0.],
    [ 0.,  0., 1.]
])

# Finger IMUs: orange square facing left
# Hand IMU: orange square facing wrist

SENSOR_ROTATION = {
    "hand":   ROT_90,
    "thumb":  ROT_0,
    "index":  ROT_0,
    "middle": ROT_0,
}


# ============================================================
# FINGER CONFIGURATION
# ============================================================

# Change these if a finger does not move correctly.
#
# X axis = [1., 0., 0.]
# Y axis = [0., 1., 0.]
# Z axis = [0., 0., 1.]

FINGER_AXES = {
    "thumb":  np.array([1., 0., 0.]),
    "index":  np.array([1., 0., 0.]),
    "middle": np.array([1., 0., 0.]),
}

# Change 1 to -1 to reverse finger movement.

FINGER_SIGN = {
    "thumb":  1,
    "index":  1,
    "middle": 1,
}

# Increase if a finger does not bend enough.

FINGER_GAIN = {
    "thumb":  1.0,
    "index":  1.0,
    "middle": 1.0,
}


# ============================================================
# QUATERNION FUNCTIONS
# ============================================================

def norm(v):

    v = np.asarray(v, dtype=float)

    magnitude = np.linalg.norm(v)

    if magnitude < 1e-9:
        return v

    return v / magnitude


def qmul(a, b):

    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b

    return np.array([
        w1*w2 - x1*x2 - y1*y2 - z1*z2,
        w1*x2 + x1*w2 + y1*z2 - z1*y2,
        w1*y2 - x1*z2 + y1*w2 + z1*x2,
        w1*z2 + x1*y2 - y1*x2 + z1*w2,
    ])


def qconj(q):

    return q * np.array([1., -1., -1., -1.])


def rotate(q, v):

    return qmul(
        qmul(q, np.array([0., *v])),
        qconj(q)
    )[1:]


def qaxis(axis, angle):

    axis = norm(axis)

    return np.array([
        math.cos(angle / 2),
        *(axis * math.sin(angle / 2))
    ])


def qfrom_two(a, b):

    a = norm(a)
    b = norm(b)

    d = np.clip(np.dot(a, b), -1., 1.)

    if d < -0.9999:

        axis = np.cross(a, [1., 0., 0.])

        if np.linalg.norm(axis) < 0.1:
            axis = np.cross(a, [0., 1., 0.])

        return qaxis(norm(axis), math.pi)

    return norm(np.array([
        1 + d,
        *np.cross(a, b)
    ]))


def identity():

    return np.array([1., 0., 0., 0.])


def signed_twist(q, axis):

    q = norm(q)
    axis = norm(axis)

    if q[0] < 0:
        q = -q

    projected = np.dot(q[1:], axis)

    angle = 2 * math.atan2(
        projected,
        q[0]
    )

    return angle


# ============================================================
# IMU ORIENTATION FILTER
# ============================================================

class IMU:

    def __init__(self):

        self.q = identity()

        self.initialized = False

        self.bias = np.zeros(3)

    def reset(self, accel, gyro_bias, orientation=None):

        self.bias = np.asarray(
            gyro_bias,
            dtype=float
        )

        if orientation is None:

            self.q = qfrom_two(
                norm(accel),
                np.array([0., 0., 1.])
            )

        else:

            self.q = norm(orientation.copy())

        self.initialized = True

    def update(self, a, g, dt):

        a = np.asarray(a, dtype=float)
        g = np.asarray(g, dtype=float)

        if not np.all(np.isfinite(a)):
            return

        if not np.all(np.isfinite(g)):
            return

        if not self.initialized:

            if np.linalg.norm(a) < 0.3:
                return

            self.reset(a, np.zeros(3))

        # Remove remaining gyroscope bias
        omega = np.radians(g - self.bias)

        # Integrate angular velocity
        angle = np.linalg.norm(omega) * dt

        if angle > 1e-9:

            self.q = norm(
                qmul(
                    self.q,
                    qaxis(omega, angle)
                )
            )

        # Accelerometer tilt correction
        amag = np.linalg.norm(a)

        if 0.75 < amag < 1.25:

            measured = norm(a)

            expected = norm(
                rotate(
                    qconj(self.q),
                    np.array([0., 0., 1.])
                )
            )

            error = np.cross(
                measured,
                expected
            )

            error_magnitude = np.linalg.norm(error)

            if error_magnitude > 1e-8:

                # IMPORTANT:
                # Positive correction, not negative.

                correction = qaxis(
                    error / error_magnitude,
                    min(
                        error_magnitude
                        * ACCEL_GAIN
                        * dt,
                        0.08
                    )
                )

                self.q = norm(
                    qmul(self.q, correction)
                )


# ============================================================
# SERIAL READER
# ============================================================

class SerialReader:

    def __init__(self, port, baud):

        self.ser = serial.Serial(
            port,
            baud,
            timeout=0.1
        )

        self.lock = threading.Lock()

        self.latest = None
        self.running = True
        self.count = 0

        time.sleep(2)

        self.ser.reset_input_buffer()

        self.thread = threading.Thread(
            target=self.read_loop,
            daemon=True
        )

        self.thread.start()

    def read_loop(self):

        while self.running:

            try:

                line = (
                    self.ser.readline()
                    .decode("ascii", errors="ignore")
                    .strip()
                )

                if not line:
                    continue

                parts = line.split(",")

                if len(parts) != 24:
                    continue

                try:

                    values = np.array(
                        [float(p) for p in parts],
                        dtype=float
                    )

                except ValueError:
                    continue

                if not np.all(np.isfinite(values)):
                    continue

                raw = values.reshape(4, 6)

                reordered = raw[REORDER, :].copy()

                with self.lock:

                    self.latest = (
                        time.monotonic(),
                        reordered
                    )

                    self.count += 1

            except (serial.SerialException, OSError) as e:

                print("Serial error:", e)

                self.running = False

                break

    def take(self):

        with self.lock:

            if self.latest is None:
                return None

            timestamp, measurements = self.latest

            return timestamp, measurements.copy()

    def close(self):

        self.running = False

        if self.ser.is_open:
            self.ser.close()


# ============================================================
# SENSOR TRANSFORMATION
# ============================================================

def transform_measurements(measurements):

    corrected = np.zeros_like(measurements)

    for i, name in enumerate(NAMES):

        rotation = SENSOR_ROTATION[name]

        corrected[i, :3] = (
            rotation @ measurements[i, :3]
        )

        corrected[i, 3:] = (
            rotation @ measurements[i, 3:]
        )

    return corrected


# ============================================================
# VPYTHON HELPERS
# ============================================================

def vp(v):

    return vector(
        float(v[0]),
        float(v[1]),
        float(v[2])
    )


def make_table(measurements, bends):

    rows = []

    for i, name in enumerate(NAMES):

        ax, ay, az, gx, gy, gz = measurements[i]

        if name == "hand":

            bend_text = "-"

        else:

            bend_text = (
                f"{math.degrees(bends.get(name, 0)):+.1f}"
            )

        rows.append(
            "<tr>"
            f"<td>{name.capitalize()}</td>"
            f"<td>{ax:+.3f}</td>"
            f"<td>{ay:+.3f}</td>"
            f"<td>{az:+.3f}</td>"
            f"<td>{gx:+.2f}</td>"
            f"<td>{gy:+.2f}</td>"
            f"<td>{gz:+.2f}</td>"
            f"<td>{bend_text}</td>"
            "</tr>"
        )

    return (
        '<table style="border-collapse:collapse;'
        'font-family:monospace;'
        'font-size:14px;'
        'text-align:right;" '
        'cellpadding="8" border="1">'
        "<thead><tr>"
        "<th>Sensor</th>"
        "<th>AX (g)</th>"
        "<th>AY (g)</th>"
        "<th>AZ (g)</th>"
        "<th>GX (deg/s)</th>"
        "<th>GY (deg/s)</th>"
        "<th>GZ (deg/s)</th>"
        "<th>Bend (deg)</th>"
        "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


# ============================================================
# MAIN
# ============================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--port",
        required=True,
        help="ESP32 serial port, e.g. COM10"
    )

    parser.add_argument(
        "--baud",
        type=int,
        default=115200
    )

    args = parser.parse_args()

    reader = SerialReader(
        args.port,
        args.baud
    )

    filters = [IMU() for _ in range(4)]

    baseline = [
        identity()
        for _ in range(4)
    ]

    bends = {
        "thumb": 0.,
        "index": 0.,
        "middle": 0.,
        "ring": 0.,
        "little": 0.,
    }

    calibrated = False

    calibrating = True

    calibration_buffer = []

    last_seq = None
    last_sample_time = None
    last_good_time = time.monotonic()

    snapshot_count = 0

    # --------------------------------------------------------
    # CANVAS
    # --------------------------------------------------------

    scene = canvas(
        title="ESP32 Glove - Live 3D Viewer",
        width=1100,
        height=650,
        background=vector(0.055, 0.08, 0.12)
    )

    scene.autoscale = False

    scene.forward = CAMERA_FORWARD
    scene.center = vector(0, 0, 0.3)
    scene.range = 3.3

    scene.userspin = True
    scene.userzoom = True
    scene.userpan = True

    # --------------------------------------------------------
    # LIVE TABLE
    # --------------------------------------------------------

    scene.append_to_caption(
        "\n\nLIVE CORRECTED IMU SENSOR DATA\n\n"
    )

    table_display = wtext(
        text="Waiting for IMU data..."
    )

    scene.append_to_caption("\n\n")

    # --------------------------------------------------------
    # CALIBRATION
    # --------------------------------------------------------

    def start_calibration(evt=None):

        nonlocal calibrated
        nonlocal calibrating

        calibrated = False
        calibrating = True

        calibration_buffer.clear()

        for name in bends:
            bends[name] = 0.

        calibration_status.text = (
            "Keep your hand flat and still..."
        )

        print("Starting calibration.")

    def finish_calibration():

        nonlocal calibrated
        nonlocal calibrating

        averaged = np.mean(
            calibration_buffer,
            axis=0
        )

        # Establish a common orientation reference.
        # Assumes all corrected IMUs are approximately
        # aligned when the hand is flat.

        common_q = qfrom_two(
            norm(averaged[0, :3]),
            np.array([0., 0., 1.])
        )

        for i in range(4):

            accel = averaged[i, :3]
            gyro_bias = averaged[i, 3:]

            # Align each measured gravity vector while
            # retaining the common heading convention.

            tilt_correction = qfrom_two(
                norm(accel),
                norm(averaged[0, :3])
            )

            initial_q = norm(
                qmul(
                    common_q,
                    tilt_correction
                )
            )

            filters[i].reset(
                accel,
                gyro_bias,
                initial_q
            )

            baseline[i] = filters[i].q.copy()

        for name in bends:
            bends[name] = 0.

        calibrated = True
        calibrating = False

        calibration_buffer.clear()

        calibration_status.text = (
            "Calibration complete."
        )

        print("Calibration complete.")

    button(
        text="Recalibrate Glove",
        bind=start_calibration
    )

    scene.append_to_caption("   ")

    calibration_status = wtext(
        text="Keep your hand flat and still..."
    )

    scene.append_to_caption("\n\n")

    # --------------------------------------------------------
    # SNAPSHOT CONTROLS
    # --------------------------------------------------------

    def take_snapshot(evt):

        nonlocal snapshot_count

        item = reader.take()

        if item is None:

            snapshot_status.text = "No IMU data yet."

            return

        sample_time, measurements = item

        if time.monotonic() - sample_time > 2:

            snapshot_status.text = "IMU data is stale."

            return

        timestamp = datetime.now().isoformat(
            timespec="milliseconds"
        )

        next_snapshot = snapshot_count + 1

        try:

            write_header = (
                not SNAPSHOT_FILE.exists()
                or SNAPSHOT_FILE.stat().st_size == 0
            )

            with SNAPSHOT_FILE.open(
                "a",
                newline="",
                encoding="utf-8"
            ) as file:

                writer = csv.writer(file)

                if write_header:

                    writer.writerow([
                        "snapshot",
                        "timestamp",
                        "sensor",
                        "channel",
                        "ax_g",
                        "ay_g",
                        "az_g",
                        "gx_dps",
                        "gy_dps",
                        "gz_dps"
                    ])

                for i, name in enumerate(NAMES):

                    writer.writerow([
                        next_snapshot,
                        timestamp,
                        name,
                        SENSOR_CHANNELS[name],
                        *measurements[i]
                    ])

            snapshot_count = next_snapshot

            snapshot_status.text = (
                f"Snapshot {snapshot_count} saved!"
            )

            print(
                f"Snapshot saved to "
                f"{SNAPSHOT_FILE.resolve()}"
            )

        except OSError as e:

            snapshot_status.text = "Snapshot save failed."

            print("CSV error:", e)

    button(
        text="Take Snapshot",
        bind=take_snapshot
    )

    scene.append_to_caption("   ")

    snapshot_status = wtext(
        text="No snapshots taken."
    )

    scene.append_to_caption("\n\n")

    # --------------------------------------------------------
    # STATUS LABEL
    # --------------------------------------------------------

    status = label(
        pos=vector(0, -2.5, 0),
        text="Waiting for serial data...",
        box=False,
        color=color.white,
        height=13
    )

    # --------------------------------------------------------
    # GLOVE GEOMETRY
    # --------------------------------------------------------

    joints = {
        "thumb": (
            np.array([-0.85, -0.25, 0.]),
            np.array([-0.75, 0.6, 0.])
        ),
        "index": (
            np.array([-0.43, 0.7, 0.]),
            np.array([0., 1., 0.])
        ),
        "middle": (
            np.array([0.28, 0.75, 0.]),
            np.array([0., 1., 0.])
        ),
        "ring": (
            np.array([0.76, 0.58, 0.]),
            np.array([0., 1., 0.])
        ),
        "little": (
            np.array([1.12, 0.35, 0.]),
            np.array([0., 1., 0.])
        )
    }

    lengths = {
        "thumb":  (0.58, 0.46),
        "index":  (0.72, 0.56),
        "middle": (0.83, 0.62),
        "ring":   (0.70, 0.52),
        "little": (0.53, 0.43)
    }

    colors = {
        "thumb": color.cyan,
        "index": color.magenta,
        "middle": color.green,
        "ring": vector(0.5, 0.5, 0.6),
        "little": vector(0.5, 0.5, 0.6)
    }

    palm_points = [
        (-1.0, -0.9, 0),
        (0.95, -0.9, 0),
        (1.13, 0.3, 0),
        (0.76, 0.58, 0),
        (0.28, 0.75, 0),
        (-0.43, 0.7, 0),
        (-0.85, -0.25, 0),
        (-1.0, -0.9, 0)
    ]

    palm_lines = []

    for _ in range(len(palm_points) - 1):

        palm_lines.append(
            cylinder(
                radius=0.055,
                color=vector(0.6, 0.7, 0.85)
            )
        )

    bones = {}
    tips = {}

    for name in joints:

        bones[name] = [
            cylinder(
                radius=0.075,
                color=colors[name]
            ),
            cylinder(
                radius=0.055,
                color=colors[name]
            )
        ]

        tips[name] = sphere(
            radius=0.09,
            color=colors[name]
        )

    # --------------------------------------------------------
    # KEYBOARD CONTROLS
    # --------------------------------------------------------

    def keydown(evt):

        key = evt.key.lower()

        if key == "c":

            start_calibration()

        elif key == "r":

            scene.forward = CAMERA_FORWARD
            scene.center = vector(0, 0, 0.3)
            scene.range = 3.3

            print("Camera reset.")

    scene.bind("keydown", keydown)

    # --------------------------------------------------------
    # MAIN LOOP
    # --------------------------------------------------------

    try:

        while True:

            rate(60)

            item = reader.take()

            new_frame = (
                item is not None
                and item[0] != last_seq
            )

            if new_frame:

                timestamp, measurements = item

                dt = (
                    0.02
                    if last_sample_time is None
                    else max(
                        0.001,
                        min(
                            0.08,
                            timestamp - last_sample_time
                        )
                    )
                )

                last_sample_time = timestamp
                last_seq = timestamp
                last_good_time = time.monotonic()

                # Transform all sensors into a common
                # coordinate convention.

                corrected = transform_measurements(
                    measurements
                )

                # --------------------------------------------
                # CALIBRATION
                # --------------------------------------------

                if calibrating:

                    gyro_speed = np.linalg.norm(
                        corrected[:, 3:],
                        axis=1
                    )

                    accel_magnitude = np.linalg.norm(
                        corrected[:, :3],
                        axis=1
                    )

                    stationary = (
                        np.all(gyro_speed < 5.0)
                        and np.all(accel_magnitude > 0.8)
                        and np.all(accel_magnitude < 1.2)
                    )

                    if stationary:

                        calibration_buffer.append(
                            corrected.copy()
                        )

                    else:

                        calibration_buffer.clear()

                    progress = int(
                        100 * len(calibration_buffer)
                        / CALIBRATION_SAMPLES
                    )

                    calibration_status.text = (
                        f"Calibrating: {progress}%"
                        " - keep hand still"
                    )

                    if (
                        len(calibration_buffer)
                        >= CALIBRATION_SAMPLES
                    ):

                        finish_calibration()

                # --------------------------------------------
                # ORIENTATION UPDATE
                # --------------------------------------------

                elif calibrated:

                    for i in range(4):

                        filters[i].update(
                            corrected[i, :3],
                            corrected[i, 3:],
                            dt
                        )

                    # ----------------------------------------
                    # RELATIVE FINGER ORIENTATION
                    # ----------------------------------------

                    for idx, name in [
                        (1, "thumb"),
                        (2, "index"),
                        (3, "middle")
                    ]:

                        # Current finger orientation
                        # relative to the hand.

                        rel_now = norm(
                            qmul(
                                qconj(filters[0].q),
                                filters[idx].q
                            )
                        )

                        # Relative orientation during
                        # open-hand calibration.

                        rel_zero = norm(
                            qmul(
                                qconj(baseline[0]),
                                baseline[idx]
                            )
                        )

                        # Remove the initial mounting
                        # orientation.

                        relative_delta = norm(
                            qmul(
                                rel_now,
                                qconj(rel_zero)
                            )
                        )

                        # Extract rotation around the
                        # configured finger hinge axis.

                        bend = signed_twist(
                            relative_delta,
                            FINGER_AXES[name]
                        )

                        bend *= FINGER_SIGN[name]
                        bend *= FINGER_GAIN[name]

                        # Ignore small sensor movements.

                        if abs(bend) < BEND_DEADZONE:

                            bend = 0.

                        bend = float(
                            np.clip(
                                bend,
                                -MAX_BEND,
                                MAX_BEND
                            )
                        )

                        # Smooth displayed finger angle.

                        bends[name] = (
                            BEND_SMOOTHING * bend
                            + (1 - BEND_SMOOTHING)
                            * bends[name]
                        )

                    # Approximate unsensed fingers.

                    bends["ring"] = (
                        bends["middle"] * 0.65
                    )

                    bends["little"] = (
                        bends["middle"] * 0.4
                    )

                # Display corrected sensor measurements.

                table_display.text = make_table(
                    corrected,
                    bends
                )

            # ------------------------------------------------
            # STATUS
            # ------------------------------------------------

            age = time.monotonic() - last_good_time

            status.text = (
                "C: Calibrate | "
                "R: Reset Camera | "
                f"Frames: {reader.count} | "
                f"Data age: {age:.1f}s"
            )

            if calibrating:

                status.text += " | CALIBRATING"

            if age > 2:

                status.text += " | SERIAL DATA STALE"

            # ------------------------------------------------
            # HAND ORIENTATION
            # ------------------------------------------------

            if calibrated:

                hand_q = norm(
                    qmul(
                        qconj(baseline[0]),
                        filters[0].q
                    )
                )

            else:

                hand_q = identity()

            # ------------------------------------------------
            # UPDATE 3D MODEL
            # ------------------------------------------------

            def world(p):

                return vp(
                    rotate(hand_q, p)
                )

            # Palm outline

            for i, line in enumerate(palm_lines):

                a = np.array(palm_points[i])
                b = np.array(palm_points[i + 1])

                line.pos = world(a)

                line.axis = world(b) - world(a)

            # Fingers

            for name, (base, direction) in joints.items():

                bend = bends[name]

                direction = norm(direction)

                # Individual geometric hinge axis.
                # Thumb hinge follows its diagonal direction.

                hinge = norm(
                    np.cross(
                        direction,
                        np.array([0., 0., 1.])
                    )
                )

                q1 = qaxis(
                    hinge,
                    bend * 0.65
                )

                q2 = qaxis(
                    hinge,
                    bend * 0.9
                )

                l1, l2 = lengths[name]

                p1 = (
                    base
                    + rotate(q1, direction) * l1
                )

                p2 = (
                    p1
                    + rotate(
                        qmul(q1, q2),
                        direction
                    ) * l2
                )

                bones[name][0].pos = world(base)

                bones[name][0].axis = (
                    world(p1) - world(base)
                )

                bones[name][1].pos = world(p1)

                bones[name][1].axis = (
                    world(p2) - world(p1)
                )

                tips[name].pos = world(p2)

    except KeyboardInterrupt:

        print("Closing glove viewer.")

    finally:

        reader.close()


if __name__ == "__main__":

    main()