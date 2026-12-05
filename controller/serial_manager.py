import time
import numpy as np
import serial
from .config import *

class SerialManager:
    def __init__(self, port=PORT):
        self.ser = serial.Serial(port, BAUD, timeout=0, write_timeout=.1)
        self.buffer = bytearray()
        self.invalid = 0
        self.last_send = float('-inf')
        self.last_command = None
        time.sleep(2)
        self.send('x', force=True)
        self.ser.reset_input_buffer()

    def packets(self):
        self.buffer.extend(self.ser.read(self.ser.in_waiting))
        while b'\n' in self.buffer:
            raw, _, rest = self.buffer.partition(b'\n')
            self.buffer[:] = rest
            stamp = time.monotonic_ns()
            try:
                v = np.array([float(x) for x in raw.decode().strip().strip("'\"").split(',')])
            except (ValueError, UnicodeError):
                self.invalid += 1
                continue
            if v.size != 24 or not np.all(np.isfinite(v)):
                self.invalid += 1
                continue
            yield stamp, v.reshape(4,6)
        if len(self.buffer)>65536:
            self.buffer.clear()
            self.invalid += 1

    def send(self, command, force=False):
        now = time.monotonic()
        if force or command != self.last_command or now-self.last_send >= .05:
            self.ser.write(command.encode('ascii'))
            self.last_send = now
            self.last_command = command
            return time.monotonic_ns()
        return None

    def close(self):
        try:
            self.send('x', force=True)
        finally:
            self.ser.close()
