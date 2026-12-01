"""Guided tremor exam: the bedside tasks a neurologist uses, measured with the watch.

The patient does each task for 10-30 s with the watch on:
  rest     forearm resting, hand relaxed (rest tremor, MDS-UPDRS 3.17)
  posture  arms held straight out in front (postural tremor, 3.15)
  kinetic  finger to nose, or pouring (kinetic tremor, 3.16)
  loaded   the posture again, holding about 500 g, e.g. a full 500 ml bottle (loading test)
  tapping  the posture again while the OTHER hand taps at a set rate (entrainment test)

For each task: dominant frequency, tremor-band strength, estimated wrist displacement, and constancy (share of
2 s segments with a clear rhythm, as in MDS-UPDRS 3.18). Across tasks: whether tremor is mostly at rest or in
action, whether loading changes its frequency or size, and whether it follows the tapping rhythm.

These are observations for a clinician, never a diagnosis. Wearables measure frequency and amplitude well;
naming the cause needs the clinical examination.
shortcut: every threshold below is a starting point from the literature or a guess; none is validated on Kineon.
"""
import math

import numpy as np
from scipy.signal import detrend

from app.schemas import ExamConditionResult, ExamProfile, MotionWindow
from app.sense.features import extract
from app.sense.score import QUALITY_REASONS, score_window

G = 9.80665
SEGMENT_S = 2.0
PRESENT_CONCENTRATION = 0.5   # a segment has a clear rhythm when this much 3-12 Hz power sits near its peak...
PRESENT_RMS_G = 0.01          # ...and the band is stronger than this (sensor noise is ~0.005 g)
PRESENT_CONSTANCY = 50.0      # a task "has tremor" when at least half its segments do
UPDRS_BANDS_CM = (1.0, 3.0, 10.0)  # MDS-UPDRS 3.15-3.17 amplitude cut-offs: <=1, 1-3, 3-10, >10 cm
PREDOMINANCE_RATIO = 2.0      # rest vs posture displacement ratio that makes one "predominant"
LOAD_SHIFT_HZ = 1.0           # frequency change under load worth reporting
LOAD_AMPLITUDE_RATIO = 1.3    # amplitude increase under load worth reporting
ENTRAIN_TOLERANCE_HZ = 0.5    # tremor this close to the tapping rate is following it
DISCLAIMER = ("Measurements for a clinician to interpret alongside the examination. Kineon does not diagnose. "
              "Wrist displacement understates fingertip amplitude, and the amplitude band is an estimate, "
              "not a clinical rating.")


def displacement_cm(tremor_rms_g: float, hz: float) -> float:
    """Peak-to-peak displacement of a sinusoid with this acceleration RMS: 2 * sqrt(2) * a_rms / (2 pi f)^2."""
    if hz <= 0:
        return 0.0
    return 100.0 * 2.0 * math.sqrt(2.0) * tremor_rms_g * G / (2.0 * math.pi * hz) ** 2


def amplitude_band(cm: float | None, present: bool) -> int | None:
    if cm is None:
        return None
    if not present:
        return 0
    return 1 + sum(cm > edge for edge in UPDRS_BANDS_CM)


def _segments(a: np.ndarray, fs: float) -> list[np.ndarray]:
    n = int(SEGMENT_S * fs)
    return [a[i:i + n] for i in range(0, len(a) - n + 1, n)]


def condition(name: str, windows: list[MotionWindow]) -> ExamConditionResult:
    refused, feats, segs_present, segs_total = [], [], 0, 0
    for w in windows:
        r = score_window(w.accel, w.sample_rate_hz)
        if r.status == "insufficient_data" and r.reason in QUALITY_REASONS:
            refused.append(r.reason)
            continue
        a = detrend(np.asarray(w.accel, dtype=float), axis=0)
        feats.append(extract(w.accel, w.sample_rate_hz, w.gyro))
        for seg in _segments(a, w.sample_rate_hz):
            f = extract(seg, w.sample_rate_hz)
            segs_total += 1
            segs_present += f["peak_concentration"] >= PRESENT_CONCENTRATION and f["tremor_rms_g"] >= PRESENT_RMS_G
    if not feats:
        return ExamConditionResult(condition=name, windows_used=0, present=False, refused=refused)
    hz = float(np.median([f["dominant_hz"] for f in feats]))
    rms = float(np.median([f["tremor_rms_g"] for f in feats]))
    constancy = 100.0 * segs_present / segs_total if segs_total else 0.0
    present = constancy >= PRESENT_CONSTANCY
    cm = displacement_cm(rms, hz)
    return ExamConditionResult(
        condition=name, windows_used=len(feats), present=present, dominant_hz=round(hz, 2),
        tremor_rms_g=round(rms, 4), displacement_cm=round(cm, 3), constancy_pct=round(constancy, 1),
        amplitude_band_estimate=amplitude_band(cm, present), refused=refused,
    )


