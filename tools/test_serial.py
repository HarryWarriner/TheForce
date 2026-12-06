
import serial
import time

PORT = "COM10"
BAUD = 115200

ser = serial.Serial(PORT, BAUD, timeout=1)

time.sleep(2)

print(f"Connected to {PORT}")
print("Waiting for ESP32 data...\n")

try:
    while True:
        raw = ser.readline()

        if raw:
            line = raw.decode("utf-8", errors="replace").strip()
            print(repr(line))

except KeyboardInterrupt:
    print("\nStopped")

finally:
    ser.close()
