import numpy as np
from scipy.spatial.transform import Rotation as R
from .config import *

class Calibration:
    def __init__(self):
        self.phase = 'static'
        self.samples = []
        self.bias = np.zeros((4, 3))
        self.mount = [R.identity() for _ in range(3)]
        self.initial_hand = R.identity()
        self.status = 'Keep hand OPEN and STILL for 3 seconds'
        self.events = []

    def reject(self, reason):
        self.events.append(dict(stage=self.phase, accepted=False, reason=reason))
        self.samples.clear()
        self.status = reason

    def update(self, v):
        if self.phase == 'run':
            return
        self.samples.append(v.copy())
        n = DYNAMIC_SAMPLES if self.phase == 'dynamic' else STATIC_SAMPLES
        if len(self.samples) < n:
            return
        a = np.array(self.samples)
        if self.phase in ('static', 'zero'):
            if np.max(np.std(a[:,:,3:], axis=0)) > 2 or np.max(np.std(a[:,:,:3], axis=0)) > .05:
                self.reject('Movement detected — keep open hand still; retrying')
                return
            self.bias = a[:,:,3:].mean(axis=0)
            if self.phase == 'zero':
                g = a[:,HAND,:3].mean(axis=0)
                if np.linalg.norm(g) < .1:
                    self.reject('Invalid gravity measurement; retrying')
                    return
                self.initial_hand, _ = R.align_vectors([0,0,1], g / np.linalg.norm(g))
                self.events.append(dict(stage='zero', accepted=True, bias=self.bias.tolist()))
                self.phase = 'run'
                self.status = 'Calibrated — E to arm, Space to disarm'
            else:
                self.events.append(dict(stage='static', accepted=True, bias=self.bias.tolist()))
                self.phase = 'dynamic'
                self.status = 'Keep fingers straight; rotate around multiple axes for 10 seconds'
        else:
            w = a[:,:,3:] - self.bias
            mask = np.linalg.norm(w[:,HAND], axis=1) > 15
            target = w[mask,HAND]
            if len(target) < 80:
                self.reject('Not enough motion — retry dynamic calibration')
                return
            s = np.linalg.svd(target, compute_uv=False)
            if s[1] < .2*s[0]:
                self.reject('Rotate around at least two distinct axes — retrying')
                return
            fitted, errors = [], []
            for i in range(3):
                rot, _ = R.align_vectors(target, w[mask,i])
                error = np.sqrt(np.mean(np.sum((rot.apply(w[mask,i])-target)**2, axis=1)))
                scale = np.sqrt(np.mean(np.sum(target**2, axis=1)))
                fitted.append(rot)
                errors.append(float(error/scale))
            accepted = max(errors[1:]) <= .30
            self.events.append(dict(stage='dynamic', accepted=accepted, errors=errors, matrices=[r.as_matrix().tolist() for r in fitted], valid_samples=int(mask.sum()), singular_values=s.tolist()))
            if not accepted:
                self.samples.clear()
                self.status = 'Poor index/middle fit — keep fingers rigid and retry'
                return
            self.mount = fitted
            self.phase = 'zero'
            self.status = 'Return to open hand and hold STILL for 3 seconds'
        self.samples.clear()

    def snapshot(self):
        return dict(phase=self.phase, bias=self.bias.tolist(), mounting_matrices=[r.as_matrix().tolist() for r in self.mount], initial_hand_quaternion_xyzw=self.initial_hand.as_quat().tolist(), attempts=self.events)
