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
