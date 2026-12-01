"""Rebuilding gravity from the gyroscope for gravity-free datasets (app/sense/gravity.py)."""
import numpy as np

from app.sense.gravity import rotate_with_gyro, with_gravity


def test_still_watch_keeps_its_gravity():
    g = rotate_with_gyro(np.zeros((500, 3)), 50.0, np.array([0, 0, -1.0]))
    assert np.allclose(g, [0, 0, -1.0])


def test_quarter_turn_moves_gravity_to_another_axis():
    # Turning the watch about x at pi/2 rad/s for 1 s moves gravity from -z onto the y axis, keeping 1 g.
    g = rotate_with_gyro(np.tile([np.pi / 2, 0, 0], (1000, 1)), 1000.0, np.array([0, 0, -1.0]))
    assert np.allclose(np.linalg.norm(g, axis=1), 1.0)
    assert abs(abs(g[-1, 1]) - 1.0) < 0.01 and abs(g[-1, 2]) < 0.01


def test_rotating_tremor_shows_up_in_the_accelerometer():
    # A 5 Hz wrist rotation with no linear motion: user acceleration is zero, but a raw accelerometer sees gravity swing.
    t = np.arange(500) / 50.0
    gyro = np.column_stack([0.5 * np.sin(2 * np.pi * 5 * t), np.zeros_like(t), np.zeros_like(t)])
    a = with_gravity(np.zeros((500, 3)), gyro, 50.0, np.array([0, -0.7, -0.7]))
    assert np.allclose(np.median(np.linalg.norm(a, axis=1)), 1.0, atol=0.01)
    assert (a - a.mean(0)).std(0).max() > 0.005
