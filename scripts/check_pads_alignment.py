"""Check how well PADS healthy-control rest windows line up with Kineon rest recordings (feature gaps and a
"which dataset?" classifier, with a one-PADS-person-vs-the-rest baseline). Exploratory; see docs/pads-evaluation.md.
Run from backend/ after build_training_set.py (needs data/training/windows.csv, data/capture/, data/pads/):
  uv run --no-project --python 3.13 --with numpy --with scipy --with pandas --with scikit-learn python ../scripts/check_pads_alignment.py
"""
import glob, json, sys
import numpy as np, pandas as pd
from scipy.signal import decimate
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score, StratifiedKFold
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
sys.path.insert(0, ".")
from app.sense.features import FEATURE_NAMES, extract

# Ours: p01 rest windows (labels from the training set, raw signal from the capture file).
tr = pd.read_csv("data/training/windows.csv", dtype={"window_id": str, "started_at": str})
raw = {}
for l in open("data/capture/2026-12-01.ndjson"):
    d = json.loads(l); raw[d.get("started_at")] = d
ours_rows, gvecs = [], []
for _, r in tr[tr.label == "rest"].iterrows():
    d = raw.get(r.started_at)
    if d is None: continue
    a = np.array(d["accel"]); g = np.array(d["gyro"]) if d.get("gyro") else None
    gvecs.append(a.mean(0)); ours_rows.append(extract(a, d["sample_rate_hz"], g))
ours = pd.DataFrame(ours_rows)
gdir = np.median(np.array(gvecs), 0); gdir = gdir / np.linalg.norm(gdir)
print(f"ours: {len(ours)} rest windows; median gravity direction on this watch {np.round(gdir, 2)}")

# PADS healthy controls, rest tasks, three ways.
cond = {json.load(open(f))["id"]: json.load(open(f))["condition"] for f in glob.glob("data/pads/patients/*.json")}
hc = [p for p, c in cond.items() if c == "Healthy"]
var = {"A raw (100 Hz, no gravity)": [], "B 50 Hz + 1 g on z": [], "C 50 Hz + this watch's gravity": []}
for pid in hc:
    for task in ("Relaxed", "RelaxedTask"):
        for wrist in ("LeftWrist", "RightWrist"):
            f = f"data/pads/movement/timeseries/{pid}_{task}_{wrist}.txt"
            try: x = np.loadtxt(f, delimiter=",")
            except OSError: continue
            for s in range(0, len(x) - 999, 1000):  # 10 s pieces at 100 Hz
                seg = x[s:s + 1000]; acc, gyr = seg[:, 1:4], seg[:, 4:7]
                var["A raw (100 Hz, no gravity)"].append(extract(acc, 100.0, gyr))
                a50 = decimate(acc, 2, axis=0, zero_phase=True); g50 = decimate(gyr, 2, axis=0, zero_phase=True)
                var["B 50 Hz + 1 g on z"].append(extract(a50 + [0, 0, 1.0], 50.0, g50))
                var["C 50 Hz + this watch's gravity"].append(extract(a50 + gdir, 50.0, g50))
print(f"PADS: {len(var['A raw (100 Hz, no gravity)'])} rest windows from {len(hc)} healthy people\n")

rows, summary = [], []
for name, lst in var.items():
    p = pd.DataFrame(lst)
    # Per feature: distance of our median from PADS's median, in PADS interquartile ranges.
    for f in FEATURE_NAMES:
        iqr = p[f].quantile(.75) - p[f].quantile(.25)
        rows.append({"variant": name[:1], "feature": f, "ours_median": ours[f].median(), "pads_median": p[f].median(),
                     "gap_in_IQRs": abs(ours[f].median() - p[f].median()) / iqr if iqr else np.nan})
    X = pd.concat([ours, p]).fillna(0)[FEATURE_NAMES].to_numpy(); y = np.r_[np.ones(len(ours)), np.zeros(len(p))]
    auc = cross_val_score(make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=2000)),
                          X, y, cv=StratifiedKFold(5, shuffle=True, random_state=0), scoring="roc_auc").mean()
    summary.append((name, auc))
t = pd.DataFrame(rows).pivot(index="feature", columns="variant", values="gap_in_IQRs").round(2)
meds = pd.DataFrame(rows).pivot(index="feature", columns="variant", values="pads_median").round(4)
t.insert(0, "ours_median", pd.DataFrame(rows).groupby("feature").ours_median.first().round(4))
print("Gap between our median and PADS median, in PADS IQRs (0 = same, >1 = clearly different):")
print(t.to_string())
print("\n'Which dataset?' classifier (ROC AUC; 0.5 = can't tell them apart, 1.0 = completely different):")
for n, a in summary: print(f"  {n:34} {a:.3f}")

