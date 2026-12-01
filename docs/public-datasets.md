# Public datasets: what they can and cannot replace

Short answer: public data makes the model better and the comparison more convincing, but it cannot fully replace our own Apple Watch recordings. Use both. Laptop A's recordings are enough for the hackathon. Laptop C's extra recordings add value, but the training does not need to wait for them.

## Test results at a glance (and how to say them)

Two public datasets of real Parkinson's patients, neither used for training (PADS is training data, so it is not a
test). Numbers are for the demo model `xgb-fv2-20261201-1421-c080` (tremor at p ≥ 0.8) unless marked.

**Monipar** (smartwatch on the wrist, 12 Parkinson's patients and 7 healthy people, clinician-graded tremor per sample;
details below), per 10 s reading:

| Question | Result |
|---|---|
| Visible (mild, grade 2) tremor caught | 75.6% (strict 0.995 model: 20.5%) |
| Slight (grade 1, < 1 cm) tremor caught | 16.6% |
| False alarms, healthy people at rest | 0 of 1,028 readings |
| False alarms, healthy hand exercises and walking | about 4% (12 of 310; most in fast open-close hand and walking) |
| Ranking tremor above non-tremor (AUC) | 0.90 |

With the alert rules on top (whole recordings): concern in 15 of 28 tremor recordings (a perfect detector also gets
15: many rest periods are too short), alert in 2 of 28 (at most 5 could qualify in these short exams), no false alert
in 152 recordings.

**COPS** (a wrist sensor at home for a week, 100 Hz decimated to 50 Hz, hourly tremor diary; `scripts/eval_cops.py`,
more affected wrist):

| Patient | Hours | Tremor min/h by diary none / weak / strong | AUC | Alerts in 8 days | Alerts in diary-tremor hours |
|---|---|---|---|---|---|
| COPS-22 (held out: fair test) | 169 | 6.2 / 14.7 / 24.4 | 0.80 | 7 (0.9 a day) | 4 of 7 |
| COPS-4 (the alert rules were tuned on it) | 166 | 9.0 / 25.8 / 17.4 | 0.82 | 11 (1.4 a day; 110 before the 2 h merge and chronic rule) | 10 of 11 |

On COPS-22, tremor minutes rise step by step with the diary (none, weak, strong) at a median 4.5 Hz, a rest-tremor
rhythm. 5 of its 7 alerts came on day 1, before a week of history gives the person's usual level; after that the
"worse than usual" rule held alerts to 2 in 7 days (145 of 169 hours were judged chronic). Those 2 were late evening
hours with 30-46 measured tremor minutes that the diary rated 0: they count as false here, though a diary can miss
tremor. Strong-diary hours (17) raised concern every hour but no alert, because that level was usual for this person.

**For the pitch:** "We tested on two published datasets of real Parkinson's patients our model never saw. On
smartwatch recordings graded by a clinician, it catches about three quarters of visible tremor and raised zero false
alarms on healthy people at rest. Over a week at home on a patient we never tuned on, its tremor minutes per hour rise with the patient's own diary,
about 6, 15 and 24 minutes for no, weak and strong tremor, with under one alert a day.
Because it only alerts when tremor keeps coming back, it raised no false alert across 152 recordings."

If asked for "accuracy": quote two numbers, tremor caught and false alarms, not one; we chose to almost never cry
wolf, which is why slight tremor is caught less often.

