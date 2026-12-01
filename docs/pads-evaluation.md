# Testing on real patients: PADS

Run on Laptop A, 1 Dec 2026. Script: [`scripts/eval_pads_model.py`](../scripts/eval_pads_model.py).

## Which public datasets fit

| Dataset | Fits Kineon? | Why |
| --- | --- | --- |
| [PADS](https://physionet.org/content/parkinsons-disease-smartwatch/1.0.0/) (PhysioNet) | **Yes, for testing** | Open access (also on [AWS Open Data](https://registry.opendata.aws/parkinsons-disease-smartwatch/)). Apple Watch Series 4 on both wrists, 100 Hz acceleration and rotation, 469 people (Parkinson's, essential tremor, other disorders, healthy), 11 seated tasks of 10–20 s. Diagnosis per person, no per-window tremor labels. CC BY-NC-SA 4.0 |
| [ALAMEDA PD tremor](https://zenodo.org/records/10782573) (Zenodo) | Not directly | Has rest/postural/kinetic tremor labels, but ships 92 pre-computed features from GENEActiv bracelets, not raw signal, so our features and model can't be applied |
| [PD-BioStampRC21](https://ieee-dataport.org/node/3437) (IEEE DataPort) | Later, needs an IEEE login | 10.8 GB, MC10 BioStamp patches over ~2 days, MDS-UPDRS; annotation format not checked |
| [mPower](https://synapse.org/mPower) (Synapse) | No | iPhone sensors, self-reported diagnosis, access by application |
| [TremorSense](https://www.cs.wm.edu/~wsjung/resources/TremorSenseChase.pdf) | No | A paper; no public dataset found |

## Method

Every PADS recording is low-pass filtered and decimated to 50 Hz, cut into 10 s windows, and scored by the backend's own code (quality gate, rules, model gate). PADS acceleration has gravity removed, so 1 g is added on z: the rules ignore it, and for the model's gravity-angle feature it stands for an arm held still.

Without window labels, two things are still valid:
1. **False tremor on healthy controls** (no pathological tremor, so any "tremor" is a false alarm).
2. **Tremor answers by diagnosis and task** (patients should be higher; not every patient trembles in every task).

## Results (13,103 windows)

The trial XGBoost model (6 synthetic people + one real person, p01) with its own cutoff calls **49% of healthy windows tremor**: the cutoff learnt from synthetic data (0.06) does not transfer. Synthetic data only shows the pipeline runs.

With the tremor cutoff set on PADS healthy controls (at most 5% false tremor in every task), calibrated on half the healthy people and tested on the other half, 20 random splits:

| Detector | False tremor, unseen healthy | Tremor answers, Parkinson's | Tremor answers, essential tremor |
| --- | --- | --- | --- |
| Rules (score ≥ cutoff, ~33) | 1.2% (0.3–2.3) | 4.5% | 21.1% |
| Trial XGBoost (p ≥ cutoff, ~0.64) | 1.4% (0.5–2.3) | 6.1% | 14.6% |

By task (cutoffs set on all healthy controls): essential tremor stands out most with the arms held out (StretchHold, HoldWeight: about 23–30%), as expected for postural tremor; Parkinson's at rest (Relaxed) about 5–8%.

## What this means

- PADS gives a real-patient benchmark and a real **cutoff calibration** for the model: use the healthy controls to set the tremor cutoff, not synthetic data.
- The rules and the recalibrated trial model are about equal. The model needs **real labelled recordings** (more people, careful imitated tremor) before it can beat the rules.
- Don't add PADS windows to training as they are: the recordings differ from ours (gravity removed, 100 Hz, other device setup), so a model could learn the dataset instead of tremor.
- Cite PADS (Varghese et al., npj Parkinson's Disease 2024; doi:10.13026/m0w9-zx22) on any screen or slide that uses it; non-commercial use only.

## Does PADS line up with our watch? (normalisation check)

Script: [`scripts/check_pads_alignment.py`](../scripts/check_pads_alignment.py). Our rest windows (p01, 10 windows) against PADS healthy controls at rest (Relaxed, RelaxedTask: 632 windows, 79 people), with the backend's 15 features. A "which dataset?" classifier (ROC AUC; 0.5 = indistinguishable) is compared with the same test for one PADS person against the other 78.

| Comparison | All 15 features | Without gravity-angle drift | Frequency/shape only |
| --- | --- | --- | --- |
| One PADS healthy person vs the other 78 (median [10th–90th pct]) | 0.85 [0.64–0.97] | 0.85 [0.68–0.97] | 0.75 [0.52–0.89] |
| Our p01 vs PADS healthy | 0.94 | 0.90 | 0.97 |

- Without gravity-angle drift, our watch differs from PADS about as much as a distinctive PADS person differs from the others: mostly a person effect, not a device effect.
- **Gravity-angle drift can't be aligned**: PADS has gravity removed. Adding a constant gravity makes it worse (gap 8–9 IQRs). Mark that feature as missing for PADS rows (XGBoost handles NaN) rather than inventing gravity.
- Slow-movement power (0.3–3 Hz) is lower in PADS (Apple's user acceleration filters slow motion into gravity). High-pass filtering our data to imitate it did not help, so keep our data as recorded.
- Sample rate barely matters (100 Hz vs decimated 50 Hz score alike); decimate to 50 Hz anyway so both go through the same code.
- Frequency/shape features differ a little more than for a typical person (peak concentration most). With one recorded person this can't be separated from "just p01": record 2–3 more people resting the PADS way (hands still on the lap) and rerun.
- `scripts/import_pads.py` maps `Relaxed1`, `Relaxed2`, `Entrainment1`… but PADS v1.0.0 files are named `Relaxed`, `RelaxedTask`, `Entrainment`, so the rest tasks are skipped (a 3-person test imported only StretchHold, HoldWeight, DrinkGlas, CrossArms, TouchNose).

## Second person (p02) and a real-data model

**Alignment, per person** (rest vs PADS healthy rest): p01's large slow-movement gap does not appear for p02, so it was a person effect. Peak concentration is lower than PADS for both (1.2 and 1.5 IQRs), so it may be a real watch/setting difference. p02 has only 5 usable rest windows, too few for the classifier test.

**Model trained on real data only** (PADS healthy as not tremor, PADS patient windows with rules score ≥ 33 as weak tremor, team everyday activities as not tremor; team imitated tremor left out). Grouped 5-fold by person, results on held-out people:

| Held out | Model | Rules (score ≥ 33) |
| --- | --- | --- |
| PADS healthy, 11 tasks | 0–0.6% false tremor | 0–4.7% |
| PADS weak patient tremor | 96% found | 100% (selected by the rules) |
| p02 brushing | 0% | 80% |
| p01 brushing | 36% | 64% |
| p01 stirring / waving / writing / walking / typing | 0% / 10% / 0% / 0% / 0% | 0% / 10% / 0% / 0% / 0% |

With only p01's activities in training, p01's brushing (held out) was 64% and stirring 80%: PADS has no brushing or stirring. Adding one more person's brushing fixed p02's and halved p01's. **The rules score brushing as tremor 64–80% of the time**, so the live brushing demo needs the model, and more team people's brushing, stirring, waving and writing (about 5 minutes per person; no tremor imitation needed).

Hand-over to Laptop B: `backend/data/handover-laptop-b-20261201/` (team imitated tremor removed; set `DECIDE_ON = "all"`).
