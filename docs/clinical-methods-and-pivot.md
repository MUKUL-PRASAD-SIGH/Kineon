# Kineon pivot: clinical methods, history-aware detection and the guardian loop

1 Dec 2026. What changed in Kineon's design, why, what clinicians actually do, and how much of it a wrist watch can replicate.

**The decisions, in short:**

1. **Narrower claim.** Kineon detects tremor-like wrist movement, tells it apart from everyday movement, and tracks it over time for the doctor. It does not diagnose.
2. **History-aware detection.** A single 10-second window no longer decides anything that alerts someone. An alert needs tremor sustained across several windows, above the person's own usual level.
3. **Personal movement baselines.** Each person's own brushing, writing, stirring and so on can be recorded under normal conditions. A later window that matches their own movement is not counted as tremor.
4. **A guardian loop.** A sustained episode raises an alert. The guardian calls and answers: tremor, a false positive (and what it was), or not sure, with notes for the doctor and about medication. The doctor sees the log.
5. **A guided exam.** The clinical bedside tests translated to the watch, giving measurements for the clinician, never a diagnosis.

All five are built in the backend and dashboard (branch `history-aware-detection`). The iPhone and Android screens for them are not built yet (section 9).

## 1. The claim

| Problem | What it means | Kineon |
| --- | --- | --- |
| Tremor-like movement detection | Is there a sustained, rhythmic, involuntary-looking oscillation, as opposed to everyday movement? | **Now.** History-aware detection, look-alikes, guardian verdicts |
| Tremor characterisation | How strong and how fast is it, and does it appear at rest, in posture or during movement? | **Next.** Guided exam built in the backend; app flow not yet |
| Clinical diagnosis | What is causing it: Parkinson's, essential tremor, drugs, thyroid, functional? | **Never by Kineon.** The clinician decides, with history and examination |

Say "detects and tracks tremor-like movement", never "detects Parkinson's" or "diagnoses tremor". Imitated tremor in the team's recordings is voluntary; every result based on it must say so.

## 2. Detection now uses the person's history

**Before:** each 10-second window was scored on its own. The personal baseline (median of the last 200 good readings) was only shown on charts. One brushing window could look like tremor, and nothing stopped that from being treated as tremor.

**Now** ([`app/sense/history.py`](../backend/app/sense/history.py)):

- **A window is a measurement; an episode is a finding.** Each window is still scored and shown, with its confidence band.
- **Two stages: concern first, an alert only when it keeps going.** A window is *tremor-like* when it is scored as tremor above the person's own level, or when the model was "not sure" (it leaned towards tremor, below its strict cutoff).
  - **Concern:** 3 tremor-like windows within about a minute (60 s). The app and the guardian page show "Watching: tremor-like movement for about a minute. Not confirmed yet, so no alert." Nobody is called.
  - **Alert:** a long, steady run over the last 5 minutes. At least 18 windows arrived (a silent watch proves nothing), 70% of them are tremor-like, with no gap longer than 60 s, at least 6 are confirmed tremor, and their frequency stays within 1.5 Hz of its median. Tremor keeps its rhythm; brushing, walking and hand exercises come and go and wander in frequency. In practice an alert takes about 3–4 minutes of continuous tremor.
  - **Or it keeps coming back:** at least 3 separate bouts (each at least 3 tremor-like windows) within 15 minutes, with one rhythm across them (at least 6 confirmed windows, frequency within 1.5 Hz). Rest tremor returns every time the hand rests; brushing or a forced shake happens once and does not come back.
  - **Checked on real recordings, 1 Dec 2026** (replayed in order with the model at tremor 0.8 / not sure 0.5): the team's brushing, waving, typing, stirring, writing and walking gave no alert (one brushing session showed concern). Monipar: concern in 15 of 28 patient recordings with real tremor, 1 of 86 patient recordings without tremor, 0 of 56 healthy. It gave an alert in 2 of 28 tremor recordings and in none of the others. Monipar has only about 6 minutes of rest per recording, in at most 3 bouts, so it cannot show how often longer wear alerts.
