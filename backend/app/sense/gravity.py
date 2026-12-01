"""Rebuild what a raw accelerometer would have measured from gravity-free data plus the gyroscope.

Kineon's watch sends gravity + user acceleration (as a raw accelerometer reads). Some public datasets (PADS) store
Apple's user acceleration, with gravity removed by sensor fusion. Gravity is not constant on a moving wrist: as the
wrist turns, its share on each axis changes, and a rotating (pronation-supination) tremor makes it swing at the
tremor frequency, often the largest part of the accelerometer's tremor signal. So instead of adding a fixed 1 g,
this integrates the gyroscope to rotate gravity with the wrist: in the device frame dg/dt = -omega x g.

The starting orientation is unknown in such data; RESTING_GRAVITY is the direction Kineon's watch measures at rest
(median over the team's rest recordings, docs/pads-evaluation.md). Over a 10 s window gyroscope drift is small.
"""
import numpy as np

# shortcut: from two people's rest recordings on one Apple Watch SE 3; re-measure with more people.
RESTING_GRAVITY = np.array([-0.25, 0.52, -0.82])


def rotate_with_gyro(gyro: np.ndarray, fs: float, g0: np.ndarray = RESTING_GRAVITY) -> np.ndarray:
    """(N, 3) gravity in g in the device frame, starting at g0 (made unit length) and turned by the gyroscope (rad/s)."""
    w = np.asarray(gyro, dtype=float)
    g = np.asarray(g0, dtype=float) / np.linalg.norm(g0)
    out = np.empty_like(w)
    dt = 1.0 / fs
    for k, omega in enumerate(w):
        out[k] = g
        speed = float(np.linalg.norm(omega))
        if speed > 0:
            axis = -omega / speed          # gravity turns opposite to the watch
            th = speed * dt
            g = g * np.cos(th) + np.cross(axis, g) * np.sin(th) + axis * np.dot(axis, g) * (1 - np.cos(th))
    return out


def with_gravity(user_accel: np.ndarray, gyro: np.ndarray, fs: float, g0: np.ndarray = RESTING_GRAVITY) -> np.ndarray:
    """Gravity-free acceleration (g) plus gravity rotated with the wrist: what a raw accelerometer would read."""
    return np.asarray(user_accel, dtype=float) + rotate_with_gyro(gyro, fs, g0)
