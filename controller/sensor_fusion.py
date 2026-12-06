import numpy as np
from scipy.spatial.transform import Rotation as R
from .config import HAND, DT, ACC_GAIN


def unit(v):
    magnitude = np.linalg.norm(v)
    return v / magnitude


class SensorFusion:

    def __init__(self, calibration):
        self.bias = calibration.bias.copy()
        self.mount = calibration.mount[:]

        self.hand = calibration.initial_hand
        self.initial_hand = self.hand

        self.relative = []

        for i in range(3):
            self.relative.append(R.identity())

    def update(self, v):
        acc = v[:, :3]

        gyro = v[:, 3:]
        corrected = gyro - self.bias

        angular_velocity = np.radians(corrected)

        hand_velocity = angular_velocity[HAND].copy()

        hand_rotation = R.from_rotvec(hand_velocity * DT)

        self.update_fingers(acc, angular_velocity, hand_rotation)
        self.update_hand(acc, hand_velocity)

        angles = []

        for rotation in self.relative:
            angle = np.degrees(rotation.magnitude())
            angles.append(angle)
        
        angles = np.array(angles)

        relative_hand = self.initial_hand.inv() * self.hand
        tilt = relative_hand.as_euler('xyz', degrees=True)

        return corrected, angles, tilt

    def valid_acceleration(self, acceleration):
        magnitude = np.linalg.norm(acceleration)

        if 0.85 < magnitude < 1.15:
            return True

        return False

    def update_fingers(self, acc, angular_velocity, hand_rotation):
        for i in range(3):
            finger_velocity = self.mount[i].apply(
                angular_velocity[i]
            )

            finger_rotation = R.from_rotvec(
                finger_velocity * DT
            )

            rotation = (
                hand_rotation.inv()
                * self.relative[i]
                * finger_rotation
            )

            hand_valid = self.valid_acceleration(acc[HAND])
            finger_valid = self.valid_acceleration(acc[i])

            if hand_valid and finger_valid:
                finger_acc = unit(acc[i])
                hand_acc = unit(acc[HAND])

                measured = self.mount[i].apply(finger_acc)
                predicted = rotation.inv().apply(hand_acc)

                correction = np.cross(measured, predicted)

                correction_rotation = R.from_rotvec(
                    ACC_GAIN * correction * DT
                )

                rotation = rotation * correction_rotation

            self.relative[i] = rotation

    def update_hand(self, acc, hand_velocity):
        if self.valid_acceleration(acc[HAND]):
            measured = unit(acc[HAND])

            predicted = self.hand.inv().apply([0, 0, 1])

            correction = np.cross(measured, predicted)

            hand_velocity += ACC_GAIN * correction

        rotation = R.from_rotvec(hand_velocity * DT)

        self.hand = self.hand * rotation