- **Why two stages:** the deployed model is strict per window (tremor only at p ≥ 0.995), so it misses most single windows of slight tremor. Its "not sure" windows still carry the signal. Concern uses them early, and the long, steady run is what makes it sure.
- **Each window must be above the person's own level:** at least the larger of a score of 10 and their usual score + 15. The floor was 20; slight Parkinson's tremor on a smartwatch scores about 8 (Monipar, `public-datasets.md`), so 20 blocked it.
- **The usual score comes from before the look-back period**, so an episode can't raise its own bar. It needs at least 20 earlier readings; before that, only the floor of 10 applies.
- **For someone who already has tremor,** an alert therefore means "worse than usual", not "tremor again".
- **Only watch windows count.** Phone tests are on-demand checks, not continuous wear.
- **Episodes merge:** a new episode within 10 minutes of an open alert extends it instead of alerting again.
- **`GET /v2/patients/{pid}/status`** says whether there is concern (`concern`, `concern_since`) and whether an episode is in progress (`sustained`), with the threshold and baseline used.

These numbers (3 in 60 s; 5 minutes, 18 windows, 70%, 60 s gap, 6 confirmed, 1.5 Hz; 3 bouts in 15 minutes; 10, +15, 10 minutes) are first guesses, marked `shortcut:` in the code. The guardian verdicts are the data to tune them with (section 8).

## 3. Personal movement baselines

Brushing teeth looks different on every wrist, and a shared model can only learn the average. Kineon now keeps a profile of each person's own everyday movements ([`app/sense/personal.py`](../backend/app/sense/personal.py)):

- **Record:** the person does each activity under normal conditions while someone watches, 30 seconds or more. Today that goes through capture mode and [`calibrate_from_capture.py`](../scripts/calibrate_from_capture.py) (Laptop C, step C5); later through an app screen.
- **Profile:** for each activity, the mean and spread of 11 shape features: frequency, peak sharpness, drift, spread, strength variation, wrist rotation, and so on.
- **Use:** when a watch window is tremor-like, and the model or the rules would score it, it's compared with the person's profiles. If it matches one closely (distance ≤ 2.0), it is withheld as `voluntary_movement`, with the activity named.

**Safety rules,** because a real tremor must never be explained away:

1. **Rest is never calibrated.** For someone with rest tremor, their "normal rest" would be the tremor itself.
2. **A perfectly steady rhythm is never suppressed,** even if it matches a profile. That means strength varying less than 15% and frequency drifting less than 0.3 Hz. Brushing and writing wander; tremor holds steady.
3. **At least 3 windows** before an activity's profile is used.

**Its limit:** a personal baseline describes normal movement. It can't decide whether someone has a neurological condition; the shared model and the clinician still do. A chronic tremor that is always present would show up in the episode threshold (section 2), not here.

On synthetic data, brushing windows that the rules wrongly score as tremor match the person's own brushing profile at distances of 0.7–1.3. Steady tremor matches nothing.

## 4. The guardian loop

```mermaid
flowchart LR
  W["Watch windows<br/>every 10 s"] --> S["Score each window<br/>quality, rules or model"]
  S --> P["Personal movement filter<br/>matches own brushing? withhold"]
  P --> H["History<br/>above own baseline"]
  H -- "3 tremor-like in 60 s" --> C["Concern: shown,<br/>nobody called"]
  H -- "nothing" --> N["Shown on charts only"]
  C -- "steady run over 5 min" --> A
  A["Alert"]
  A --> G["Guardian calls the patient"]
  G --> V{"Answer"}
  V -- "It was tremor" --> L["Alert log"]
  V -- "False positive + cause" --> L
  V -- "Not sure" --> L
  L --> D["Doctor dashboard:<br/>Alert log with notes"]
  L -. "planned" .-> T["Training labels"]
```

**What is stored with each answer** (`POST /v2/alerts/{id}/verdict`):

- the verdict;
- for a false positive, what it really was, such as `brushing`, `vehicle` or `electric_toothbrush`;
- a free-text note for the doctor;
- a medication note;
- who answered (guardian or patient), and when.

Every answer is also written to the audit log.

**Where it shows:**

- **Guardian:** the guardian page at `/guardian` in the dashboard, standing in for the app screens.
- **Doctor:** the **Alert log** section of the patient view (`GET /v2/doctor/patients/{pid}/alerts`, with the clinic key).

**Why it matters beyond the alert:** a guardian's "false positive, it was brushing" is a free, real-life label of exactly the windows the model got wrong. That's the data that improves the model most (section 8).

