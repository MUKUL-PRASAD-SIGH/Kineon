"""Shared feature extractor for the tremor model: the same code builds the training table and scores live windows.

Input: accel in g with gravity included, shape (n, 3), sample rate fs in Hz; optional gyro in rad/s, shape (n, 3).
Output: a dict with exactly FEATURE_NAMES, in that order. Every accel feature is finite for any window the quality
gate accepts, and also for flat or short windows (they come out as zeros). Gyro features are NaN when no gyro
was sent; XGBoost treats NaN as missing.
Spectra follow score.py: detrended per axis, Welch with 2 s segments, power summed across axes.
Bump FEATURE_VERSION whenever a feature's definition changes: a model is only valid for the version it was trained on.
"""
import numpy as np
from scipy.signal import butter, detrend, hilbert, sosfiltfilt, welch

from app.sense.score import HF_BAND, LOW_BAND, PEAK_HALF_WIDTH_HZ, TREMOR_BAND, _band_power

FEATURE_VERSION = 2
FEATURE_NAMES = [
    # v1 (Model_Training.md)
    "low_rms_g", "tremor_rms_g", "hf_rms_g", "dominant_hz", "peak_concentration", "frequency_drift_hz",
    # v2: shape of the rhythm (tremor is steady and narrow, brushing and writing wander)
    "spectral_entropy", "harmonic_ratio", "envelope_cv", "zero_crossing_cv",
    # v2: how the arm moves around the rhythm
    "low_to_tremor_ratio", "axis_dominance", "gravity_angle_drift_deg",
    # v2: gyroscope, when the watch sends it
    "gyro_tremor_rms", "gyro_to_accel_ratio",
]
SSL_HZ, SSL_SECONDS = 30, 10  # ssl-wearables (harnet10) input: 10 s at 30 Hz, shape (3, 300)
SSL_MIN_SECONDS = 9.5         # shorter windows cannot be given to ssl-wearables
MIN_SAMPLES = 16       # below this nothing spectral is meaningful; all accel features are 0
GRAVITY_LOWPASS_HZ = 0.5  # gravity direction = accel low-passed below this
EPS = 1e-9


def _spectrum(a: np.ndarray, fs: float):
    f, p = welch(a, fs=fs, nperseg=min(len(a), int(fs * 2)), axis=0)
    return f, p.sum(axis=1)


def _dominant(f, p) -> float:
    m = (f >= TREMOR_BAND[0]) & (f < TREMOR_BAND[1])
    return float(f[m][np.argmax(p[m])]) if m.any() and p[m].max() > 0 else 0.0


def _bandpass(a: np.ndarray, fs: float) -> np.ndarray:
    hi = min(TREMOR_BAND[1], 0.45 * fs)
    sos = butter(4, [TREMOR_BAND[0], hi], btype="band", fs=fs, output="sos")
    return sosfiltfilt(sos, a, axis=0)


def _main_axis(a: np.ndarray) -> np.ndarray:
    """Project onto the direction of greatest variance, so the result does not depend on how the watch sits."""
    _, _, vt = np.linalg.svd(a - a.mean(axis=0), full_matrices=False)
    return a @ vt[0]


def _cv(x: np.ndarray) -> float:
    m = float(np.mean(x))
    return float(np.std(x) / m) if len(x) > 1 and m > EPS else 0.0


