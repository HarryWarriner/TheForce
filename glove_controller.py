import time
from collections import deque
import numpy as np
import serial
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib.widgets import Button
from scipy.spatial.transform import Rotation as R

PORT = 'COM10'
TILT_THRESHOLD = 20
TILT_RELEASE = 12
FORWARD_AXIS = 1  # 0 = roll, 1 = pitch
RIGHT_AXIS = 0
FORWARD_SIGN = 1
RIGHT_SIGN = -1
MAX_ROLL = 150
MAX_PITCH = 75
DATA_TIMEOUT = .25
BAUD = 115200
DT = 0.02  # Assumed 50 Hz packet rate
STATIC_SAMPLES = 150
DYNAMIC_SAMPLES = 500
WINDOW = 250
ACC_GAIN = 1.5
OPEN_THRESHOLD = 35
CLOSED_THRESHOLD = 75
CONFIRM_SAMPLES = 5
HAND = 3
NAMES = ['Thumb', 'Index', 'Middle', 'Back of hand']

# One bidirectional USB connection to the glove ESP32.
# Glove firmware must relay incoming command bytes over ESP-NOW.
ser = serial.Serial(PORT, BAUD, timeout=0, write_timeout=.1)
time.sleep(2)
ser.write(b'x')
ser.reset_input_buffer()
last_packet = 0.0
last_send = 0.0
last_command = 'x'
armed = False
forward_state = right_state = 0
neutral_gravity = np.array([0., 0., 1.])
buffer = bytearray()
phase = 'static'
samples = []
bias = np.zeros((4, 3))
mount = [R.identity() for _ in range(3)]  # finger sensor -> hand sensor
relative = [R.identity() for _ in range(3)]
hand = R.identity()
initial_hand = R.identity()
history = [deque(maxlen=WINDOW) for _ in range(6)]
times = deque(maxlen=WINDOW)
count = 0
candidate = None
confirmed = None
streak = 0

fig, axes = plt.subplots(2, 2, figsize=(13, 8))
fig.suptitle('Robotic glove — relative orientation')
lines = []
for i, ax in enumerate(axes.flat):
    ax.set_title(NAMES[i] + (' — relative rotation' if i < 3 else ' — orientation change'))
    ax.set_xlabel('Time (s)')
    ax.set_ylabel('Angle (degrees)')
    ax.grid(alpha=.3)
    ax.set_xlim(0, WINDOW * DT)
    if i < 3:
        ax.set_ylim(0, 180)
        ax.axhspan(0, OPEN_THRESHOLD, color='green', alpha=.12)
        ax.axhline(CLOSED_THRESHOLD, color='orange', linestyle='--')
        lines.append(ax.plot([], [], label='Relative rotation')[0])
    else:
        ax.set_ylim(-180, 180)
        for name in ['Roll', 'Pitch', 'Yaw']:
            lines.append(ax.plot([], [], label=name)[0])
    ax.legend(loc='upper left')
fig.tight_layout(rect=[0, .13, 1, .95])
status = fig.text(.02, .075, 'Keep hand OPEN and STILL for 3 seconds')
gesture = fig.text(.02, .035, 'Gesture: calibrating', fontsize=12)
command_text = fig.text(.45, .035, 'Robot: STOP', fontsize=12)
button = Button(fig.add_axes([.76, .025, .21, .055]), 'Recalibrate')

def reset(event=None):
    global phase, samples, count, candidate, confirmed, streak, armed
    armed = False
    send_command('x', force=True)
    phase = 'static'
    samples = []
    count = 0
    candidate = confirmed = None
    streak = 0
    times.clear()
    for h in history:
        h.clear()
    status.set_text('Keep hand OPEN and STILL for 3 seconds')
    gesture.set_text('Gesture: calibrating')
    ser.reset_input_buffer()
    buffer.clear()

button.on_clicked(reset)

def unit(v):
    return v / np.linalg.norm(v)

