# Public datasets: what they can and cannot replace

Short answer: public data makes the model better and the comparison more convincing, but it cannot fully replace our own Apple Watch recordings. Use both. Laptop A's recordings are enough for the hackathon. Laptop C's extra recordings add value, but the training does not need to wait for them.

## Why our own recordings are still needed

The model decides, for one 10.24 s Apple Watch window: is this tremor, or everyday movement that looks like it? To learn and test that, it needs:

1. **Raw wrist accelerometer at about 50 to 100 Hz** in the same format the watch sends.
2. **A label for each window**, not just for each person. "This person has Parkinson's" does not tell you which minutes contain tremor.
3. **Everyday look-alikes**: brushing, eating, typing, a vehicle ride, an electric toothbrush. These cause our false positives (`docs/false-positives.md`).
4. **Our own hardware and pipeline**: the Apple Watch's sensor and its sample-rate quirks, our strap, and our window builder.

No public dataset has all four. The closest, PADS, has 1, 4 (Apple Watch) and part of 3, but only per-person labels. So:

- **Train** on public data plus team recordings. Public data adds people and real Apple Watch negatives.
- **Choose the winner and report numbers** on team recordings (`DECIDE_ON = "team"` in the notebook). They are the only data that matches the real use and has a label for every window.

## The datasets

| Dataset | Device and rate | Who | Labels | Licence | How we use it |
|---|---|---|---|---|---|
| [PADS v1.0.0](https://physionet.org/content/parkinsons-disease-smartwatch/1.0.0/) (PhysioNet) | Apple Watch Series 4, both wrists, 100 Hz, accel + gyro | 469 people: Parkinson's, other movement disorders, healthy | Per person (condition) and per task; no per-window tremor marks | CC BY-NC-SA 4.0 (non-commercial) | **Built:** `scripts/import_pads.py` imports **healthy controls only**, as not-tremor windows: the biggest source of real Apple Watch negatives. Parkinson's windows are skipped, because nobody marked which windows have tremor. |
| PD-BioStampRC21 (IEEE DataPort) | MC10 BioStamp patches (forearm and others), accel | 17 people with Parkinson's, 17 controls, lab + home | MDS-UPDRS rest tremor (3.17) per limb, per visit | CC BY (free IEEE login, about 11 GB) | **Next:** positives where the per-limb rest-tremor score is ≥ 2 and the task is rest. Different sensor and placement, so resample to 50 Hz and keep `dataset` separate in reporting. Not built. |
| Essential tremor accelerometry ([Zenodo 19130599](https://zenodo.org/records/19130599)) | Accelerometer on the back of the hand, 5000 Hz | 29 people with essential tremor | Per recording, during posture and kinetic tasks | CC BY 4.0 | **Next:** postural and kinetic tremor positives after downsampling to 50 Hz. The hand is not the wrist, so amplitude is higher than on a watch. Not built. |
| Arm Tremor database ([Zenodo 4772130](https://zenodo.org/records/4772130)) | Arm accelerometers, `.mat` | Tremor patients | Per recording | CC BY 4.0 | Possible extra positives; check the format first. Not built. |
| ALAMEDA ([Zenodo 10782573](https://zenodo.org/records/10782573)) | Wrist wearable | Parkinson's patients | Binary tremor labels | CC BY 4.0 | **Cannot be used**: it ships 92 precomputed features, not raw signals, so `app/sense/features.py` cannot be run on it and ssl-wearables cannot use it. |
| Answered alerts (our own) | Apple Watch, the live pipeline | Our users who agreed | A guardian's verdict and cause per alert | Ours | **Built:** `scripts/export_alert_windows.py`. False positives become not-tremor windows with their cause. Confirmed tremor stays out unless a clinician reviewed it (`--include-confirmed`). Over time, this is the dataset nobody else has. |

## Plan

1. **Now (built):** import PADS with `import_pads.py` (healthy controls as not tremor; with `--weak-tremor`, clear Parkinson's and essential-tremor windows at rest or arms out as weak tremor), build them with the team recordings, train in Colab. The notebook prints results by dataset and decides on `team` when the team has tremor windows, otherwise on all held-out people.

   **How PADS is converted to look like the watch** (details and evidence: `docs/pads-evaluation.md`): PADS stores Apple's *user acceleration* (gravity removed, |mean| ~0.01 g) at 100 Hz; the watch sends gravity included (~0.985 g) at 50 Hz. The importer drops the first 0.5 s of each recording (start vibration), rebuilds gravity from the gyroscope so it turns with the wrist (`app/sense/gravity.py`), and decimates to 50 Hz. A constant 1 g is not enough: rotating tremor and arm movement change gravity's share on each axis, and that is part of what the watch measures.
2. **Next:** add importers for PD-BioStampRC21 (rest tremor) and the essential-tremor set (postural and kinetic tremor). Without public tremor positives, all tremor examples come from team recordings, which are mostly imitated tremor. Real patient tremor matters more than more negatives.
3. **Ongoing:** answered alerts flow in through `export_alert_windows.py`, so the model learns the look-alikes that really fooled it.

## Rules for public data

- **Never let a person appear in both training and test.** The notebook splits by person, and public datasets get their own participant codes.
- **Report per dataset.** A high score on PADS healthy controls says little about tremor detection. Never quote PADS Parkinson's-vs-healthy accuracy as tremor accuracy.
- **Licences travel with the model.** PADS is non-commercial (BY-NC-SA). A model trained with it is for research and the demo only. For a product, retrain without PADS or get permission. Cite every dataset used on the slide and in `Model_Training.md`.
- **Keep the files out of Git** (`backend/data/` is ignored). Public data is still health data.

## Commands

```
cd backend
PYTHONPATH=. uv run python ../scripts/import_pads.py data/pads/<extracted folder> --out data/capture_public --weak-tremor
cp data/capture_public/*.ndjson data/capture/        # next to the team's recordings, not labels.ndjson
PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture
KINEON_DB=kineon.sqlite3 PYTHONPATH=. uv run python ../scripts/export_alert_windows.py --out data/capture_alerts
```

Then upload `data/training/` to Colab as in `docs/laptop-b-training.md`.