def extract(accel, fs: float, gyro=None) -> dict[str, float]:
    raw = np.asarray(accel, dtype=float)
    out = dict.fromkeys(FEATURE_NAMES, 0.0)
    out["gyro_tremor_rms"] = out["gyro_to_accel_ratio"] = float("nan")
    if raw.ndim != 2 or raw.shape[1] != 3 or len(raw) < MIN_SAMPLES or not np.isfinite(raw).all() or fs <= 0:
        return out

    a = detrend(raw, axis=0)
    f, p = _spectrum(a, fs)
    band = (f >= TREMOR_BAND[0]) & (f < TREMOR_BAND[1])
    band_p = _band_power(f, p, *TREMOR_BAND)
    low_rms = float(np.sqrt(_band_power(f, p, *LOW_BAND)))
    tremor_rms = float(np.sqrt(band_p))
    dom = _dominant(f, p)
    out.update(low_rms_g=low_rms, tremor_rms_g=tremor_rms, hf_rms_g=float(np.sqrt(_band_power(f, p, *HF_BAND))),
               dominant_hz=dom, low_to_tremor_ratio=low_rms / (tremor_rms + EPS) if tremor_rms > EPS else 0.0)
    if band_p <= EPS or not band.any():
        return _gyro(out, gyro, fs, tremor_rms)

    near = band & (np.abs(f - dom) <= PEAK_HALF_WIDTH_HZ)
    out["peak_concentration"] = float(np.trapezoid(p[near], f[near]) / band_p)
    out["frequency_drift_hz"] = float(np.std([_dominant(*_spectrum(s, fs)) for s in np.array_split(a, 3)]))

    q = p[band] / p[band].sum()
    q = q[q > 0]
    out["spectral_entropy"] = float(-(q * np.log(q)).sum() / np.log(band.sum())) if band.sum() > 1 else 0.0

    harm = np.abs(f - 2 * dom) <= PEAK_HALF_WIDTH_HZ / 2
    fund = np.abs(f - dom) <= PEAK_HALF_WIDTH_HZ / 2
    out["harmonic_ratio"] = float(p[harm].sum() / p[fund].sum()) if harm.any() and p[fund].sum() > 0 else 0.0

    per_axis = np.array([_band_power(*welch(a[:, i], fs=fs, nperseg=min(len(a), int(fs * 2))), *TREMOR_BAND)
                         for i in range(3)])
    out["axis_dominance"] = float(per_axis.max() / per_axis.sum()) if per_axis.sum() > 0 else 0.0

    if len(a) > 27:  # sosfiltfilt needs a few filter lengths of signal
        x = _main_axis(_bandpass(a, fs))
        out["envelope_cv"] = _cv(np.abs(hilbert(x)))
        crossings = np.flatnonzero(np.diff(np.signbit(x)))
        out["zero_crossing_cv"] = _cv(np.diff(crossings).astype(float)) if len(crossings) > 2 else 0.0
        sos = butter(2, min(GRAVITY_LOWPASS_HZ, 0.45 * fs), btype="low", fs=fs, output="sos")
        g = sosfiltfilt(sos, raw, axis=0)
        norm = np.linalg.norm(g, axis=1, keepdims=True)
        if (norm > EPS).all():
            u = g / norm
            mean = u.mean(axis=0)
            mean /= np.linalg.norm(mean) + EPS
            out["gravity_angle_drift_deg"] = float(np.degrees(np.std(np.arccos(np.clip(u @ mean, -1, 1)))))
    return _gyro(out, gyro, fs, tremor_rms)


def _gyro(out: dict, gyro, fs: float, accel_tremor_rms: float) -> dict[str, float]:
    if gyro is None:
        return out
    g = np.asarray(gyro, dtype=float)
    if g.ndim != 2 or g.shape[1] != 3 or len(g) < MIN_SAMPLES or not np.isfinite(g).all():
        return out
    f, p = _spectrum(detrend(g, axis=0), fs)
    rms = float(np.sqrt(_band_power(f, p, *TREMOR_BAND)))
    out["gyro_tremor_rms"] = rms
    out["gyro_to_accel_ratio"] = rms / accel_tremor_rms if accel_tremor_rms > EPS else 0.0
    return out


def ssl_input(accel, fs: float) -> np.ndarray | None:
    """First 10 s of a window, linearly resampled to 30 Hz, as (3, 300) float32 in g with gravity; None if under 9.5 s."""
    a = np.asarray(accel, dtype=float)
    seconds = len(a) / fs if fs > 0 else 0.0
    if a.ndim != 2 or a.shape[1] != 3 or seconds < SSL_MIN_SECONDS:
        return None
    t = np.arange(len(a)) / fs
    target = np.arange(SSL_HZ * SSL_SECONDS) / SSL_HZ * min(seconds, SSL_SECONDS) / SSL_SECONDS
    return np.stack([np.interp(target, t, a[:, i]) for i in range(3)]).astype("f4")


def vector(accel, fs: float, gyro=None) -> np.ndarray:
    """Features as an array in FEATURE_NAMES order, for model input."""
    d = extract(accel, fs, gyro)
    return np.array([d[k] for k in FEATURE_NAMES], dtype=float)