def process(v):
    global phase, samples, bias, mount, relative, hand, initial_hand
    global count, candidate, confirmed, streak, neutral_gravity, last_packet
    last_packet = time.monotonic()
    if phase == 'static':
        samples.append(v)
        if len(samples) >= STATIC_SAMPLES:
            a = np.array(samples)
            if np.max(np.std(a[:, :, 3:], axis=0)) > 2.0 or np.max(np.std(a[:, :, :3], axis=0)) > .05:
                samples = []
                status.set_text('Movement detected — keep hand still; retrying')
                return
            bias = a[:, :, 3:].mean(axis=0)
            samples = []
            phase = 'dynamic'
            status.set_text('Keep fingers straight! Rotate whole hand around multiple axes for 10 seconds')
            print('Dynamic calibration: rotate around at least two different axes, fingers straight.')
        return
    if phase == 'dynamic':
        samples.append(v)
        if len(samples) < DYNAMIC_SAMPLES:
            return
        a = np.array(samples)
        w = a[:, :, 3:] - bias
        mask = np.linalg.norm(w[:, HAND], axis=1) > 15
        target = w[mask, HAND]
        if len(target) < 80:
            samples = []
            status.set_text('Not enough motion — rotate around multiple axes again')
            return
        s = np.linalg.svd(target, compute_uv=False)
        if s[1] < .2 * s[0]:
            samples = []
            status.set_text('Need rotations around at least two distinct axes — retrying')
            return
        fitted = []
        errors = []
        for i in range(3):
            rot, _ = R.align_vectors(target, w[mask, i])
            error = np.sqrt(np.mean(np.sum((rot.apply(w[mask, i]) - target)**2, axis=1)))
            scale = np.sqrt(np.mean(np.sum(target**2, axis=1)))
            fitted.append(rot)
            errors.append(error / scale)
        print('Mounting fit relative RMS errors:', np.round(errors, 3))
        # Thumb is diagnostic only; it must not block index/middle tracking.
        if max(errors[1:]) > .30:
            samples = []
            status.set_text('Poor index/middle mounting fit — keep fingers rigid and retry')
            return
        mount = fitted
        phase = 'zero'
        samples = []
        status.set_text('Return to open hand and hold STILL for 3 seconds')
        return
    if phase == 'zero':
        samples.append(v)
        if len(samples) < STATIC_SAMPLES:
            return
        a = np.array(samples)
        if np.max(np.std(a[:, :, 3:], axis=0)) > 2 or np.max(np.std(a[:, :, :3], axis=0)) > .05:
            samples = []
            status.set_text('Keep open hand still — retrying zero calibration')
            return
        bias = a[:, :, 3:].mean(axis=0)
        gravity = unit(a[:, HAND, :3].mean(axis=0))
        hand, _ = R.align_vectors([0, 0, 1], gravity)
        initial_hand = hand
        neutral_gravity = gravity.copy()
        relative = [R.identity() for _ in range(3)]
        phase = 'run'
        status.set_text('Calibrated — press E with open hand to arm; Space to disarm')
        samples = []
        return

    acc = v[:, :3]
    w = np.radians(v[:, 3:] - bias)
    wh = w[HAND]
    dh = R.from_rotvec(wh * DT)
    # Relative orientation maps aligned finger coordinates into current hand coordinates.
    for i in range(3):
        wf = mount[i].apply(w[i])
        q = dh.inv() * relative[i] * R.from_rotvec(wf * DT)
        if .85 < np.linalg.norm(acc[HAND]) < 1.15 and .85 < np.linalg.norm(acc[i]) < 1.15:
            measured = mount[i].apply(unit(acc[i]))
            predicted = q.inv().apply(unit(acc[HAND]))
            correction = np.cross(measured, predicted)
            q = q * R.from_rotvec(ACC_GAIN * correction * DT)
        relative[i] = q
        history[i].append(np.degrees(q.magnitude()))
    # Hand orientation for diagnostic plotting only.
    if .85 < np.linalg.norm(acc[HAND]) < 1.15:
        wh = wh + ACC_GAIN * np.cross(unit(acc[HAND]), hand.inv().apply([0, 0, 1]))
    hand = hand * R.from_rotvec(wh * DT)
    for i, angle in enumerate((initial_hand.inv() * hand).as_euler('xyz', degrees=True)):
        history[i+3].append(angle)
    times.append(count * DT)
    count += 1
    index, middle = history[1][-1], history[2][-1]
    state = ('HAND_OPEN' if max(index, middle) <= OPEN_THRESHOLD else
             'HAND_CLOSED' if min(index, middle) > CLOSED_THRESHOLD else 'HAND_UNKNOWN')
    if state == candidate:
        streak += 1
    else:
        candidate, streak = state, 1
    if streak >= CONFIRM_SAMPLES and state != confirmed:
        confirmed = state
        print(f'{state} | Index: {index:.1f} | Middle: {middle:.1f}')
    gesture.set_text(f'{confirmed or "Detecting"} | Index: {index:.1f}° | Middle: {middle:.1f}°')

