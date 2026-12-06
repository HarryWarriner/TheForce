import numpy as np
from scipy.spatial.transform import Rotation as R
from .config import STATIC_SAMPLES, DYNAMIC_SAMPLES, HAND

class Calibration:
    def __init__(self):
        self.phase = 'static'
        self.samples = []
        self.bias = np.zeros((4, 3))

        self.mount = []

        for i in range(3):
            self.mount.append(R.identity())

        self.initial_hand = R.identity()
        self.status = 'Still open Hand for 3 seconds'
        self.events = []

    def reject(self, reason):
        self.events.append({
            'stage':self.phase,
            'accepted' : False,
            'reason' : reason
        })

        self.samples.clear()
        self.status = reason

    def update(self, v):
        if self.phase == 'run':
            return
        
        self.samples.append(v.copy())

        if self.phase == 'dynamic':
            required_samples = DYNAMIC_SAMPLES
        else:
            required_samples = STATIC_SAMPLES

        if len(self.samples) < required_samples:
            return

        data = np.array(self.samples)

        if self.phase == 'static':
            self.static_calibration(data)

        elif self.phase == 'dynamic':
            self.dynamic_calibration(data)

        elif self.phase == 'zero':
            self.zero_calibration(data)

        self.samples.clear()

    def check_stationary(self, data):
        gyro_data = data[:, :, 3:]
        accel_data = data[:, :, :3]

        gyro_std = np.std(gyro_data, axis=0)
        accel_std = np.std(accel_data, axis=0)

        max_gyro_std = np.max(gyro_std)
        max_accel_std = np.max(accel_std)

        if max_gyro_std > 2:
            return False

        if max_accel_std > 0.05:
            return False

        return True

    def static_calibration(self,data):
        
        if not self.check_stationary(data):
            self.reject(
                'Movement occured, keep open hand still, trying again'
            )
            return

        gyro_data = data[:, :, 3:]
        self.bias = np.mean(gyro_data, axis=0)

        self.events.append({
            'stage': 'static',
            'accepted': True,
            'bias': self.bias.tolist()
        })

        self.phase = 'dynamic'
        self.status = (
            'Keep fingers straight, rotate around multiple axes for 10 seconds'
        )

    def dynamic_calibration(self, data):
        gyro_data = data[:, :, 3:]
        corrected_gyro = gyro_data - self.bias

        hand_gyro = corrected_gyro[:, HAND]
        hand_speed = np.linalg.norm(hand_gyro, axis=1)

        moving = hand_speed > 15
        target = hand_gyro[moving]

        if len(target) < 80:
            self.reject(
                'Not enough motion, retry dynamic calibration'
            )
            return

        singular_values = np.linalg.svd(
            target, compute_uv=False
        )

        if singular_values[1] < 0.2 * singular_values[0]:
            self.reject(
                'Rotate around at least two distinct axes — retrying'
            )
            return

        fitted = []
        errors = []

        for i in range(3):
            finger_gyro = corrected_gyro[moving, i]

            rotation, _ = R.align_vectors(target, finger_gyro)

            aligned_gyro = rotation.apply(finger_gyro)
            difference = aligned_gyro - target

            squared_error = difference ** 2
            total_squared_error = np.sum(squared_error, axis=1)

            mean_squared_error = np.mean(total_squared_error)
            error = np.sqrt(mean_squared_error)

            target_squared = target ** 2
            target_magnitude = np.sum(target_squared, axis=1)
            scale = np.sqrt(np.mean(target_magnitude))

            normalised_error = error / scale

            fitted.append(rotation)
            errors.append(float(normalised_error))

        # Only index and middle fingers determine acceptance
        if max(errors[1:]) <= 0.30:
            accepted = True
        else:
            accepted = False

        matrices = []

        for rotation in fitted:
            matrix = rotation.as_matrix().tolist()
            matrices.append(matrix)

        self.events.append({
            'stage': 'dynamic',
            'accepted': accepted,
            'errors': errors,
            'matrices': matrices,
            'valid_samples': int(moving.sum()),
            'singular_values': singular_values.tolist()
        })

        if not accepted:
            self.status = (
                'Poor index/middle fit, keep fingers rigid and retry'
            )
            return

        self.mount = fitted
        self.phase = 'zero'
        self.status = (
            'Return to open hand and hold STILL for 3 seconds'
        )

    def zero_calibration(self, data):
        if not self.check_stationary(data):
            self.reject(
                ' Movement Occured, keep open hand still, trying again'
            )
            return

        gyro_data = data[:, :, 3:]
        self.bias = np.mean(gyro_data,axis=0)

        hand_accel = data[:, HAND, :3]
        gravity = np.mean(hand_accel, axis=0)

        gravity_magnitude = np.linalg.norm(gravity)

        if gravity_magnitude < 0.1:
            self.reject(
                'Invalid gravity measurement; retrying'
            )
            return

        gravity_direction = gravity / gravity_magnitude

        self.initial_hand, _ = R.align_vectors(
            [0, 0, 1], gravity_direction
        )

        self.events.append({
            'stage': 'zero',
            'accepted': True,
            'bias': self.bias.tolist()
        })

        self.phase = 'run'
        self.status = 'Calibrated: E to arm, Space to disarm'

    def snapshot(self):
        matrices = []

        for rotation in self.mount:
            matrix = rotation.as_matrix().tolist()
            matrices.append(matrix)

        quaternion = self.initial_hand.as_quat().tolist()

        return {
            'phase': self.phase,
            'bias': self.bias.tolist(),
            'mounting_matrices': matrices,
            'initial_hand_quaternion_xyzw' : quaternion,
            'attempts': self.events
        }