# --- Second round: convert OUR data to PADS style (remove gravity + slow movement like Apple's user acceleration) ---
from scipy.signal import butter, sosfiltfilt
def user_accel(a, fs, fc):
    sos = butter(2, fc, btype="highpass", fs=fs, output="sos")
    return sosfiltfilt(sos, a, axis=0)
pads_A = pd.DataFrame(var["A raw (100 Hz, no gravity)"])
pads_50 = pd.DataFrame([extract(decimate(np.loadtxt(f, delimiter=",")[s:s+1000, 1:4], 2, axis=0, zero_phase=True), 50.0,
                                decimate(np.loadtxt(f, delimiter=",")[s:s+1000, 4:7], 2, axis=0, zero_phase=True))
                        for f in [f"data/pads/movement/timeseries/{p}_{t}_{w}.txt" for p in hc for t in ("Relaxed", "RelaxedTask")
                                  for w in ("LeftWrist", "RightWrist")] if __import__("os").path.exists(f)
                        for s in range(0, len(np.loadtxt(f, delimiter=",")) - 999, 1000)])
SHAPE = ["dominant_hz", "peak_concentration", "frequency_drift_hz", "spectral_entropy", "harmonic_ratio",
         "envelope_cv", "zero_crossing_cv", "axis_dominance"]
NO_GRAVITY = [f for f in FEATURE_NAMES if f != "gravity_angle_drift_deg"]
def auc(a, b, feats):
    X = pd.concat([a, b]).fillna(0)[feats].to_numpy(); y = np.r_[np.ones(len(a)), np.zeros(len(b))]
    return cross_val_score(make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=2000)),
                           X, y, cv=StratifiedKFold(5, shuffle=True, random_state=0), scoring="roc_auc").mean()
print("\nRound 2: 'which dataset?' AUC (0.5 = indistinguishable)")
print(f"{'our data':40} {'PADS':22} {'all 15':>7} {'no gravity f.':>13} {'shape only':>10}")
for label, fc in (("ours as recorded", None), ("ours high-pass 0.3 Hz", 0.3), ("ours high-pass 1 Hz", 1.0), ("ours high-pass 2 Hz", 2.0)):
    rows = []
    for _, r in tr[tr.label == "rest"].iterrows():
        d = raw.get(r.started_at)
        if d is None: continue
        a = np.array(d["accel"]); g = np.array(d["gyro"]); fs = d["sample_rate_hz"]
        rows.append(extract(a if fc is None else user_accel(a, fs, fc), fs, g))
    o = pd.DataFrame(rows)
    for pname, p in (("raw 100 Hz", pads_A), ("50 Hz, no gravity", pads_50)):
        print(f"{label:40} {pname:22} {auc(o, p, FEATURE_NAMES):7.3f} {auc(o, p, NO_GRAVITY):13.3f} {auc(o, p, SHAPE):10.3f}")
    if fc == 1.0:
        gap = {f: abs(o[f].median() - pads_50[f].median()) / max(pads_50[f].quantile(.75) - pads_50[f].quantile(.25), 1e-9) for f in NO_GRAVITY}
        print("   gaps after high-pass 1 Hz vs PADS 50 Hz (IQRs):", {k: round(v, 2) for k, v in sorted(gap.items(), key=lambda kv: -kv[1])[:6]})

# --- Fair baseline: one PADS healthy person vs the other healthy people (same test, same sizes) ---
pid_of = []
for p in hc:
    for t in ("Relaxed", "RelaxedTask"):
        for w in ("LeftWrist", "RightWrist"):
            f = f"data/pads/movement/timeseries/{p}_{t}_{w}.txt"
            if __import__("os").path.exists(f):
                pid_of += [p] * len(range(0, len(np.loadtxt(f, delimiter=",")) - 999, 1000))
pid_of = np.array(pid_of)
base = {"all 15": [], "no gravity f.": [], "shape only": []}
for p in np.unique(pid_of):
    m = pid_of == p
    if m.sum() < 6: continue
    one, rest = pads_50[m], pads_50[~m]
    for k, feats in (("all 15", FEATURE_NAMES), ("no gravity f.", NO_GRAVITY), ("shape only", SHAPE)):
        base[k].append(auc(one, rest, feats))
print("\nBaseline: ONE PADS healthy person vs the other 78 (median over people [10th-90th percentile]):")
for k, v in base.items():
    v = np.array(v); print(f"  {k:14} {np.median(v):.3f}  [{np.percentile(v,10):.3f}-{np.percentile(v,90):.3f}]   ({len(v)} people)")