COMMANDS = {(0,0): 'x', (1,0): 'w', (-1,0): 's',
            (0,-1): 'a', (0,1): 'd', (1,-1): 'q', (1,1): 'e',
            (-1,-1): 'z', (-1,1): 'c'}
NAMES_CMD = dict(zip('xwsadqezc', ['STOP','FORWARD','BACKWARD','LEFT','RIGHT',
                                  'FORWARD LEFT','FORWARD RIGHT','BACKWARD LEFT','BACKWARD RIGHT']))

def send_command(command, force=False):
    global last_send, last_command
    now = time.monotonic()
    if force or command != last_command or now - last_send >= .05:
        ser.write(command.encode('ascii'))
        last_send = now
        if command != last_command:
            print('Robot:', NAMES_CMD[command])
        last_command = command
    command_text.set_text('Robot: ' + NAMES_CMD[command])

def direction(angle, previous):
    if angle >= TILT_THRESHOLD: return 1
    if angle <= -TILT_THRESHOLD: return -1
    if previous == 1 and angle > TILT_RELEASE: return 1
    if previous == -1 and angle < -TILT_RELEASE: return -1
    return 0

def control_robot():
    global forward_state, right_state, armed
    if time.monotonic()-last_packet > DATA_TIMEOUT:
        armed = False
    if (not armed or phase != 'run' or time.monotonic()-last_packet > DATA_TIMEOUT
            or confirmed != 'HAND_CLOSED' or candidate != 'HAND_CLOSED'):
        forward_state = right_state = 0
        send_command('x')
        return
    # Use exactly the same roll/pitch as the back-of-hand graph.
    tilt = (initial_hand.inv() * hand).as_euler('xyz', degrees=True)
    if abs(tilt[0]) > MAX_ROLL or abs(tilt[1]) > MAX_PITCH:
        forward_state = right_state = 0
        send_command('x')
        return
    forward_state = direction(FORWARD_SIGN * tilt[FORWARD_AXIS], forward_state)
    right_state = direction(RIGHT_SIGN * tilt[RIGHT_AXIS], right_state)
    send_command(COMMANDS[forward_state, right_state])
    command_text.set_text(f"Robot: {NAMES_CMD[last_command]} | Roll: {tilt[0]:.1f}° | Pitch: {tilt[1]:.1f}°")

def key_press(event):
    global armed
    if event.key == ' ':
        armed = False
        send_command('x', force=True)
        status.set_text('Disarmed — press E with open hand to enable')
    elif event.key == 'e' and phase == 'run' and confirmed == 'HAND_OPEN' and candidate == 'HAND_OPEN' and time.monotonic()-last_packet <= DATA_TIMEOUT:
        armed = True
        status.set_text('ARMED — Space to disarm')

fig.canvas.mpl_connect('key_press_event', key_press)

def update(frame):
    try:
        buffer.extend(ser.read(ser.in_waiting))
        while b'\n' in buffer:
            raw, _, rest = buffer.partition(b'\n')
            buffer[:] = rest
            try:
                v = np.array([float(x) for x in raw.decode().strip().strip("'\"").split(',')])
            except (ValueError, UnicodeError):
                continue
            if v.size == 24 and np.all(np.isfinite(v)):
                process(v.reshape(4, 6))
        if len(buffer) > 65536:
            buffer.clear()
        control_robot()
    except (serial.SerialException, OSError) as e:
        status.set_text(str(e))
        try:
            send_command('x', force=True)
        except Exception:
            pass
        ani.event_source.stop()
    for line, h in zip(lines, history):
        line.set_data(list(times), list(h))
    end = max(WINDOW * DT, times[-1] if times else 0)
    for ax in axes.flat:
        ax.set_xlim(end - WINDOW * DT, end)
    return lines

ani = FuncAnimation(fig, update, interval=50, blit=False, cache_frame_data=False)
try:
    plt.show()
finally:
    try:
        ser.write(b'x')
    except Exception:
        pass
    finally:
        ser.close()
