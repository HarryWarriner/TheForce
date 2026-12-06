import time
import numpy as np
import serial
from .config import PORT, BAUD

class SerialManager:
    def __init__(self, port=PORT):
        self.ser = serial.Serial(
            port, BAUD, timeout=0, write_timeout=0.1
            )
        
        self.buffer = bytearray()
        self.invalid = 0
        self.last_send = float('-inf')
        self.last_command = None

        time.sleep(2)

        self.send('x', force=True)
        self.ser.reset_input_buffer()

    def packets(self):
        incoming = self.ser.read(self.ser.in_waiting)
        self.buffer.extend(incoming)

        while b'\n' in self.buffer:
            raw, separator, remaining = self.buffer.partition(b'\n')
            self.buffer[:] = remaining

            stamp = time.monotonic_ns()

            try:
                line = raw.decode().strip()
                line = line.strip("'\"")
                values = line.split(',')

                numbers = []

                for value in values:
                    numbers.append(float(value))

                data = np.array(numbers)

            except (ValueError, UnicodeError):
                self.invalid += 1
                continue

            if data.size != 24:
                self.invalid += 1
                continue

            if not np.all(np.isfinite(data)):
                self.invalid += 1
                continue

            data = data.reshape(4, 6)

            yield stamp, data

        if len(self.buffer) > 65536:
            self.buffer.clear()
            self.invalid += 1
            
    def send(self, command, force=False):
        now = time.monotonic()

        command_changed = command != self.last_command
        time_elapsed = now - self.last_send

        if force or command_changed or time_elapsed >= 0.05:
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