def profile(pid: str, windows: dict[str, list[MotionWindow]], tapping_hz: float | None = None) -> ExamProfile:
    results = {name: condition(name, ws) for name, ws in windows.items() if ws}
    notes: list[str] = []
    rest, posture = results.get("rest"), results.get("posture")

    activation = "incomplete"
    if rest and posture and rest.windows_used and posture.windows_used:
        if not rest.present and not posture.present:
            activation = "none_detected"
            notes.append("No clear tremor rhythm at rest or in posture.")
        else:
            ratio = (rest.displacement_cm or 0) / max(posture.displacement_cm or 0, 1e-6)
            if rest.present and (not posture.present or ratio >= PREDOMINANCE_RATIO):
                activation = "rest_predominant"
                notes.append("Tremor is mainly at rest, and smaller when the arms are held out. "
                              "Rest-predominant tremor is typical of, but not specific to, Parkinson's disease.")
            elif posture.present and (not rest.present or ratio <= 1 / PREDOMINANCE_RATIO):
                activation = "action_predominant"
                notes.append("Tremor is mainly when holding a posture, and smaller at rest. "
                              "Action-predominant tremor is typical of, but not specific to, essential tremor.")
            else:
                activation = "rest_and_action"
                notes.append("Tremor is present both at rest and in posture.")

    kinetic = results.get("kinetic")
    if kinetic and kinetic.present and posture and posture.windows_used:
        if (kinetic.displacement_cm or 0) > PREDOMINANCE_RATIO * max(posture.displacement_cm or 0, 1e-6):
            notes.append("Tremor grows during movement (finger to nose or pouring) compared with holding still.")

    shift = amp_ratio = None
    loaded = results.get("loaded")
    if loaded and loaded.present and posture and posture.present:
        shift = round((loaded.dominant_hz or 0) - (posture.dominant_hz or 0), 2)
        amp_ratio = round((loaded.tremor_rms_g or 0) / max(posture.tremor_rms_g or 0, 1e-6), 2)
        if abs(shift) >= LOAD_SHIFT_HZ:
            notes.append(f"Frequency changed by {shift:+.1f} Hz with the weight. A frequency that moves with load "
                         "points to a mechanical-reflex component (as in enhanced physiological tremor); a central "
                         "tremor usually keeps its frequency.")
        else:
            notes.append("Frequency stayed the same with the weight.")
        if amp_ratio >= LOAD_AMPLITUDE_RATIO:
            notes.append(f"Tremor was {amp_ratio:.1f} times stronger with the weight. Clinicians note amplitude "
                         "increase under load as one of the signs looked for in functional tremor.")

    entrains = None
    tapping = results.get("tapping")
    if tapping_hz and tapping and tapping.present and posture and posture.present:
        own = posture.dominant_hz or 0
        moved = abs((tapping.dominant_hz or 0) - tapping_hz) <= ENTRAIN_TOLERANCE_HZ
        entrains = bool(moved and abs(own - tapping_hz) > ENTRAIN_TOLERANCE_HZ)
        if entrains:
            notes.append(f"While the other hand tapped at {tapping_hz:.1f} Hz, the tremor moved from {own:.1f} Hz to "
                         "that rhythm (entrainment). Clinicians look for entrainment as a feature of functional "
                         "tremor; it needs their assessment.")
        else:
            notes.append("The tremor kept its own rhythm while the other hand tapped.")

    for r in results.values():
        if r.refused:
            notes.append(f"{len(r.refused)} {r.condition} window(s) could not be used: {', '.join(sorted(set(r.refused)))}.")
    return ExamProfile(patient_id=pid, conditions=list(results.values()), activation=activation,
                       load_frequency_shift_hz=shift, load_amplitude_ratio=amp_ratio, entrains_to_tapping=entrains,
                       observations=notes, disclaimer=DISCLAIMER)
