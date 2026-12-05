import numpy as np
from scipy.spatial.transform import Rotation as R
from .config import *


def unit(v):
    return v / np.linalg.norm(v)


class SensorFusion:

    def __init__(self, calibration):
        self.bias = calibration.bias.copy()
        self.mount = calibration.mount[:]

        self.hand = calibration.initial_hand
        self.initial_hand = self.hand

        self.relative = [
            R.identity() for _ in range(3)
        ]

    def update(self, v):

        # Separate accelerometer and gyroscope data
        acc = v[:, :3]

        # Remove gyroscope bias
        corrected = v[:, 3:] - self.bias

        # Convert degrees/s to radians/s
        w = np.radians(corrected)

        # Hand angular velocity
        wh = w[HAND].copy()

        # Incremental hand rotation
        dh = R.from_rotvec(wh * DT)

        # Estimate relative finger orientations
        for i in range(3):

            wf = self.mount[i].apply(w[i])

            q = (
                dh.inv()
                * self.relative[i]
                * R.from_rotvec(wf * DT)
            )

            # Accelerometer correction
            if (
                0.85 < np.linalg.norm(acc[HAND]) < 1.15
                and
                0.85 < np.linalg.norm(acc[i]) < 1.15
            ):

                measured = self.mount[i].apply(
                    unit(acc[i])
                )

                predicted = q.inv().apply(
                    unit(acc[HAND])
                )

                correction = np.cross(
                    measured, predicted
                )

                q = q * R.from_rotvec(
                    ACC_GAIN * correction * DT
                )

            self.relative[i] = q

        # Hand orientation correction
        if 0.85 < np.linalg.norm(acc[HAND]) < 1.15:

            wh += ACC_GAIN * np.cross(
                unit(acc[HAND]),
                self.hand.inv().apply([0, 0, 1])
            )

        # Integrate hand orientation
        self.hand = self.hand * R.from_rotvec(
            wh * DT
        )

        # Relative finger rotation magnitudes
        angles = np.array([
            np.degrees(q.magnitude())
            for q in self.relative
        ])

        # Hand roll, pitch and yaw
        tilt = (
            self.initial_hand.inv() * self.hand
        ).as_euler('xyz', degrees=True)

        return corrected, angles, tilt