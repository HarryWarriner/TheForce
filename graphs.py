
import serial
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from collections import deque
import time

PORT = "COM10"
BAUD = 115200
WINDOW = 200
UPDATE_MS = 50

# Open serial connection
ser = serial.Serial(PORT, BAUD, timeout=0.01)
time.sleep(2)
ser.reset_input_buffer()

# 4 IMUs, 6 channels each
data = [
    [deque(maxlen=WINDOW) for _ in range(6)]
    for _ in range(4)
]

fig, axes = plt.subplots(2, 2, figsize=(14, 9))
fig.suptitle("4 IMU Live Sensor Data", fontsize=16)

plots = []

for i, ax in enumerate(axes.flat):
    gyro_ax = ax.twinx()

    accel_lines = [
        ax.plot([], [], color=c, label=f"Acc {name}")[0]
        for c, name in zip(
            ["red", "green", "blue"], ["X", "Y", "Z"]
        )
    ]

    gyro_lines = [
        gyro_ax.plot(
            [], [], color=c, linestyle="--",
            label=f"Gyro {name}"
        )[0]
        for c, name in zip(
            ["orange", "purple", "cyan"], ["X", "Y", "Z"]
        )
    ]

    ax.set_title(f"IMU {i + 1}")
    ax.set_xlabel("Samples")
    ax.set_ylabel("Acceleration (g)")
    gyro_ax.set_ylabel("Angular velocity (deg/s)")

    ax.set_xlim(0, WINDOW)
    ax.grid(True, alpha=0.3)

    all_lines = accel_lines + gyro_lines

    ax.legend(
        all_lines,
        [line.get_label() for line in all_lines],
        loc="upper left",
        fontsize=8,
        ncol=2
    )

    plots.append((ax, gyro_ax, all_lines))

plt.tight_layout(rect=[0, 0, 1, 0.96])

valid_packets = 0


def update(frame):
    global valid_packets

    # Read up to 200 packets per refresh
    for _ in range(200):
        if not ser.in_waiting:
            break

        try:
            raw = ser.readline().decode(
                "utf-8", errors="ignore"
            ).strip()

            # Accept plain CSV and repr-style quoted lines
            raw = raw.strip("'\"")
            values = [float(v) for v in raw.split(",")]

            if len(values) != 24:
                continue

            valid_packets += 1

            for imu in range(4):
                start = imu * 6

                for channel in range(6):
                    data[imu][channel].append(
                        values[start + channel]
                    )

        except ValueError:
            continue

        except serial.SerialException as e:
            print("Serial error:", e)
            plt.close(fig)
            return []

    artists = []

    for imu, (ax, gyro_ax, lines) in enumerate(plots):
        for channel, line in enumerate(lines):
            y = list(data[imu][channel])
            line.set_data(range(len(y)), y)
            artists.append(line)

        if data[imu][0]:
            # Auto-scale each sensor type independently
            ax.relim()
            ax.autoscale_view(scalex=False, scaley=True)

            gyro_ax.relim()
            gyro_ax.autoscale_view(
                scalex=False, scaley=True
            )

    if valid_packets and valid_packets % 100 < 5:
        print(f"Received {valid_packets} valid packets")

    return artists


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
