# Training the Kineon tremor model

Kineon chooses its tremor model by testing three candidates on the same Apple Watch windows and keeping the one with the fewest false "tremor" calls on everyday movement. The candidates are today's spectral rules, XGBoost on shared features, and Oxford's pretrained wrist model (ssl-wearables) fine-tuned for tremor. Training and comparison run in Google Colab; everything before that runs on the laptop.

The model answers one question per 10-second window: tremor or not. A window it is not confident about is answered "Not sure". The 0–100 intensity score and its confidence band stay with the existing scorer in [`score.py`](backend/app/sense/score.py). The quality gate runs first and is not replaced.

Why this matters: today a steady 4 Hz brushing motion scores 69.2 and is called resting tremor. The model's job is to stop that without missing real tremor. For the pitch and the competitive context, see [`docs/model-moats-and-positioning.md`](docs/model-moats-and-positioning.md).

**Step-by-step guides, one per laptop:** [`docs/laptop-a-data-and-backend.md`](docs/laptop-a-data-and-backend.md) (recording with the iPhone and watch, running the backend, deploying the model) and [`docs/laptop-b-training.md`](docs/laptop-b-training.md) (dry run, Colab training, picking the winner). Each says when to wait for the other laptop.

## The pipeline at a glance

| Step | Where | Command or file | Status |
| --- | --- | --- | --- |
| 1. Record labelled windows from the watch | Laptop backend in capture mode | `KINEON_CAPTURE_DIR=data/capture` + the labeller page at `/capture` | Built |
| 2. Build the training set | Laptop | `scripts/build_training_set.py` | Built |
| 3. Train and compare the three candidates | Google Colab | `notebooks/kineon_training_colab.ipynb` | Built; tested locally on synthetic data without the ssl-wearables part |
| 4. Bring the winning model into the backend | Laptop backend | `KINEON_MODEL=<model>.onnx` (`app/sense/model_gate.py`) | Built; tested with small synthetic fixture models |

To try the pipeline before any real recording exists, generate a fake capture folder with `scripts/make_synthetic_capture.py`. Its results only show the code runs.

## 1. Record labelled windows (capture mode)

The watch already sends 10 s windows of 3-axis motion at 50 Hz, in g with gravity included, plus the gyroscope. In capture mode the backend also saves each raw window with the label you set, so no app change is needed.

**Start the backend in capture mode**, on a separate database so practice readings stay out of real history:

```bash
cd backend
KINEON_CAPTURE_DIR=data/capture KINEON_DB=data/capture.db \
  uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

`--host 0.0.0.0` lets the phone reach the laptop. Use it only on a trusted network such as your own hotspot.

**Set the label before each activity.** The easiest way is the labeller page: run the dashboard (`cd dashboard && npm run dev`) and open <http://localhost:5173/capture>. Enter the app's patient id, the participant code and the session, then press one big button per activity; it shows a 60 s timer and how many windows were saved. Without the dashboard, use `curl`. `patient_id` is the id the app uses; `participant` and `session` are pseudonymous codes (lower-case letters, digits, `-` and `_`, never a name):

```bash
curl -X POST localhost:8000/v2/capture/label -H 'Content-Type: application/json' \
  -d '{"patient_id":"<app patient id>","participant":"p01","session":"s1","label":"brushing"}'
