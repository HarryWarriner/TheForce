"""Live 3D glove viewer for ESP32 + TCA9548A + four MPU6050s.

Expected serial CSV: 24 values, six per sensor in order
hand, thumb, index, middle; each: ax, ay, az (g), gx, gy, gz (deg/s).
"""
import argparse
import math
import time
import threading
from collections import deque

import numpy as np
import serial
from vpython import canvas, vector, cylinder, sphere, color, rate, label

NAMES = ("hand", "thumb", "index", "middle")


def norm(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 else v


def qmul(a, b):
    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b
    return np.array([w1*w2-x1*x2-y1*y2-z1*z2,
                     w1*x2+x1*w2+y1*z2-z1*y2,
                     w1*y2-x1*z2+y1*w2+z1*x2,
                     w1*z2+x1*y2-y1*x2+z1*w2])


def qconj(q):
    return q * np.array([1, -1, -1, -1])


def rotate(q, v):
    return qmul(qmul(q, np.array([0., *v])), qconj(q))[1:]


def qaxis(axis, angle):
    axis = norm(np.asarray(axis, dtype=float))
    return np.array([math.cos(angle/2), *(axis * math.sin(angle/2))])


def qfrom_two(a, b):
    a, b = norm(a), norm(b)
    d = np.dot(a, b)
    if d < -0.9999:
        axis = norm(np.cross(a, [1., 0., 0.]))
        if np.linalg.norm(axis) < 0.1:
            axis = norm(np.cross(a, [0., 1., 0.]))
        return qaxis(axis, math.pi)
    return norm(np.array([1+d, *np.cross(a, b)]))


class IMU:
    def __init__(self):
        self.q = np.array([1., 0., 0., 0.])
        self.initialized = False
        self.bias = np.zeros(3)

    def update(self, a, g, dt):
        a = np.asarray(a, dtype=float)
        g = np.asarray(g, dtype=float)
        if not np.all(np.isfinite(a)) or not np.all(np.isfinite(g)):
            return
        # First orientation: measured gravity mapped to world +Z.
        if not self.initialized:
            if np.linalg.norm(a) < 0.3:
                return
            self.q = qfrom_two(norm(a), np.array([0., 0., 1.]))
            self.initialized = True
        omega = np.radians(g - self.bias)
        angle = np.linalg.norm(omega) * dt
        if angle > 1e-9:
            self.q = norm(qmul(self.q, qaxis(omega, angle)))
        # Tilt correction from gravity. This cannot correct yaw drift.
        amag = np.linalg.norm(a)
        if 0.75 < amag < 1.25:
            measured = norm(a)
            expected = norm(rotate(qconj(self.q), [0., 0., 1.]))
            err = np.cross(measured, expected)
            errmag = np.linalg.norm(err)
            if errmag > 1e-8:
                correction = qaxis(err / errmag, -min(errmag * 1.7 * dt, 0.08))
                self.q = norm(qmul(self.q, correction))


class SerialReader:
    def __init__(self, port, baud):
        self.ser = serial.Serial(port, baud, timeout=0.1)
        self.latest = None
        self.lock = threading.Lock()
        self.running = True
        self.count = 0
        threading.Thread(target=self.read_loop, daemon=True).start()

    def read_loop(self):
        while self.running:
            try:
                line = self.ser.readline().decode('ascii', errors='ignore').strip()
                values = np.fromstring(line, sep=',')
                if len(values) != 24:
                    continue
                with self.lock:
                    self.latest = (time.monotonic(), values.reshape(4, 6))
                    self.count += 1
            except (serial.SerialException, OSError):
                self.running = False
                break

    def take(self):
        with self.lock:
            return self.latest


def vp(v):
    return vector(float(v[0]), float(v[1]), float(v[2]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', required=True, help='ESP32 serial port, e.g. COM5')
    ap.add_argument('--baud', type=int, default=115200)
    args = ap.parse_args()
    reader = SerialReader(args.port, args.baud)
    filters = [IMU() for _ in range(4)]
    scene = canvas(title='ESP32 Glove — live 3D viewer', width=1000, height=700,
                   background=vector(0.055, 0.08, 0.12))
    scene.center = vector(0, 0, 0.3)
    scene.range = 3.3
    scene.forward = vector(-1.5, -1.4, -1.7)
    status = label(pos=vector(0, -2.5, 0), text='Waiting for serial data...',
                   box=False, color=color.white, height=13)

    # Local coordinates: palm in XY plane; fingers point +Y; Z is palm normal.
    joints = {
        'thumb': (np.array([-0.85, -0.25, 0.]), np.array([-0.75, 0.6, 0.])),
        'index': (np.array([-0.43, 0.7, 0.]), np.array([0., 1., 0.])),
        'middle': (np.array([0.28, 0.75, 0.]), np.array([0., 1., 0.])),
        'ring': (np.array([0.76, 0.58, 0.]), np.array([0., 1., 0.])),
        'little': (np.array([1.12, 0.35, 0.]), np.array([0., 1., 0.])),
    }
    lengths = {'thumb': (0.58, 0.46), 'index': (0.72, 0.56),
               'middle': (0.83, 0.62), 'ring': (0.7, 0.52), 'little': (0.53, 0.43)}
    colors = {'thumb': color.cyan, 'index': color.magenta,
              'middle': color.green, 'ring': vector(0.5, 0.5, 0.6),
              'little': vector(0.5, 0.5, 0.6)}
    palm_lines = []
    palm_points = [(-1.0,-0.9,0), (0.95,-0.9,0), (1.13,0.3,0),
                   (0.76,0.58,0), (0.28,0.75,0), (-0.43,0.7,0),
                   (-0.85,-0.25,0), (-1.0,-0.9,0)]
    for _ in range(len(palm_points)-1):
        palm_lines.append(cylinder(radius=0.055, color=vector(0.6,0.7,0.85)))
    bones = {}
    tips = {}
    for name in joints:
        bones[name] = [cylinder(radius=0.075, color=colors[name]),
                       cylinder(radius=0.055, color=colors[name])]
        tips[name] = sphere(radius=0.09, color=colors[name])

    baseline = [np.array([1.,0.,0.,0.]) for _ in range(4)]
    calibrated = False
    last_seq = -1
    last_sample_time = None
    latest = None
    last_good_time = time.monotonic()
    def keydown(evt):
        nonlocal calibrated
        if evt.key.lower() == 'c' and all(f.initialized for f in filters):
            for i in range(4):
                baseline[i] = filters[i].q.copy()
            calibrated = True
            print('Calibrated: hold hand flat and fingers straight when pressing C')
    scene.bind('keydown', keydown)

    while True:
        rate(60)
        item = reader.take()
        if item is not None and item[0] != last_seq:
            timestamp, measurements = item
            dt = 0.02 if last_sample_time is None else max(0.001, min(0.08, timestamp-last_sample_time))
            last_sample_time = timestamp
            last_seq = timestamp
            latest = measurements
            last_good_time = time.monotonic()
            for i in range(4):
                filters[i].update(measurements[i,:3], measurements[i,3:], dt)
            if not calibrated and all(f.initialized for f in filters):
                for i in range(4):
                    baseline[i] = filters[i].q.copy()
                calibrated = True
        if not calibrated:
            continue
        hand_q = norm(qmul(filters[0].q, qconj(baseline[0])))
        # Relative finger rotation against hand; assumes consistent sensor axis mounting.
        bends = {}
        for idx, name in [(1,'thumb'),(2,'index'),(3,'middle')]:
            rel_now = qmul(qconj(filters[0].q), filters[idx].q)
            rel_zero = qmul(qconj(baseline[0]), baseline[idx])
            rel = norm(qmul(rel_now, qconj(rel_zero)))
            # Use local X rotation as a first-pass hinge estimate.
            bend = 2 * math.atan2(rel[1], rel[0])
            bends[name] = float(np.clip(bend, -1.5, 1.5))
        bends['ring'] = bends['middle'] * 0.65
        bends['little'] = bends['middle'] * 0.4

        def world(p):
            return vp(rotate(hand_q, p))
        for i, line in enumerate(palm_lines):
            a, b = np.array(palm_points[i]), np.array(palm_points[i+1])
            line.pos = world(a)
            line.axis = world(b) - world(a)
        for name, (base, direction) in joints.items():
            bend = bends[name]
            hinge = np.array([1.,0.,0.])
            q1 = qaxis(hinge, bend * 0.65)
            q2 = qaxis(hinge, bend * 0.9)
            l1, l2 = lengths[name]
            p1 = base + direction * l1 if name in ('ring','little') else base + rotate(q1, direction) * l1
            p2 = p1 + (direction if name in ('ring','little') else rotate(qmul(q1,q2), direction)) * l2
            bones[name][0].pos = world(base)
            bones[name][0].axis = world(p1) - world(base)
            bones[name][1].pos = world(p1)
            bones[name][1].axis = world(p2) - world(p1)
            tips[name].pos = world(p2)
        age = time.monotonic() - last_good_time
        status.text = ('Press C to recalibrate | Mouse: rotate/zoom | '
                       f'Frames: {reader.count} | Data age: {age:.1f}s'
                       + (' | SERIAL DISCONNECTED' if age > 2 else ''))


if __name__ == '__main__':
    main()
