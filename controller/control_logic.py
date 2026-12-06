from .config import (
    TILT_THRESHOLD,
    TILT_RELEASE,
    OPEN_THRESHOLD,
    CLOSED_THRESHOLD,
    CONFIRM_SAMPLES,
    DATA_TIMEOUT,
    MAX_ROLL,
    MAX_PITCH,
    FORWARD_SIGN,
    FORWARD_AXIS,
    RIGHT_SIGN,
    RIGHT_AXIS
)


COMMANDS = {
    (0, 0): 'x',
    (1, 0): 'w',
    (-1, 0): 's',
    (0, -1): 'a',
    (0, 1): 'd',
    (1, -1): 'q',
    (1, 1): 'e',
    (-1, -1): 'z',
    (-1, 1): 'c'
}


NAMES_CMD = {
    'x': 'STOP',
    'w': 'FORWARD',
    's': 'BACKWARD',
    'a': 'LEFT',
    'd': 'RIGHT',
    'q': 'FORWARD LEFT',
    'e': 'FORWARD RIGHT',
    'z': 'BACKWARD LEFT',
    'c': 'BACKWARD RIGHT'
}


def direction(angle, previous):

    if angle >= TILT_THRESHOLD:
        return 1

    if angle <= -TILT_THRESHOLD:
        return -1

    if previous == 1 and angle > TILT_RELEASE:
        return 1

    if previous == -1 and angle < -TILT_RELEASE:
        return -1

    return 0


class ControlLogic:
    def __init__(self):
        self.armed = False

        self.candidate = None
        self.confirmed = None
        self.streak = 0

        self.forward = 0
        self.right = 0

    def observe(self, angles):
        index = angles[1]
        middle = angles[2]

        if index <= OPEN_THRESHOLD and middle <= OPEN_THRESHOLD:
            state = 'HAND_OPEN'

        elif index > CLOSED_THRESHOLD and middle > CLOSED_THRESHOLD:
            state = 'HAND_CLOSED'

        else:
            state = 'HAND_UNKNOWN'

        if state == self.candidate:
            self.streak += 1

        else:
            self.candidate = state
            self.streak = 1

        if self.streak >= CONFIRM_SAMPLES:
            self.confirmed = state

    def arm(self, ready, age):
        data_valid = age <= DATA_TIMEOUT

        hand_open = (
            self.confirmed == 'HAND_OPEN'
            and self.candidate == 'HAND_OPEN'
        )

        if ready and data_valid and hand_open:
            self.armed = True

        return self.armed

    def stop(self):
        self.forward = 0
        self.right = 0

        return 'x'

    def command(self, tilt, ready, age):
        if age > DATA_TIMEOUT:
            self.armed = False

        if not self.armed:
            return self.stop()

        if not ready:
            return self.stop()

        if tilt is None:
            return self.stop()

        if self.confirmed != 'HAND_CLOSED':
            return self.stop()

        if self.candidate != 'HAND_CLOSED':
            return self.stop()

        roll = tilt[0]
        pitch = tilt[1]

        if abs(roll) > MAX_ROLL:
            return self.stop()
        
        if abs(pitch) >MAX_PITCH:
            return self.stop()
        
        forward_angle = FORWARD_SIGN * tilt[FORWARD_AXIS]
        right_angle = RIGHT_SIGN * tilt[RIGHT_AXIS]

        self.forward = direction(
            forward_angle, self.forward
        )

        self.right = direction(
            right_angle, self.right
        )

        command = COMMANDS[(self.forward, self.right)]

        return command
        