curl 'localhost:8000/v2/capture/label?patient_id=<app patient id>'   # what is set, and windows saved since
```

From then on, every window that patient id sends is appended to `data/capture/<UTC date>.ndjson` with that label. Windows from a patient id with no label are saved as `none` and dropped later. The lines carry the participant code, not the patient id. When `KINEON_CAPTURE_DIR` is not set, the two routes answer 404 and nothing is saved.

**Look-alikes.** Everyday movements that can look like tremor are recorded with the labeller's Look-alikes buttons: a not-tremor label plus a `detail` tag such as `auto_rickshaw`. The API refuses a tag on a tremor label, and the builder drops any file line that has one, so a look-alike can never be trained as tremor. See [`docs/false-positives.md`](docs/false-positives.md).

**Labels**

| Label | Class | What to do |
| --- | --- | --- |
| `rest` | not tremor | Arm resting on a table or lap, still |
| `tremor_mimic` | tremor | Imitate a steady resting tremor, about 4–6 Hz |
| `postural_bottle` | tremor | Hold a bottle out in front and imitate a postural tremor |
| `brushing` | not tremor | Brush teeth normally; vary the brush between sessions |
| `writing` | not tremor | Write with pen and with pencil |
| `stirring` | not tremor | Stir a cup and a pot |
| `walking` | not tremor | Walk normally, arms free |
| `waving` | not tremor | Wave hello, at different speeds |
| `typing` | not tremor | Type on a laptop or phone |
| `other` | not tremor | Any other everyday activity: eating with the hand, rolling rotis, cooking |
| `unsure` | dropped | Anything you could not label cleanly |
| `none` | dropped | Set between activities, so transitions are not trained on |

**Recording plan.** Each person records 3 × 60 s of each label, on both wrists where possible, with the watch snug and loose: about 6 windows per minute. Aim for at least 4 participants × 8 labels × 3 sessions. Write the labelling rules in `docs/labeling.md` before recording, including what to do with transitions.

**Two honest limits.** Imitated tremor is not patient tremor, so say so whenever you report results. Collect only team members' own recordings, with their written consent, until the privacy work in the moats doc is done. Keep `data/capture/` out of Git (`backend/data/` is already ignored).

## 2. Build the training set

```bash
cd backend
PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture --out data/training
```

It reads every `.ndjson` file and drops, with a count for each reason:

- unreadable lines, and repeat uploads (the watch's outbox retries; the first copy is kept by upload id);
- windows recorded while no label was set, or during which the label changed. Labels are matched to each window by **when it was recorded**, using the timed label log `labels.ndjson`, because watch windows can reach the backend seconds or minutes later;
- `none` and `unsure` labels;
- windows the quality gate refuses (flat, clipped, too short, too slow a sample rate, noise), because the model never sees those in the app either.

Windows the rules withhold as `voluntary_movement` are kept: that verdict is the rules candidate's answer.

It writes to `data/training/`:

| File | Contents |
| --- | --- |
| `windows.csv` | One row per kept window: `window_id`, `participant`, `session`, `label`, the look-alike tag `detail` (empty for the main activities), binary `y` (1 = tremor), the rules' verdict (`rules_status`, `rules_reason`, `rules_score`), and the 15 features |
| `windows_ssl.npz` | `X` of shape (N, 3, 300), float32: each window's first 10 s resampled to 30 Hz, still in g with gravity; plus `window_id`. Windows under 9.5 s are left out of this array only |
| `manifest.json` | Feature version and names, counts of every drop reason, labels per class, participants, look-alike counts, the watch's measured sample rate (min, median, windows under 45 Hz), and a SHA-256 of each input file |

**Features (version 2).** Computed by [`backend/app/sense/features.py`](backend/app/sense/features.py), the same code the backend will use live, so training and inference cannot drift apart. Spectra follow `score.py`: detrended per axis, Welch with 2 s segments, power summed across axes.

| Feature | What it measures | Why it helps |
| --- | --- | --- |
| `low_rms_g` | Root of power in 0.3–3 Hz | Voluntary arm movement lives here |
| `tremor_rms_g` | Root of power in 3–12 Hz | Tremor strength |
| `hf_rms_g` | Root of power in 12–24 Hz | Impacts and noise |
| `dominant_hz` | Strongest frequency in 3–12 Hz | Tremor frequency |
| `peak_concentration` | Share of 3–12 Hz power within 1 Hz of the peak | Tremor is a narrow peak |
| `frequency_drift_hz` | Spread of the peak frequency across three sub-windows | Tremor frequency is steady |
| `spectral_entropy` | How spread out the 3–12 Hz spectrum is (0 to 1) | Brushing and writing are broad |
| `harmonic_ratio` | Power at twice the peak over power at the peak | Strokes have harmonics |
| `envelope_cv` | Variation of the rhythm's strength over the window | Brushing waxes and wanes; tremor holds steady |
| `zero_crossing_cv` | Variation of the rhythm's cycle length | Voluntary rhythm is irregular |
| `low_to_tremor_ratio` | `low_rms_g` / `tremor_rms_g` | Big slow movement around a small rhythm |
| `axis_dominance` | Largest single-axis share of tremor-band power | Strokes run along one axis |
| `gravity_angle_drift_deg` | How much the wrist rotates against gravity | Brushing and stirring rotate the wrist |
| `gyro_tremor_rms` | Gyroscope power in 3–12 Hz | Rotation component of tremor |
| `gyro_to_accel_ratio` | Gyroscope over accelerometer tremor power | Rotational versus linear shaking |

Every accelerometer feature is finite for any input, including flat or very short windows. The two gyroscope features are empty (NaN) when no gyroscope data was sent; XGBoost treats that as missing. On synthetic signals, `envelope_cv` is about 0.05 for steady tremor and 0.3–0.6 for brushing; real recordings decide whether that holds. Change `FEATURE_VERSION` whenever a definition changes: a model is valid only for the version it was trained on.

## 3. Train and compare in Colab

1. Open [Google Colab](https://colab.research.google.com), then *File → Upload notebook* and choose `notebooks/kineon_training_colab.ipynb`.
2. For ssl-wearables, choose *Runtime → Change runtime type → T4 GPU*. XGBoost and the rules run on CPU.
3. Run all cells. When asked, upload `windows.csv`, `windows_ssl.npz` and `manifest.json` from `backend/data/training/`.
4. At the end the notebook downloads a zip with the models, their metadata and a comparison report.

All three candidates always run; `RUN_SSL` stays `True` (turn it off only to debug the other two, and the notebook then warns that the comparison is incomplete). Other settings at the top: `FREEZE_SSL_BACKBONE`, the cutoff targets `MAX_FALSE_TREMOR` (5%) and `MAX_MISSED_TREMOR` (10%), and the decision-rule limits.

**How testing works.** Each participant is held out in turn: the candidate trains on everyone else, its two cutoffs are chosen on everyone else, and then it answers for the held-out participant. Nobody is ever in both training and test. The notebook needs tremor and not-tremor windows from at least 3 participants each.

**The two cutoffs.** A probability at or above the Tremor cutoff is "Tremor"; the cutoff is the lowest one that keeps false tremor at or under 5% for every everyday activity. A probability at or below the Not-tremor cutoff is "Not tremor"; that cutoff is the highest one that misses at most 10% of tremor windows. In between is "Not sure".

**The three candidates**

| | Rules | XGBoost | ssl-wearables |
| --- | --- | --- | --- |
| Input | `rules_score` / 100; a window the rules withhold counts as 0 | The 15 features | `(3, 300)` window at 30 Hz, in g with gravity |
| Training | None; only the cutoffs are chosen | `max_depth` 3, 300 trees, learning rate 0.05, subsampling 0.8, class weight from the tremor share | `harnet10`, pretrained, new 2-class head (1024 → 512 → 2). Adam, learning rate 1e-4, `amsgrad`; class-weighted loss; up to 30 epochs with early stopping (patience 5); random axis swaps and rotations on training windows |
| Cutoffs chosen on | Training participants | Inner leave-one-participant-out on the training participants | One held-back training participant (also used for early stopping) |
| Licence | Ours | Apache 2.0 | Oxford Academic Use Licence: research only |

The ssl-wearables settings follow the Oxford fine-tuning script ([`downstream_task_evaluation.py`](https://github.com/OxWearables/ssl-wearables/blob/main/downstream_task_evaluation.py)): `torch.hub.load("OxWearables/ssl-wearables", "harnet10", class_num=2, pretrained=True)` loads the UK Biobank backbone and leaves the head untrained. Their code does not normalise or clip the input at fine-tuning time; the notebook checks that the median vector magnitude is about 1 g before training.

**What is reported for each candidate**

- false "tremor" rate on each everyday activity, brushing and writing first;
- tremor recall (tremor windows answered "Tremor") and missed tremor (answered "Not tremor");
- share of windows answered "Not sure";
- average precision, with a 95% range from resampling participants;
- a **look-alike report**: for each tagged look-alike (rides, electric toothbrush, washing, ...), the share of its windows answered Tremor. It only reports; cutoffs and the decision rule don't use it. The look-alike list and the evidence behind it are in [`docs/false-positives.md`](docs/false-positives.md).

**Decision rule.** Among candidates whose tremor recall is within 5 points of the best and whose "Not sure" share is at most a third, pick the one with the lowest false-tremor rate on brushing and writing. If the rules win, ship the rules. If ssl-wearables wins but its licence is not cleared for your use, ship the runner-up.

**What it exports**

| File | Use |
| --- | --- |
| `xgb-fv2-<time>.json` | XGBoost model, loadable with `xgboost` |
| `xgb-fv2-<time>.onnx` | Same model for `onnxruntime`; checked to match on 200 rows |
| `xgb-fv2-<time>.meta.json` | Version, feature names and version, cutoffs, cross-validation results, data hash, package versions |
| `ssl-harnet10-<time>.onnx` + `.meta.json` | The fine-tuned ssl-wearables model; checked against PyTorch |
| `report-<time>.md` | The comparison table and the decision |

**If loading ssl-wearables fails** with a `weights_only` error: PyTorch 2.6 and later load checkpoints in a safer mode that Oxford's loader predates. The notebook has a commented line that turns this off for their checkpoint only; enable it only if you trust the OxWearables repository.

## Detection is history-aware

The model decides each window; alerts don't. It works in two stages: about a minute of tremor-like windows (tremor, or the model's "not sure") shows a concern, and an alert needs a long, steady run (5-minute look-back, 70% tremor-like, steady frequency) or bouts that keep coming back (3 in 15 minutes, one rhythm), above the person's own usual score. A tremor-like window that matches the person's own recorded everyday movement is withheld first. So the model's job is to be right per window; the history layer turns that into few, meaningful alerts, and guardian answers on those alerts become new labels. Design: [`docs/clinical-methods-and-pivot.md`](docs/clinical-methods-and-pivot.md).

## 4. Bring the model into the backend

Copy the exported `.onnx` file and its `.meta.json` into `backend/data/models/`, then start the backend with:

```bash
cd backend
KINEON_MODEL=data/models/xgb-fv2-<time>.onnx uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
curl localhost:8000/v2/model   # which model is live, its cutoffs, and whether it was trained on synthetic data
```

The model gate ([`app/sense/model_gate.py`](backend/app/sense/model_gate.py)) sits between the quality checks and the existing score, so the apps need no change:

- **Tremor:** score the window as today and show the 0–100 score with its band.
- **Not tremor:** return `insufficient_data` with reason `voluntary_movement`, as the rules already do.
- **Not sure:** return `insufficient_data` with the new reason `uncertain_activity`.

Rules the gate follows:

- It never overrides a quality refusal (flat, clipped, noisy, too short).
- It applies only to watch windows. Phone tests stay with the rules, because the model never saw phone data.
- When it says tremor and the voluntary-movement rule had withheld the window, the window is scored anyway.
- It refuses a model whose `feature_version` or feature list differs from `features.py`, and a model file that is missing or broken. In each case the backend keeps running on the rules and `/v2/model` says why.
- XGBoost and ssl-wearables exports both load. An ssl-wearables model leaves windows under 9.5 s to the rules.

Not built yet: storing the model version on every score and printing it on reports, which needs a database change. The model is locked: it improves only by retraining, testing against the current model, and shipping the winner. It never learns from live readings on its own.

## Data sources and licences

| Source | Use | Terms |
| --- | --- | --- |
| Team recordings (capture mode) | Training and testing | Ours, with each person's written consent |
| [ssl-wearables](https://github.com/OxWearables/ssl-wearables) pretrained weights | Candidate 3 | Academic Use Licence; commercial use needs a licence from Oxford University Innovation |
| [Levodopa Response Study](https://www.michaeljfox.org/news/levodopa-response-study) (MJFF, via Synapse) | Possible real-patient tremor data | Research data-use agreement; check whether it has a tremor rating per task |
| [PADS v1.0.0](https://physionet.org/content/parkinsons-disease-smartwatch/1.0.0/) | Healthy controls as real Apple Watch not-tremor windows (`scripts/import_pads.py`); patients skipped (no per-window tremor labels) | Noncommercial (CC BY-NC-SA 4.0) |
| Answered alerts (`scripts/export_alert_windows.py`) | False positives with their cause become not-tremor windows; confirmed tremor only after clinician review | Ours, with consent |
| PD-BioStampRC21, essential-tremor accelerometry | Planned real-tremor positives; importers not built | CC BY |

Which datasets fit, which do not (ALAMEDA has features only) and why team recordings still decide the winner: `docs/public-datasets.md`.

The current rules can still be summarised on PADS: `cd backend && PYTHONPATH=. python -I ../scripts/eval_pads.py data/pads`.

A model trained on research-only data or weights carries those terms. A model you sell must be trained only on your own consented data.