**Demo-grade for now:** the patient and guardian routes have no sign-in, like the other patient routes. Use only test patients on a trusted network.

## 5. How clinicians assess tremor

### 5.1 History and classification

The International Parkinson and Movement Disorder Society (MDS) defines tremor as "an involuntary, rhythmic, oscillatory movement of a body part". Its 2018 consensus classifies tremor on two axes ([Bhatia et al. 2018](https://pubmed.ncbi.nlm.nih.gov/29193359/)):

- **Axis 1, clinical features:**
  - history: age at onset, family history, how it evolved;
  - tremor characteristics: body distribution and activation condition (rest, posture, movement);
  - associated signs, and tests.

  Tremor syndromes, either isolated or combined with other features, are defined here.
- **Axis 2, cause:** acquired, genetic or idiopathic.

Classic frequency ranges ([AAFP review, 2003](https://www.aafp.org/afp/2003/1015/p1545.html)):

| Tremor | Range |
| --- | --- |
| Rest tremor | 3–6 Hz |
| Postural | 4–12 Hz |
| Essential tremor | 4–12 Hz |
| Parkinson's | 4–6 Hz |

These overlap, so frequency alone can't tell causes apart. Enhanced physiological tremor comes from thyrotoxicosis, low blood sugar, drugs such as caffeine, lithium and beta-agonists, and alcohol or benzodiazepine withdrawal.

### 5.2 The bedside examination and rating scales

The clinician watches the hand in set positions:
- **at rest,** relaxed in the lap;
- **in posture,** arms out in front;
- **in movement,** finger to nose;
- **while writing or drawing a spiral.**

They also check for other neurological signs.

| Scale | What it rates | Amplitude cut-offs | How checked |
| --- | --- | --- | --- |
| MDS-UPDRS 3.15–3.17 (postural, kinetic, rest) | Maximal amplitude, 0–4 | ≤1 cm, 1–3 cm, 3–10 cm, >10 cm | Search summary of a 2022 accelerometry study; not opened |
| MDS-UPDRS 3.18 (constancy of rest tremor) | Share of the exam with tremor present | ≤25%, 26–50%, 51–75%, >75% | Same |
| TETRAS performance subscale | Estimated maximum amplitude per task, 0–4 | Different from MDS-UPDRS | Search summary of trial protocols; not opened |

Ratings and measured amplitude follow a logarithmic law: across five labs and 928 patients, a 0–4 rating relates to amplitude in cm as T₂/T₁ = 10^(α(TRS₂−TRS₁)), so "a 1-point change in TRS represents a substantial change in tremor amplitude" ([Elble et al., Brain 2006](https://europepmc.org/search?query=DOI:10.1093/brain/awl190)). Measured amplitude can therefore track change finer than a 0–4 rating can.

### 5.3 The neurophysiology lab

When the bedside picture is unclear, accelerometry with surface EMG measures frequency, amplitude and muscle bursts. Tests used to tell functional tremor from organic tremor ([electrophysiology review](https://europepmc.org/article/PMC/PMC10756160)):

- **Loading:** a 500 g weight on the wrist.
- **Entrainment:** the other hand taps at a set rate, and the tremor rhythm moves to the tapping rate.
- **Ballistic movement:** a quick movement of the other hand transiently stops a functional tremor.
- **Coherence** between the two hands: "not observed in organic tremors".

A test battery combining these, with a cut-off of 3 points, reached a sensitivity of 89.5% and a specificity of 95.9%.

The classic weighting rule says a mechanical-reflex tremor, such as enhanced physiological tremor, drops in frequency with added mass, while a central tremor keeps its frequency. That's standard teaching, but I haven't checked it against a source in this research.

### 5.4 What wearables can and can't do

- **Frequency and amplitude only:** a 2021 review says wearable solutions "can reliably estimate only tremor frequency and amplitude". It names their weakness as "accuracy in distinguishing between tremor and other movements or artifacts" ([Wearable devices for assessment of tremor](https://europepmc.org/article/PMC/PMC8226078)).
- **Smartwatch rest tremor:** a study with a consumer smartwatch accelerometer in 18 Parkinson's patients found "a high agreement between the amplitude and constancy measurements" and the clinical ratings ([PMC7794726](https://europepmc.org/article/PMC/PMC7794726)).
- **Digitised spirals:** they measure tremor amplitude in cm against an ideal spiral, but "this method does not calculate tremor frequency". A pilot with 7 essential-tremor patients found manual and digital scoring correlated at r = 0.91 ([Longardner et al. 2024](https://europepmc.org/article/PMC/PMC11324214)).
- **Multi-day monitors** such as PKG are worn for 6 days and give reports for the clinician (see [`model-moats-and-positioning.md`](model-moats-and-positioning.md)).

## 6. Replicating the clinic on a wrist watch

| Clinical method | Kineon's watch version | Status |
| --- | --- | --- |
| History: when, which condition, what makes it worse | Guardian and patient notes on alerts; dose log; medication notes | ✅ Built (notes, dose log) |
| Rest / posture / kinetic examination | Guided exam tasks `rest`, `posture`, `kinetic`: frequency, strength, wrist displacement, constancy per task; rest- vs action-predominance | ✅ Backend (`POST /v2/patients/{pid}/exam`); ⬜ app flow |
| MDS-UPDRS amplitude bands | Estimated band from wrist displacement (peak-to-peak, from acceleration and frequency) | ✅ Backend, labelled "an estimate, not a rating"; wrist displacement understates fingertip amplitude |
| MDS-UPDRS 3.18 constancy | Share of 2 s segments with a clear rhythm | ✅ Backend |
| Loading test (500 g) | `loaded` task holding a full 500 ml bottle: frequency shift and amplitude ratio against posture | ✅ Backend |
| Entrainment (tapping) | `tapping` task with the other hand tapping at a set rate: does the tremor move to that rate? | ✅ Backend; the app needs a metronome for the tapping hand |
| Ballistic pause | A quick movement of the other hand; look for a pause | ⬜ Not built |
| Two-hand coherence | Needs a sensor on each wrist (two watches, or watch + phone in the other hand) | ⬜ Not possible with one watch |
| Surface EMG | No muscle sensor on a watch | ❌ Not possible |
| Spiral and writing | Draw on the iPhone screen; amplitude in cm | ⬜ Planned (phone, not watch) |
| Re-emergent tremor (tremor returning seconds after holding a posture) | Time from posture start to tremor onset in a continuous posture recording | ⬜ Not built; latency not yet confirmed in a source |
| Multi-day monitoring | Continuous watch windows, episodes, alert log, baseline over weeks | ✅ Backend and dashboard |

## 7. The Kineon algorithm

Each layer catches a different kind of mistake, and each is in the code:

```mermaid
flowchart TB
  Q["0. Quality gate<br/>flat, clipped, noisy, too short or slow: refused"] --> D["1. Per-window detection<br/>rules, XGBoost or ssl-wearables:<br/>tremor / not tremor / not sure"]
  D --> P["2. Personal movement filter<br/>matches the person's own everyday movement: withheld"]
  P --> E["3. History<br/>sustained episode above own baseline"]
  E --> V["4. Human verdict<br/>guardian or patient answers the alert"]
  V --> X["5. Characterisation<br/>guided exam on request"]
  X --> R["6. Longitudinal report<br/>trends, doses, alert log, signed export"]
```

**Proprietary** doesn't mean a secret formula. The layers use public techniques: spectra, gradient boosting, nearest-profile matching. What a competitor can't copy is the data and the tuning behind each layer:

- **the look-alike library** recorded on the Apple Watch;
- **personal movement profiles;**
- **guardian-verified false positives and confirmed episodes** from real life;
- **thresholds tuned on that data.**

The combination is also uncommon: no product in our comparison states a refusal rule, a personal-movement filter, history-based alerting and a human-verified alert log together.

Not in this design yet: naming the activity (brushing, walking) as its own layer. It needs a multi-class model, which is more likely to be visibly wrong with little data. It stays a later step.

## 8. What to do next in the notebook

1. **Re-run the dry run with the newest notebook.** The synthetic data now has tremor styles, conditions and two look-alikes, so every new table appears. Upload `notebooks/kineon_training_colab.ipynb` from `main`.
2. **On the real data,** read the three tables after section 7:
   - the comparison (decision rule);
   - the **look-alike report**: anything above 0.05 still fools that model;
   - **results by recording condition**: the tremor styles a model misses, and conditions such as a loose strap where false tremor jumps.

   Send what you find to Laptop C as a recording request ("more fast-fine tremor", "more loose-strap brushing").
3. **Don't tune on the test.** The cutoffs are chosen on training participants only; keep it that way. Don't change `MAX_FALSE_TREMOR` after seeing results.
4. **After alerts are in use,** export the windows inside each answered alert (the backend now keeps raw windows). Add them as training data: false positives as not tremor, with the guardian's cause as the look-alike tag. Confirmed tremor stays out of training until a clinician confirms it. A notebook section for this is planned.
5. **Tune the history thresholds** (concern 3 in 60 s; alert 5 minutes, 70%, 1.5 Hz; +15) on answered alerts. Count how many alerts were false positives at each setting, and pick the setting that keeps confirmed episodes while removing most false positives.
6. **Test the personal filter properly,** once enough people have calibration recordings. For each held-out person, build their profile from one session and test on another, and report how many look-alikes it removes and whether any tremor window is lost.
7. **Leave `features.py` alone** unless you bump `FEATURE_VERSION` and rebuild the training set.

## 9. Not built yet

| Item | Why it matters | Needs |
| --- | --- | --- |
| Guardian alert screen in the iPhone and Android apps | The guardian page is a web stand-in | Swift and Kotlin work; Swift needs a Mac |
| Push notifications to the guardian | Not planned: the team decided not to set up APNs or Firebase. The backend code exists but stays off | The `/guardian` page and the app's Guardian home check for alerts while open, and the apps show a local notification |
| Calibration screen in the app | Today calibration goes through capture mode and a script | App work |
| Guided exam screen with a metronome for the tapping task | Today the exam API needs windows sent to it | App work |
| Turning answered alerts into training labels automatically | The guardian data flywheel | Backend + notebook (section 8, step 4) |
| Sign-in for patients and guardians | The new routes are demo-grade, like the existing patient routes | Real identity, before any real patient |
| Re-emergent tremor, ballistic pause, spiral on the phone | More of the clinical exam | Research and app work |
| Tuned thresholds | Every number in history, personal and exam is a first guess | Real recordings and answered alerts |

## 10. Limits and the path to clinical evidence

- **Imitated, not real:** every number from the team's recordings is about imitated tremor.
- **Real patients next:** a clinical claim needs consented patients with real tremor, clinician ratings (MDS-UPDRS or TETRAS) at the same time as the watch recordings, and an independent test set.
- **The exam's amplitude is an estimate:** it's derived from wrist acceleration and frequency. It needs calibrating against clinician ratings before any band is reported as more than that.
- **The functional-tremor tests need clinicians:** loading and entrainment are signs neurologists interpret, not results Kineon may state as findings.

## Sources

Read for this document (abstract or open-access full text, via Europe PMC):

- [Bhatia et al., MDS consensus on tremor classification, Mov Disord 2018](https://pubmed.ncbi.nlm.nih.gov/29193359/) (abstract)
- [Elble et al., Tremor amplitude is logarithmically related to 4- and 5-point tremor rating scales, Brain 2006](https://europepmc.org/search?query=DOI:10.1093/brain/awl190) (abstract)
- [Electrophysiology in functional movement disorders: an update](https://europepmc.org/article/PMC/PMC10756160) (full text, first part)
- [Wearable devices for assessment of tremor](https://europepmc.org/article/PMC/PMC8226078) (full text)
- [Automatic resting tremor assessment in Parkinson's disease using smartwatches](https://europepmc.org/article/PMC/PMC7794726) (full text, first part)
- [Longardner et al., digitised spiral analysis in essential tremor, 2024](https://europepmc.org/article/PMC/PMC11324214) (full text, first part)
- [Tremor review, Am Fam Physician 2003](https://www.aafp.org/afp/2003/1015/p1545.html)

From search summaries only, not opened (check before quoting):

- MDS-UPDRS 3.15–3.18 amplitude and constancy cut-offs ([J Clin Med 2022, intraoperative accelerometry](https://doi.org/10.3390/jcm11092275))
- TETRAS amplitude bands (clinical-trial protocols on clinicaltrials.gov)
- Smartwatch multi-task tremor algorithm accuracies ([Sensors 2025](https://www.mdpi.com/1424-8220/25/14/4313))

Not found in any source read: the latency of re-emergent tremor, and the exact weighting-test frequency rule.