Don't say: "detects Parkinson's" (it tracks tremor and never diagnoses); "90% accurate" (0.90 is AUC, a ranking
score); "tested over weeks on 12 patients" (Monipar is short clinic exams; home wear is COPS, two patients so far); the 76% without naming
the 0.8 cutoff model.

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
| [Monipar](https://zenodo.org/records/8104853) (Zenodo, Sigcha et al. 2023) | Off-the-shelf smartwatch on the wrist, accel only, about 50 Hz (52.6 by timestamps), m/s² with gravity included | 21 people with Parkinson's (6 supervised, 15 at home), 7 healthy | **Per sample**, during rest: a clinician's tremor grade 0 / 1 slight / 2 mild, for selected patients; exercise label for everyone | CC BY 4.0 | **Built, test only:** `scripts/eval_monipar.py`. The closest public match to the watch that is not PADS, and never used for training. Download 5 files, about 35 MB. Results below. |
| Answered alerts (our own) | Apple Watch, the live pipeline | Our users who agreed | A guardian's verdict and cause per alert | Ours | **Built:** `scripts/export_alert_windows.py`. False positives become not-tremor windows with their cause. Confirmed tremor stays out unless a clinician reviewed it (`--include-confirmed`). Over time, this is the dataset nobody else has. |

## Plan

1. **Now (built):** import PADS with `import_pads.py` (healthy controls as not tremor; with `--weak-tremor`, clear Parkinson's and essential-tremor windows at rest or arms out as weak tremor), build them with the team recordings, train in Colab. The notebook prints results by dataset and decides on `team` when the team has tremor windows, otherwise on all held-out people.

   **How PADS is converted to look like the watch** (details and evidence: `docs/pads-evaluation.md`): PADS stores Apple's *user acceleration* (gravity removed, |mean| ~0.01 g) at 100 Hz; the watch sends gravity included (~0.985 g) at 50 Hz. The importer drops the first 0.5 s of each recording (start vibration), rebuilds gravity from the gyroscope so it turns with the wrist (`app/sense/gravity.py`), and decimates to 50 Hz. A constant 1 g is not enough: rotating tremor and arm movement change gravity's share on each axis, and that is part of what the watch measures.
2. **Next:** add importers for PD-BioStampRC21 (rest tremor) and the essential-tremor set (postural and kinetic tremor). Without public tremor positives, all tremor examples come from team recordings, which are mostly imitated tremor. Real patient tremor matters more than more negatives.
3. **Ongoing:** answered alerts flow in through `export_alert_windows.py`, so the model learns the look-alikes that really fooled it.

## External test: Monipar (real Parkinson's tremor on a smartwatch)

The team has no Parkinson's patients, so true positives are tested on Monipar, a public dataset the model never sees in training. It is the closest match to the watch outside PADS: a consumer smartwatch on the wrist at about 50 Hz, with gravity included, and a clinician's tremor grade on every sample while patients rest.

**Get it** (about 35 MB; only these files from <https://zenodo.org/records/8104853>, into `backend/data/monipar/`, which Git ignores):
`MONIPAR_PD_SUPERVISED.mat`, `MONIPAR_PD_SUPERVISED_TREMOR_LABEL.mat`, `MONIPAR_PD_REMOTE.mat`, `MONIPAR_PD_REMOTE_TREMOR_LABEL.mat`, `MONIPAR_HEALTHYCONTROL.mat`.

**Run it** from `backend/`: `PYTHONPATH=. uv run python ../scripts/eval_monipar.py data/monipar [--model data/models/<file>.onnx]`. Each trial is resampled to exactly 50 Hz, converted to g and cut into 10 s windows. Tremor windows are rest windows with at least 80% of samples graded 1 or 2. Negatives are rest windows graded 0 throughout, plus healthy people in every exercise. Every window is scored the way `/v1/windows` scores a watch window, without a gyroscope.

**Rules only, 1 Dec 2026** (12 patients with graded tremor: 295 tremor windows, 637 patient-rest windows graded no tremor, 1,283 healthy windows):

| | Result |
| --- | --- |
| How well the rules score ranks tremor above the rest (AUC; 0.5 = chance) | **0.98** vs patients graded no tremor, **0.98** vs healthy rest, 0.96 vs healthy in every exercise |
| Tremor found at the PADS cutoff (score ≥ 45) | Grade 1: 0%. Grade 2: 7.7%. Median per patient: 0% |
| False tremor at that cutoff | Rest: 0% (healthy and patients). Healthy exercises: turning the hand 20%, walking 14%, hand to chest 1 of 8, open-close hand 9% |

What it means:
- **The score sees the tremor.** Slight and mild tremor scores clearly above rest without tremor (median score about 8 for grade 1, 22 for grade 2, under 3 for no tremor and healthy rest).
- **The cutoff of 45, set on PADS, is far too high for small tremor.** Monipar's grades 1–2 are under 3 cm of movement, so they rarely reach it. The rules are tuned to raise no false alarms, not to catch slight tremor. Don't lower the cutoff by looking at these results, because then this would stop being an independent test. Choose any new cutoff on training data, then come back here.
- **Healthy hand exercises cause false tremor at the rules' cutoff,** just like brushing in the team's own recordings. That is the case the trained model is for.
- **Limits:** 12 patients, and 134 of the 295 tremor windows come from one of them. That is why the table reports the median per patient too. Grades 3–4 (large tremor) don't appear. There is no gyroscope, so the gyroscope features are empty, as in the watch's all-day data.

**The trained models, 1 Dec 2026** (from `kineon-models-20261201-1421`, same windows):

| | Rules (score ≥ 45) | XGBoost `xgb-fv2-20261201-1421` (deployed, tremor at p ≥ 0.995) | ssl-wearables `ssl-harnet10-20261201-1421` |
| --- | --- | --- | --- |
| Tremor found, grade 1 (217 windows) | 0% | 0.5% | 0% |
| Tremor found, grade 2 (78 windows) | 7.7% | **20.5%** | 0% |
| Tremor found, median per patient (12) | 0% | 0% | 0% |
| False tremor, rest (patients graded 0, healthy) | 0% | 0% | 0% |
| False tremor, healthy hand exercises | 9–20% | **0–7%** (open-close hand 7%, turning the hand 1.3%) | 0% |
| AUC, tremor vs all non-tremor | **0.965** | 0.904 | 0.514 (chance) |

What it means:
- **XGBoost sees the tremor, but its cutoff is too strict for small tremor.** Its median probability is 0.90 for grade 2 and 0.59 for grade 1, against 0.002 for patients graded no tremor. But it only says "tremor" at 0.995 or above. That cutoff was chosen for zero false alarms on look-alikes, and it does that: false tremor on healthy exercises drops from the rules' 9–20% to 0–7%.
- **XGBoost ranks tremor a little worse than the rules' score** (AUC 0.90 vs 0.965). Training only gave it PADS weak tremor and the team's look-alikes, so it learned to be careful rather than sensitive.
- **ssl-wearables does not carry over to this watch.** It gives about 0 for almost every window (AUC 0.51, chance). Its input is the raw signal per axis, so a different watch's axis directions and filtering throw it off. XGBoost's features do not depend on axis direction in the same way. This agrees with the choice to deploy XGBoost.
- **For the pitch:** "On 12 real Parkinson's patients wearing a smartwatch the model never saw, it raises no false alarms at rest, and in healthy exercises far fewer than the rules. At its current cutoff it catches about a fifth of clearly visible (grade 2) tremor and almost none of slight tremor." Don't quote the AUC without the cutoff numbers.
- **Next:** choose the cutoff on training data with a tremor-recall target as well as the false-alarm limit, then test here again. Don't tune it on Monipar.


## Clinical replay: a real patient for the live demo

None of the team has Parkinson's, so the live tremor demo plays a real patient's recording through the backend
instead of a team member's wrist. Only the sensor is replaced: every window goes through the same path as a watch
upload (quality checks, model, history, concern, alert, guardian, daily summary).

- **Case:** Monipar SUPERVISED_4, week 6: man, 70, symptoms since 2012, diagnosed 2013, Hoehn & Yahr 1. One weekly
  exam (about 400 s, 40 windows) with a smartwatch on the wrist. A clinician graded 19 windows as rest tremor, nearly
  all mild (MDS-UPDRS 2, 1-3 cm), at about 4.5-5 Hz. The tremor stops during the action exercises and comes back at
  rest: classic Parkinson's rest tremor. Never used for training.
- **Control:** healthy control 3, week 3: the same exam, including fast rhythmic hand exercises.
- **Result (live server, 2 Dec 2026, model `xgb-fv2-20261201-1421-c080`):** the patient raises a concern within the
  first rest period and an alert at window 20-21, during clinician-graded mild tremor; the concern clears while walking;
  the daily summary shows 3.7 min of tremor at 5.0 Hz in 2 bouts and 1 alert. The control raises nothing. With the
  strict 0.995 cutoff the patient raises a concern only, so run the demo with the 0.8 cutoff model.
- **Honesty rule:** say "a real patient's recording, replayed through our pipeline", never "this watch detected it".
  The iPhone, Android and dashboard guardian screens show a "Clinical replay" banner
  with that label, the case, the clinician's grade for the current window and the source while it plays.

```
cd backend
PYTHONPATH=. uv run python ../scripts/make_clinical_cases.py data/monipar        # once: data/clinical_cases/*.json
KINEON_CLINICAL_REPLAY=1 KINEON_MODEL=data/models/xgb-fv2-20261201-1421-c080.onnx uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
python ../scripts/play_clinical_case.py --email <demo patient> --password <...>  # patient case, about 2 min
python ../scripts/play_clinical_case.py --email <control patient> --password <...> --case monipar-hc3-w3
```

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
