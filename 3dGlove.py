
"""
ESP32 Glove - Live 3D Viewer with IMU Snapshots

Hardware:
    ESP32 + TCA9548A + 4 MPU6050 sensors

TCA9548A channels:
    0 = Index
    1 = Middle
    2 = Thumb
    3 = Hand

Expected serial data:
    24 CSV values per line
    6 per sensor: ax, ay, az, gx, gy, gz

Features:
    - Live 3D glove visualization
    - Live IMU data table
    - Take Snapshot button
    - CSV snapshot recording
    - Fixed camera
    - Press C to recalibrate
    - Press R to reset camera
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


# ==================================================
# SENSOR CONFIGURATION
# ==================================================

# Physical ESP32/TCA9548A order
RAW_NAMES = (
    "index",
    "middle",
    "thumb",
    "hand",
)

# Internal viewer order
NAMES = (
    "hand",
    "thumb",
    "index",
    "middle",
)

# Reorder incoming data
REORDER = [3, 2, 0, 1]

SENSOR_CHANNELS = {
    "hand": 3,
    "thumb": 2,
    "index": 0,
    "middle": 1,
}

SNAPSHOT_FILE = Path("glove_snapshots.csv")


# ==================================================
# QUATERNION HELPERS
# ==================================================

def norm(v):
    v = np.asarray(v, dtype=float)
    n = np.linalg.norm(v)

    if n < 1e-9:
        return v

    return v / n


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
    return q * np.array([1, -1, -1, -1])


def rotate(q, v):
    return qmul(
        qmul(q, np.array([0., *v])),
        qconj(q)
    )[1:]


def qaxis(axis, angle):
    axis = norm(axis)

    return np.array([
        math.cos(angle / 2),
        *(axis * math.sin(angle / 2)),
    ])


def qfrom_two(a, b):
    a = norm(a)
    b = norm(b)

    d = np.dot(a, b)

    if d < -0.9999:
        axis = norm(
            np.cross(a, [1., 0., 0.])
        )

        if np.linalg.norm(axis) < 0.1:
            axis = norm(
                np.cross(a, [0., 1., 0.])
            )

        return qaxis(axis, math.pi)

    return norm(
        np.array([
            1 + d,
            *np.cross(a, b),
        ])
    )


# ==================================================
# IMU FILTER
# ==================================================

class IMU:

    def __init__(self):
        self.q = np.array([1., 0., 0., 0.])
        self.initialized = False
        self.bias = np.zeros(3)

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

            self.q = qfrom_two(
                norm(a),
                np.array([0., 0., 1.])
            )

            self.initialized = True

        omega = np.radians(g - self.bias)
        angle = np.linalg.norm(omega) * dt

        if angle > 1e-9:
            self.q = norm(
                qmul(
                    self.q,
                    qaxis(omega, angle)
                )
            )

        # Gravity-based tilt correction
        amag = np.linalg.norm(a)

        if 0.75 < amag < 1.25:
            measured = norm(a)

            expected = norm(
                rotate(
                    qconj(self.q),
                    [0., 0., 1.]
                )
            )

            err = np.cross(measured, expected)
            errmag = np.linalg.norm(err)

            if errmag > 1e-8:
                correction = qaxis(
                    err / errmag,
                    -min(
                        errmag * 1.7 * dt,
                        0.08
                    )
                )

                self.q = norm(
                    qmul(self.q, correction)
                )


# ==================================================
# SERIAL READER
# ==================================================

class SerialReader:

    def __init__(self, port, baud):
        self.ser = serial.Serial(
            port,
            baud,
            timeout=0.1
        )

        self.latest = None
        self.lock = threading.Lock()
        self.running = True
        self.count = 0

        # ESP32 may reset when serial opens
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

                values = np.fromstring(
                    line,
                    sep=","
                )

                if len(values) != 24:
                    continue

                if not np.all(np.isfinite(values)):
                    continue

                # Incoming:
                # Index, Middle, Thumb, Hand
                raw = values.reshape(4, 6)

                # Viewer:
                # Hand, Thumb, Index, Middle
                reordered = raw[REORDER, :].copy()

                with self.lock:
                    self.latest = (
                        time.monotonic(),
                        reordered
                    )
                    self.count += 1

            except (
                serial.SerialException,
                OSError
            ) as e:
                print("Serial error:", e)
                self.running = False
                break

    def take(self):
        with self.lock:
            if self.latest is None:
                return None

            timestamp, data = self.latest

            return timestamp, data.copy()

    def close(self):
        self.running = False

        if self.ser.is_open:
            self.ser.close()


# ==================================================
# VPYTHON HELPERS
# ==================================================

def vp(v):
    return vector(
        float(v[0]),
        float(v[1]),
        float(v[2])
    )


def make_table(measurements):
    rows = []

    for i, name in enumerate(NAMES):
        ax, ay, az, gx, gy, gz = measurements[i]

        rows.append(
            "<tr>"
            f"<td>{name.capitalize()}</td>"
            f"<td>{ax:+.3f}</td>"
            f"<td>{ay:+.3f}</td>"
            f"<td>{az:+.3f}</td>"
            f"<td>{gx:+.2f}</td>"
            f"<td>{gy:+.2f}</td>"
            f"<td>{gz:+.2f}</td>"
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
        "<th>GX (°/s)</th>"
        "<th>GY (°/s)</th>"
        "<th>GZ (°/s)</th>"
        "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


# ==================================================
# MAIN PROGRAM
# ==================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--port",
        required=True,
        help="ESP32 COM port, e.g. COM6"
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

    filters = [
        IMU() for _ in range(4)
    ]

    # ----------------------------------------------
    # VPython canvas
    # ----------------------------------------------

    scene = canvas(
        title="ESP32 Glove - Live 3D Viewer",
        width=1100,
        height=650,
        background=vector(
            0.055, 0.08, 0.12
        )
    )

    scene.autoscale = False

    CAMERA_FORWARD = vector(
        -1.5, -1.4, -1.7
    )

    scene.forward = CAMERA_FORWARD
    scene.center = vector(0, 0, 0.3)
    scene.range = 3.3

    scene.userspin = True
    scene.userzoom = True
    scene.userpan = True

    # ----------------------------------------------
    # Live IMU table
    # ----------------------------------------------

    scene.append_to_caption(
        "\n\nLIVE IMU SENSOR DATA\n\n"
    )

    table_display = wtext(
        text="Waiting for IMU data..."
    )

    scene.append_to_caption("\n\n")

    # ----------------------------------------------
    # Snapshot controls
    # ----------------------------------------------

    snapshot_count = 0
    latest_measurements = None

    def take_snapshot(evt):
        nonlocal snapshot_count
        nonlocal latest_measurements

        if latest_measurements is None:
            snapshot_status.text = (
                "Waiting for IMU data..."
            )
            return

        # Do not record old data
        item = reader.take()

        if item is None:
            return

        sample_time, measurements = item

        age = time.monotonic() - sample_time

        if age > 2:
            snapshot_status.text = (
                "Cannot snapshot: data is stale."
            )
            return

        snapshot_count += 1

        timestamp = datetime.now().isoformat(
            timespec="milliseconds"
        )

        file_exists = SNAPSHOT_FILE.exists()

        with SNAPSHOT_FILE.open(
            "a",
            newline="",
            encoding="utf-8"
        ) as f:

            writer = csv.writer(f)

            if (
                not file_exists
                or SNAPSHOT_FILE.stat().st_size == 0
            ):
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
                    "gz_dps",
                ])

            for i, name in enumerate(NAMES):
                ax, ay, az, gx, gy, gz = measurements[i]

                writer.writerow([
                    snapshot_count,
                    timestamp,
                    name,
                    SENSOR_CHANNELS[name],
                    ax,
                    ay,
                    az,
                    gx,
                    gy,
                    gz,
                ])

        snapshot_status.text = (
            f"Snapshot {snapshot_count} saved!"
        )

        print(
            f"Snapshot {snapshot_count} saved to "
            f"{SNAPSHOT_FILE.resolve()}"
        )

    button(
        text="Take Snapshot",
        bind=take_snapshot
    )

    scene.append_to_caption("   ")

    snapshot_status = wtext(
        text="No snapshots taken."
    )

    scene.append_to_caption("\n\n")

    # ----------------------------------------------
    # Status label
    # ----------------------------------------------

    status = label(
        pos=vector(0, -2.5, 0),
        text="Waiting for serial data...",
        box=False,
        color=color.white,
        height=13
    )

    # ----------------------------------------------
    # Glove geometry
    # ----------------------------------------------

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
        "thumb": (0.58, 0.46),
        "index": (0.72, 0.56),
        "middle": (0.83, 0.62),
        "ring": (0.7, 0.52),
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
                color=vector(
                    0.6, 0.7, 0.85
                )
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

    # ----------------------------------------------
    # Calibration
    # ----------------------------------------------

    baseline = [
        np.array([1., 0., 0., 0.])
        for _ in range(4)
    ]

    calibrated = False

    last_seq = -1
    last_sample_time = None
    last_good_time = time.monotonic()

    def keydown(evt):
        nonlocal calibrated

        key = evt.key.lower()

        if key == "c":
            if all(f.initialized for f in filters):

                for i in range(4):
                    baseline[i] = filters[i].q.copy()

                calibrated = True

                print("Glove recalibrated.")

        elif key == "r":
            scene.forward = CAMERA_FORWARD
            scene.center = vector(0, 0, 0.3)
            scene.range = 3.3

            print("Camera reset.")

    scene.bind("keydown", keydown)

    # ----------------------------------------------
    # Main loop
    # ----------------------------------------------

    try:
        while True:

            rate(60)

            item = reader.take()

            if item is not None and item[0] != last_seq:

                timestamp, measurements = item

                latest_measurements = (
                    measurements.copy()
                )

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

                # Update IMU filters
                for i in range(4):
                    filters[i].update(
                        measurements[i, :3],
                        measurements[i, 3:],
                        dt
                    )

                # Update live data table
                table_display.text = make_table(
                    measurements
                )

                # Initial calibration
                if (
                    not calibrated
                    and all(f.initialized for f in filters)
                ):
                    for i in range(4):
                        baseline[i] = filters[i].q.copy()

                    calibrated = True

            if not calibrated:
                continue

            # --------------------------------------
            # Hand orientation
            # --------------------------------------

            hand_q = norm(
                qmul(
                    filters[0].q,
                    qconj(baseline[0])
                )
            )

            # --------------------------------------
            # Finger bends
            # --------------------------------------

            bends = {}

            for idx, name in [
                (1, "thumb"),
                (2, "index"),
                (3, "middle")
            ]:

                rel_now = qmul(
                    qconj(filters[0].q),
                    filters[idx].q
                )

                rel_zero = qmul(
                    qconj(baseline[0]),
                    baseline[idx]
                )

                rel = norm(
                    qmul(
                        rel_now,
                        qconj(rel_zero)
                    )
                )

                bend = 2 * math.atan2(
                    rel[1],
                    rel[0]
                )

                bends[name] = float(
                    np.clip(
                        bend,
                        -1.5,
                        1.5
                    )
                )

            bends["ring"] = (
                bends["middle"] * 0.65
            )

            bends["little"] = (
                bends["middle"] * 0.4
            )

            # --------------------------------------
            # Update glove geometry
            # --------------------------------------

            def world(p):
                return vp(
                    rotate(hand_q, p)
                )

            for i, line in enumerate(palm_lines):
                a = np.array(palm_points[i])
                b = np.array(palm_points[i + 1])

                line.pos = world(a)
                line.axis = world(b) - world(a)

            for name, (base, direction) in joints.items():

                bend = bends[name]

                hinge = np.array([1., 0., 0.])

                q1 = qaxis(
                    hinge,
                    bend * 0.65
                )

                q2 = qaxis(
                    hinge,
                    bend * 0.9
                )

                l1, l2 = lengths[name]

                if name in ("ring", "little"):
                    p1 = base + direction * l1
                    p2 = p1 + direction * l2

                else:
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

            # --------------------------------------
            # Status
            # --------------------------------------

            age = (
                time.monotonic()
                - last_good_time
            )

            status.text = (
                "C: Calibrate | "
                "R: Reset Camera | "
                "Mouse: Rotate/Zoom | "
                f"Frames: {reader.count} | "
                f"Data age: {age:.1f}s"
            )

            if age > 2:
                status.text += (
                    " | SERIAL DATA STALE"
                )

    except KeyboardInterrupt:
        print("Closing glove viewer.")

    finally:
        reader.close()


if __name__ == "__main__":
    main()
