# Public data and real patients: PADS

Laptop A, 1 Dec 2026. Scripts: [`scripts/import_pads.py`](../scripts/import_pads.py), [`scripts/eval_pads_model.py`](../scripts/eval_pads_model.py), [`scripts/check_pads_alignment.py`](../scripts/check_pads_alignment.py); gravity rebuild in [`backend/app/sense/gravity.py`](../backend/app/sense/gravity.py).

## Which public datasets fit

| Dataset | Fits Kineon? | Why |
| --- | --- | --- |
| [PADS](https://physionet.org/content/parkinsons-disease-smartwatch/1.0.0/) (PhysioNet; also [AWS Open Data](https://registry.opendata.aws/parkinsons-disease-smartwatch/)) | **Yes** | Open access. Apple Watch Series 4 on both wrists, 100 Hz acceleration (g) and rotation (rad/s), 469 people (Parkinson's, essential tremor, other disorders, healthy), 11 seated tasks of 10–20 s. Diagnosis per person, no per-window tremor labels. CC BY-NC-SA 4.0 |
| [ALAMEDA PD tremor](https://zenodo.org/records/10782573) (Zenodo) | Not directly | Rest/postural/kinetic tremor labels, but 92 pre-computed features from GENEActiv bracelets, no raw signal |
| [PD-BioStampRC21](https://ieee-dataport.org/node/3437) (IEEE DataPort) | Later, needs an IEEE login | 10.8 GB, MC10 BioStamp patches over ~2 days, MDS-UPDRS |
| [mPower](https://synapse.org/mPower) (Synapse) | No | iPhone sensors, self-reported diagnosis, access by application |
| [TremorSense](https://www.cs.wm.edu/~wsjung/resources/TremorSenseChase.pdf) | No | A paper; no public dataset found |

## Making PADS look like the watch

### What each side records (measured)

| | Kineon's watch | PADS |
| --- | --- | --- |
| Acceleration | gravity + user acceleration (`MotionCapture.swift`; raw accelerometer as fallback) | Apple's **user acceleration**: gravity removed |
| Steady part, \|mean acceleration\| | **0.985 g** (204 windows) | **0.011 g** (400 random recordings; a raw accelerometer reads ~1 g) |
| Rate | 50 Hz | 100 Hz |
| Start of each recording | — | the watch vibrated; PADS recommends cutting ~0.5 s |

Neither the PADS documentation nor the ssl-wearables paper ([Yuan et al.](https://arxiv.org/html/2206.02909v3)) says outright whether gravity is included; the measurement above settles PADS. ssl-wearables was pre-trained on raw UK Biobank AX3 wrist data at 30 Hz in 10 s windows, with random axis swaps and rotations for orientation invariance.

### Why a constant 1 g is not enough

14 of the 15 features detrend the signal first, so a constant gravity changes nothing for them, and the gravity-angle feature becomes meaningless. But on a real wrist gravity is not constant: when the wrist turns, gravity's share on each axis changes, and a rotating (pronation–supination) tremor makes it swing at the tremor frequency, often the largest part of the accelerometer's tremor signal. User acceleration removes all of that. So the importer **rebuilds gravity from the gyroscope** (in the device frame, dg/dt = −ω × g), starting from the direction Kineon's watch measures at rest (−0.25, 0.52, −0.82), at 100 Hz, then decimates to 50 Hz.

### Evidence (team rest windows, p01 + p02, against PADS healthy controls at rest)

"Which dataset?" classifier, ROC AUC (0.5 = can't tell apart), next to the same test for one PADS person against the other 78:

| PADS input | ssl-wearables embeddings (pre-trained harnet10) | The 15 XGBoost features |
| --- | --- | --- |
| No gravity (old importer) | **0.999** (a different world to the model) | — |
| Constant 1 g | 0.769 | 0.932; gaps: gravity-angle 4.6 IQRs, slow/tremor ratio 1.5, slow movement 1.5 |
| **Gravity rotated by the gyroscope** | **0.763** | **0.915**; gravity-angle gap 0.56, slow-movement gaps under 0.5 |
| Baseline: one PADS person vs the rest | 0.89–0.90 | 0.885 |

With gravity rebuilt, our watch looks to both models like just another PADS person. The slow-movement gap seen earlier came from the missing rotating gravity. Peak concentration still differs a little (1.3 IQRs) for both team members. After the fix, PADS windows read 0.985 g, the same as the watch, and the ssl input passes the notebook's "expect ~1 g" check (median 0.99 g).

## Results

### Rules on real patients (13,000+ PADS windows, all 11 tasks)

No window labels, so two things are measured: false tremor on healthy controls, and tremor answers by diagnosis. Cutoff set on half the healthy people and tested on the other half (20 splits), with the new conversion:

| Rules, score ≥ cutoff (~45 across all tasks) | False tremor, unseen healthy | Parkinson's | Essential tremor |
| --- | --- | --- | --- |
| | 0.6% (0.0–1.6) | 3.2% | 15.7% |

Essential tremor shows most with the arms held out, as expected for postural tremor. An early XGBoost trained on synthetic people called 49% of healthy windows tremor: synthetic data only proves the pipeline runs.

### XGBoost on real data

Training set: PADS healthy controls (not tremor, all 11 tasks), PADS Parkinson's/essential-tremor rest and arms-out windows with rules score ≥ 34 (weak tremor, 242 windows), team everyday activities (p01, p02). Team imitated tremor left out. Grouped 5-fold by person; every result is on people the model never saw:

| Held out | Model | Rules (score ≥ 33) |
| --- | --- | --- |
| PADS healthy, each of 11 tasks | 0–0.3% false tremor | 0–6.4% |
| PADS weak patient tremor | 90% found, 3% unsure | 100% (selected by the rules) |
| p01 brushing / p02 brushing | **0% / 0%** | 64% / 80% |
| p01 stirring, writing, walking, typing, rest | 0% | 0% |
| p01 waving | 10% | 10% |

**The rules score brushing as tremor 64–80% of the time**, so the live brushing demo needs the model. Before gravity was rebuilt, p01's brushing was 36% (and 64% with only p01's activities in training): PADS has no brushing, so team recordings of everyday look-alikes are what teach it. More people's brushing, stirring, waving and writing (about 5 minutes per person; no tremor imitation) will make this hold for new people.

Limits: weak labels (selected by the rules, not marked by a clinician), two team people, imitated tremor not usable. Don't compare the rules with the model on the weak tremor windows.

### The Colab comparison (Laptop B, `report-20261201-1421`)

Same 2,534 windows, grouped cross-validation by person:

| | XGBoost (deployed) | ssl-wearables (notebook's pick) | Rules |
| --- | --- | --- | --- |
| PADS weak tremor found | 40% (avg. precision 0.993) | 97% | 15–26% |
| PADS healthy, false tremor per task | 0% | 0–9.5% | 0% |
| Team look-alikes (held out), false tremor | 0% for all | brushing 69%, stirring 100%, writing 100%, waving 60%, typing 39% | — |

The decision rule picked ssl-wearables because the team had no tremor windows, so it decided on PADS alone and never saw the look-alikes. XGBoost is deployed: for Kineon a false alarm on brushing is worse than a missed weak window. ssl-wearables also carries Oxford's academic-only licence. The rule should cap look-alike false tremor before it compares recall.

Live, on a new person (p03, 1 Dec 2026): brushing 5 of 5 windows not tremor with XGBoost; the rules called 2 of them tremor (scores 94 and 86).

## Demo: replaying a real patient

Nobody on the team has tremor, and the deployed model (`xgb-fv2-20261201-1421`, tremor at probability ≥ 0.995) does not call imitated tremor tremor. [`scripts/replay_pads.py`](../scripts/replay_pads.py) sends real PADS recordings to the backend through `/v1/windows`, as watch windows, converted the same way as for training, one every 10 s:

```
cd backend && PYTHONPATH=. uv run python ../scripts/replay_pads.py data/pads --patient pads-replay --with-healthy
```

A healthy control at rest is refused (not tremor); Parkinson's patients 060 and 223 at rest score 94–100 at 4–4.5 Hz (model 0.9999). 132 PADS patient recordings are called tremor in every window. On the iPhone, set **Account → Patient ID** to `pads-replay` to see it in the Model check card and History; the doctor dashboard opens the same id. Use an id of its own: the script refuses one the labeller is labelling, so patient data never lands in team training files. Say on stage that it is a replayed recording of a real patient from a public dataset.

## Hand-over to Laptop B

- `handover/laptop-b-pads-20261201/` in the repo: PADS rows only (2,445 windows, 143 people), public data.
- The full set (2,534 windows, 145 people, with p01/p02) goes privately. Put the three files in `backend/data/training/` and run the notebook from `main`; it falls back to deciding on all held-out people when the team has no tremor windows.

Cite PADS (Varghese et al., npj Parkinson's Disease 2024; doi:10.13026/m0w9-zx22) wherever it is used; non-commercial only.
