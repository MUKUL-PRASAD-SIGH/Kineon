"""Cut real clinical test cases out of Monipar for the clinical replay (POST /v2/patients/{pid}/clinical-replay).

Monipar (Zenodo 10.5281/zenodo.8104853, CC BY 4.0; Sigcha et al., Frontiers in Neurology 14:1326640, 2023): a
smartwatch on the wrist, accelerometer with gravity, about 50 Hz, recorded during a weekly exam of 8 exercises. In the
supervised group a clinician graded rest tremor for every sample (MDS-UPDRS 0 none, 1 slight < 1 cm, 2 mild 1-3 cm).
None of it is in Kineon's training data.

Two cases, each one whole exam played back unchanged (only resampled to exactly 50 Hz and converted to g):
  monipar-sup4-w6  SUPERVISED_4, week 6: man, 70, diagnosed 2013, Hoehn & Yahr 1. Rest tremor graded mild in most
                   rest periods; it stops during the action exercises and comes back at rest.
  monipar-hc3-w3   Healthy control 3, week 3: the same exam, no tremor. Fast, rhythmic hand exercises included.

Download the Monipar files into backend/data/monipar/ (see scripts/eval_monipar.py), then from backend/:
  PYTHONPATH=. uv run python ../scripts/make_clinical_cases.py data/monipar
Writes data/clinical_cases/<id>.json (outside Git: health data, even public, stays out of the repo).
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import scipy.io

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_monipar import FS, POSITIVE_SHARE, TASKS, WIN, resample  # noqa: E402

SOURCE = {
    "dataset": "Monipar",
    "citation": "Sigcha L. et al., Frontiers in Neurology 14:1326640 (2023)",
    "licence": "CC BY 4.0",
    "url": "https://doi.org/10.5281/zenodo.8104853",
}
CASES = [
    {"id": "monipar-sup4-w6", "group": "SUPERVISED", "row": 3, "week": 6,
     "title": "Parkinson's rest tremor (real patient)",
     "person": "SUPERVISED_4: man, 70, symptoms since 2012, diagnosed 2013, Hoehn & Yahr stage 1",
     "description": "One weekly exam with a smartwatch on the wrist. A clinician graded rest tremor sample by sample: "
                    "mild (MDS-UPDRS 2, 1-3 cm) in most rest periods. The tremor stops during the action exercises "
                    "and comes back at rest."},
    {"id": "monipar-hc3-w3", "group": "HEALTHYCONTROL", "row": 2, "week": 3,
     "title": "Healthy person, same exam (real control)",
     "person": "Healthy control 3",
     "description": "The same weekly exam by a person without Parkinson's: rest, arms out, finger tapping, fast "
                    "open-close and turning of the hand, standing up, walking. No tremor."},
]


def build(d: Path, case: dict) -> dict:
    g = case["group"]
    raw = scipy.io.loadmat(d / (f"MONIPAR_PD_{g}.mat" if g != "HEALTHYCONTROL" else "MONIPAR_HEALTHYCONTROL.mat"))
    x = np.asarray(raw[f"{g}_RAWDATA"][case["row"], case["week"] - 1], float)
    if g != "HEALTHYCONTROL":
        lab = np.asarray(scipy.io.loadmat(d / f"MONIPAR_PD_{g}_TREMOR_LABEL.mat")[f"{g}_TREMOR_LABEL"]
                         [case["row"], case["week"] - 1], float).ravel()
    else:
        lab = np.zeros(len(x))  # healthy: no tremor anywhere
    acc, (task, grade) = resample(x, [x[:, 4], lab])
    windows = []
    for s in range(0, len(acc) - WIN + 1, WIN):
        t = task[s:s + WIN].astype(int)
        gr = grade[s:s + WIN]
        top = int(np.bincount(t, minlength=9).argmax())
        graded = gr[gr >= 0]
        windows.append({
            "offset_s": s / FS,
            "exercise": TASKS[top],
            # the clinician's grade for the window: only when nearly all of it is graded and one grade dominates
            "clinician_grade": int(np.round(np.median(graded))) if len(graded) >= POSITIVE_SHARE * WIN else None,
            "accel": [[round(float(v), 4) for v in row] for row in acc[s:s + WIN]],
        })
    return {**{k: v for k, v in case.items() if k not in ("group", "row")}, "source": SOURCE,
            "sample_rate_hz": FS, "window_s": WIN / FS, "windows": windows}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("monipar_dir", type=Path)
    ap.add_argument("--out", type=Path, default=Path("data/clinical_cases"))
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    for case in CASES:
        c = build(a.monipar_dir, case)
        (a.out / f"{c['id']}.json").write_text(json.dumps(c, separators=(",", ":")))
        graded = sum((w["clinician_grade"] or 0) >= 1 for w in c["windows"])
        print(f"{c['id']}: {len(c['windows'])} windows ({len(c['windows']) * c['window_s']:.0f} s), "
              f"{graded} graded tremor by the clinician")


if __name__ == "__main__":
    main()
