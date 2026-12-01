"""External test on Monipar: real Parkinson's tremor recorded with an off-the-shelf smartwatch, labelled per sample.

Monipar (Zenodo 10.5281/zenodo.8104853, CC BY 4.0; Sigcha et al., Frontiers in Neurology 14:1326640, 2023):
a smartwatch on the wrist, triaxial accelerometer in m/s^2 with gravity included, about 50 Hz (timestamps give
52.6 Hz), no gyroscope. 6 supervised Parkinson's patients and 7 healthy people did 8 exercises once a week. During
the supervised patients' rest, every sample has a clinician's tremor grade: 0 no tremor, 1 slight (< 1 cm),
2 mild (1-3 cm), -1 not labelled. None of it is in Kineon's training data, so this is a held-out test.

What it measures, window by window (10 s, the watch's window length):
  - tremor found: patient rest windows where at least 80% of samples are graded 1 or 2 (reported by grade);
  - false tremor: patient rest windows graded 0 throughout, and healthy people in every exercise (rest, arms out,
    hand-to-chest, finger tapping, open-close, turning the hand, standing up, walking). Healthy exercises are the
    look-alikes: fast, rhythmic voluntary hand movement.
Windows that mix grades, are unlabelled, or straddle two exercises are skipped. Each trial is resampled to exactly
50 Hz from its timestamps and converted to g, then scored with app.sense.score and the model gate as /v1/windows
scores a watch window (no gyroscope, like the watch's all-day recorder).

Download only these files from https://zenodo.org/records/8104853 into backend/data/monipar/ (about 20 MB):
  MONIPAR_PD_SUPERVISED.mat, MONIPAR_PD_SUPERVISED_TREMOR_LABEL.mat, MONIPAR_HEALTHYCONTROL.mat

Run from backend/:
  PYTHONPATH=. uv run python ../scripts/eval_monipar.py data/monipar [--model data/models/<file>.onnx]
The per-window CSV goes to --out (default data/monipar_eval, outside Git).
"""
import argparse
import collections
import csv
from pathlib import Path

import numpy as np
import scipy.io

from app.sense.model_gate import load_gate
from app.sense.score import QUALITY_REASONS, score_window

G = 9.80665
FS = 50.0
WIN = 500            # 10 s at 50 Hz
POSITIVE_SHARE = 0.8  # a tremor window: at least this share of its samples graded 1 or 2
SAME_TASK_SHARE = 0.9  # a healthy window: at least this share of its samples in one exercise
RULES_CUTOFF = 45.0    # rules alone: tremor when the score is at least this (the PADS cutoff, docs/pads-evaluation.md)
TASKS = {0: "transition", 1: "rest", 2: "arms out", 3: "hand to chest", 4: "finger tapping", 5: "open-close hand",
         6: "turn hand", 7: "stand up", 8: "walking"}


def trials(cells: np.ndarray):
    for i in range(cells.shape[0]):
        for j in range(cells.shape[1]):
            if cells[i, j].size:
                yield i, j


def resample(x: np.ndarray, extra: list[np.ndarray]) -> tuple[np.ndarray, list[np.ndarray]]:
    """Accel (n, 3) in g on an exact 50 Hz grid; per-sample labels carried by nearest sample."""
    t = x[:, 0] / 1000.0
    order = np.argsort(t, kind="stable")
    t, x = t[order], x[order]
    keep = np.concatenate([[True], np.diff(t) > 0])
    t, x = t[keep], x[keep]
    grid = np.arange(t[0], t[-1], 1 / FS)
    acc = np.column_stack([np.interp(grid, t, x[:, k]) for k in (1, 2, 3)]) / G
    idx = np.clip(np.searchsorted(t, grid), 0, len(t) - 1)
    return acc, [np.asarray(e, float).ravel()[order][keep][idx] for e in extra]


