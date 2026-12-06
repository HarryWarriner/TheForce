from pathlib import Path

#Cereal Communication (Serial obviously)
PORT = 'COM10'
BAUD = 115200
DT = 0.02
DATA_TIMEOUT = 0.25

#Calibration
STATIC_SAMPLES = 150
DYNAMIC_SAMPLES = 500

#Sensor processing
WINDOW = 250
ACC_GAIN = 1.5

#IMU
HAND = 3
NAMES = ['Thumb', 'Index', 'Middle', 'Back of hand']

# Finger Thresholds
OPEN_THRESHOLD = 35
CLOSED_THRESHOLD = 80 #was 75
CONFIRM_SAMPLES = 5

# Tilt Thresholds
TILT_THRESHOLD = 20
TILT_RELEASE = 12

#Direction Map
FORWARD_AXIS = 1
RIGHT_AXIS = 0
FORWARD_SIGN = 1
RIGHT_SIGN = -1

#Rotation limits
MAX_ROLL = 150
MAX_PITCH = 75

#Data Storage
DATA_ROOT = Path(__file__).resolve().parents[1] / 'data' / 'raw'
