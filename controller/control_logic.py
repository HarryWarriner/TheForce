from .config import *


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

        index, middle = angles[1:3]

        if max(index, middle) <= OPEN_THRESHOLD:
            state = 'HAND_OPEN'

        elif min(index, middle) > CLOSED_THRESHOLD:
            state = 'HAND_CLOSED'

        else:
            state = 'HAND_UNKNOWN'

        # Require consecutive measurements
        # before confirming a configuration.

        if state == self.candidate:
            self.streak += 1

        else:
            self.candidate = state
            self.streak = 1

        if self.streak >= CONFIRM_SAMPLES:
            self.confirmed = state

    def arm(self, ready, age):

        if (
            ready
            and age <= DATA_TIMEOUT
            and self.confirmed == 'HAND_OPEN'
            and self.candidate == 'HAND_OPEN'
        ):
            self.armed = True

        return self.armed

    def command(self, tilt, ready, age):

        # Disarm if sensor communication stops.

        if age > DATA_TIMEOUT:
            self.armed = False

        # Safety and movement activation conditions.

        if (
            not self.armed
            or not ready
            or tilt is None
            or self.confirmed != 'HAND_CLOSED'
            or self.candidate != 'HAND_CLOSED'
            or abs(tilt[0]) > MAX_ROLL
            or abs(tilt[1]) > MAX_PITCH
        ):
            self.forward = 0
            self.right = 0

            return 'x'

        # Forward and backward control.

        self.forward = direction(
            FORWARD_SIGN * tilt[FORWARD_AXIS],
            self.forward
        )

        # Left and right control.

        self.right = direction(
            RIGHT_SIGN * tilt[RIGHT_AXIS],
            self.right
        )

        # Combine both axes into a movement command.

        return COMMANDS[self.forward, self.right]