def decide(acc: np.ndarray, gate, cutoff: float):
    rules = score_window(acc, FS)
    if rules.status != "ok" and rules.reason in QUALITY_REASONS:
        return "quality", None, rules
    by_rules = "tremor" if rules.status == "ok" and (rules.tremor_score or 0) >= cutoff else "not_tremor"
    if gate is None:
        return by_rules, None, rules
    p = gate.probability(acc, FS, None)
    if p is None:
        return by_rules, None, rules
    d = "tremor" if p >= gate.tremor_at_or_above else "not_tremor" if p <= gate.not_tremor_at_or_below else "unsure"
    return d, p, rules


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("monipar_dir", type=Path)
    ap.add_argument("--model", help="a .onnx model with its .meta.json next to it")
    ap.add_argument("--out", type=Path, default=Path("data/monipar_eval"))
    ap.add_argument("--rules-cutoff", type=float, default=RULES_CUTOFF, help="rules-only tremor score cutoff")
    a = ap.parse_args()
    gate, err = load_gate(a.model)
    if a.model and gate is None:
        raise SystemExit(f"model not loaded: {err}")

    d = a.monipar_dir
    groups = []  # (subject prefix, raw cells, tremor label cells); the remote group is optional
    for name, prefix in (("SUPERVISED", "sup"), ("REMOTE", "rem")):
        if (d / f"MONIPAR_PD_{name}.mat").exists():
            groups.append((prefix, scipy.io.loadmat(d / f"MONIPAR_PD_{name}.mat")[f"{name}_RAWDATA"],
                           scipy.io.loadmat(d / f"MONIPAR_PD_{name}_TREMOR_LABEL.mat")[f"{name}_TREMOR_LABEL"]))
    hc_raw = scipy.io.loadmat(d / "MONIPAR_HEALTHYCONTROL.mat")["HEALTHYCONTROL_RAWDATA"]

    counts = collections.defaultdict(collections.Counter)
    rows = []

    def add(group, subject, week, start, acc, truth):
        decision, p, rules = decide(acc, gate, a.rules_cutoff)
        counts[group][decision] += 1
        rows.append([group, subject, week, start, truth, rules.status, rules.reason, rules.tremor_score,
                     rules.dominant_hz, None if p is None else round(float(p), 4), decision])

    for prefix, pd_raw, pd_lab in groups:
        for i, j in trials(pd_raw):
            x = np.asarray(pd_raw[i, j], float)
            lab = pd_lab[i, j]
            if not lab.size or len(np.asarray(lab).ravel()) != len(x):
                continue
            acc, (grade,) = resample(x, [lab])
            for s in range(0, len(acc) - WIN + 1, WIN):
                g = grade[s:s + WIN]
                who = f"{prefix}{i + 1}"
                if (g >= 1).mean() >= POSITIVE_SHARE:
                    level = int(np.round(np.median(g[g >= 1])))
                    add(f"Parkinson's rest, tremor grade {level}", who, j + 1, s / FS, acc[s:s + WIN], "tremor")
                elif (g == 0).all():
                    add("Parkinson's rest, graded no tremor", who, j + 1, s / FS, acc[s:s + WIN], "no tremor")

    for i, j in trials(hc_raw):
        x = np.asarray(hc_raw[i, j], float)
        acc, (task,) = resample(x, [x[:, 4]])
        for s in range(0, len(acc) - WIN + 1, WIN):
            t = task[s:s + WIN].astype(int)
            top = int(np.bincount(t, minlength=9).argmax())
            if (t == top).mean() >= SAME_TASK_SHARE and top != 0:
                add(f"Healthy, {TASKS[top]}", f"hc{i + 1}", j + 1, s / FS, acc[s:s + WIN], "no tremor")

    a.out.mkdir(parents=True, exist_ok=True)
    out_csv = a.out / ("windows-" + (gate.version if gate else "rules") + ".csv")
    with open(out_csv, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["group", "subject", "week", "start_s", "truth", "rules_status", "rules_reason", "rules_score",
                    "rules_hz", "model_p", "decision"])
        w.writerows(rows)

    print(f"Detector: {gate.version if gate else f'rules only (tremor when score >= {a.rules_cutoff:g})'}")
    print(f"Per-window CSV: {out_csv}\n")
    print(f"{'group':42}{'windows':>8}{'tremor':>9}{'unsure':>8}{'refused':>9}")
    for name in sorted(counts, key=lambda k: (not k.startswith("Parkinson's rest, tremor"), k)):
        c = counts[name]
        judged = c["tremor"] + c["not_tremor"] + c["unsure"]
        pct = lambda k: f"{100 * c[k] / judged:5.1f}%" if judged else "    -"
        print(f"{name:42}{judged:>8}{pct('tremor'):>9}{pct('unsure'):>8}{c['quality']:>9}")
    print("\n'tremor' is the share of judged windows answered tremor: wanted high for the graded-tremor rows "
          "(tremor found), low for every other row (false tremor). 'refused' failed the quality gate.")

    # Threshold-free: how well the detector's number ranks tremor windows above the others (AUC, 0.5 = chance).
    judged = [r for r in rows if r[-1] != "quality"]
    def value(r):
        if r[9] is not None:
            return r[9]
        return (r[7] or 0.0) if r[5] == "ok" else 0.0
    def auc(pos, neg):
        if not pos or not neg:
            return float("nan")
        v = np.array(pos + neg)
        ranks = np.empty(len(v))
        ranks[np.argsort(v, kind="mergesort")] = np.arange(1, len(v) + 1)
        for x in np.unique(v):  # average ranks for ties
            ranks[v == x] = ranks[v == x].mean()
        return (ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))
    pos = [value(r) for r in judged if r[4] == "tremor"]
    what = "model probability" if gate else "rules score"
    print(f"\nAUC of the {what} (tremor windows vs ...):")
    for label, test in (("patients at rest graded no tremor", lambda g: g == "Parkinson's rest, graded no tremor"),
                        ("healthy people at rest", lambda g: g == "Healthy, rest"),
                        ("healthy people in every exercise", lambda g: g.startswith("Healthy")),
                        ("all non-tremor windows", lambda g: not g.startswith("Parkinson's rest, tremor"))):
        print(f"  {label:36}{auc(pos, [value(r) for r in judged if test(r[0])]):6.3f}")

    per = collections.defaultdict(collections.Counter)
    for r in judged:
        if r[4] == "tremor":
            per[r[1]][r[-1]] += 1
    print(f"\nTremor found per patient ({len(per)} patients with graded tremor windows):")
    for who, c in sorted(per.items(), key=lambda kv: -sum(kv[1].values())):
        n = sum(c.values())
        print(f"  {who:6}{n:5} windows  {100 * c['tremor'] / n:5.1f}% found")
    if per:
        print(f"  median across patients: {np.median([100 * c['tremor'] / sum(c.values()) for c in per.values()]):.1f}%")


if __name__ == "__main__":
    main()
