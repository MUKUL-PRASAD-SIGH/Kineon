# Kineon: Model Choice, Moats and Competitive Position

1 Dec 2026 · Mukul Prasad

## Summary

Kineon will pick its tremor model by testing three candidates on the same Apple Watch recordings and keeping the one with the fewest false "tremor" calls on everyday movement. The candidates, in order: tuned spectral rules, an XGBoost model on signal features, and a fine-tuned pretrained wrist model (Oxford's ssl-wearables).

The model answers one question, tremor or not, and says "Not sure" when it lacks confidence. Its job is to stop everyday movement such as brushing being scored as tremor. Today a steady 4 Hz brushing motion scores 69 and is called resting tremor, so this is the weakness the model must fix.

Kineon is not the first to track tremor from a wrist. Apple's Movement Disorder API, Rune Labs' StrivePD and research devices already do. Kineon's case rests on what they do not combine: it refuses to guess, works on iPhone and Android, gives doctors a report anyone can verify, and is built for Indian clinics and languages. Each claim below is marked built, in progress or planned, and only built claims go on stage as fact.

## Model plan: three candidates, one test

All three candidates answer the same binary question and are judged on the same held-back Apple Watch recordings. The winner is the one with the lowest false "tremor" rate on everyday movement, at an acceptable rate of "Not sure".

| # | Candidate | What it is | Data it needs | Licence | Strength | Weakness |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Tuned rules | Today's spectral rules in `score.py` plus 2–3 new measures (strength variation over the window, wrist rotation) | Team recordings for tuning and testing | Ours | Explainable, fast, no training | Hand-set cutoffs may not hold for new people |
| 2 | XGBoost | Gradient-boosted trees on about 15 signal features from a shared `features.py` | Labelled windows: team recordings plus public data | Open source (Apache 2.0) | Strong on small tables of features, easy to inspect | Only as good as the features we design |
| 3 | ssl-wearables, fine-tuned | Oxford's 1D ResNet (about 10M parameters) pretrained on about 700,000 person-days of UK Biobank wrist data, with a new 2-class output layer | Same labelled windows, resampled to 30 Hz | Academic use only; commercial use needs a licence from Oxford | Learns from raw motion, needs fewer labels | Licence; never tested on tremor; harder to explain |

**What the model outputs.** A tremor probability. Above a high cutoff the window is "Tremor" and the existing 0–100 score is shown. Below a low cutoff it is "Not tremor" and the backend returns `insufficient_data` with reason `voluntary_movement`. In between it is "Not sure", with reason `uncertain_activity`. The intensity score stays with the existing scorer.

**Data.**

- Team recordings from the Apple Watch, saved by a capture mode on the backend: 4+ people, 8 activities, 3 sessions each. Labels `tremor_mimic` and `postural_bottle` count as tremor; rest, brushing, writing, stirring, walking, waving and typing count as not tremor.
- Public data, if access is granted: the Michael J. Fox Foundation Levodopa Response Study (31 Parkinson's patients, wrist sensors, clinician-rated tasks). Whether it has a tremor rating per task is still to be confirmed.
- PADS (PhysioNet) is used only to test data loading; it has no per-window tremor labels.

**How we test.** Leave one person out at a time, so no person is in both training and test. Report, for each candidate:

1. False "tremor" rate on each everyday activity, brushing first.
2. Tremor recall on the tremor recordings.
3. Share of windows answered "Not sure".
4. Average precision, with a range from resampling people.

**Decision rule.** Pick the candidate with the lowest false "tremor" rate on brushing and writing, provided tremor recall is within 5 points of the best and "Not sure" stays under about a third of windows. If the model loses to tuned rules, ship the rules. If ssl-wearables wins but its licence is not cleared, ship the runner-up.

**Order of work.** Rules first (no training data needed), then XGBoost, then ssl-wearables. Settings such as tree depth and the "Not sure" cutoffs are fixed only after real recordings arrive; synthetic data is used only to check the code runs.

## How the model fits the current architecture

The model runs only on the backend, between the quality checks and the existing score, so the Apple Watch, iPhone and Android apps need no change.

```mermaid
flowchart LR
  W["Apple Watch<br/>50 Hz windows to phone"] --> P["iPhone<br/>uploads /v1/windows"]
  A["Android phone<br/>phone test, same API"] --> Q
  P --> Q
  subgraph B["Backend (FastAPI)"]
    Q["Quality checks at 50 Hz<br/>rate, length, flatline, clipping, noise"] --> M["Model gate (new)<br/>Tremor / Not tremor / Not sure"]
    M --> S["0-100 score + confidence band<br/>existing scorer, unchanged"]
    S --> H["Baseline, history, signed export<br/>SQLite, Ed25519 digest"]
  end
  H --> D["Doctor dashboard<br/>history, live link, verify"]
```

- **Input matches.** The watch sends 10 s windows of 3-axis motion in g with gravity included (`MotionCapture.swift`). ssl-wearables takes 10 s × 3 axes at 30 Hz; the backend resamples 50 → 30 Hz. Tremor (3–12 Hz) stays under the 15 Hz limit.
- **No contract change.** "Not tremor" reuses `insufficient_data` with reason `voluntary_movement`; "Not sure" adds the reason `uncertain_activity`. No client regeneration is needed.
- **Serving.** Train in a separate PyTorch environment, export to ONNX, run with `onnxruntime` in the backend. About 10M parameters, roughly 40 MB, one window every 10 s on a CPU. ONNX export is not documented by the authors and must be tested.
- **Fallback.** If the model file is missing or fails to load, the backend uses the current rules, as today.

## Competitive landscape

The benchmark is Apple's own Movement Disorder API: it already measures resting Parkinson's tremor on every recent Apple Watch, and Apple's research behind it was validated on 343 patients. Any judge who knows the field will ask why Kineon is not just using it.

| Product | What it is | Sensors | Measures tremor? | Platforms | Regulatory | Cost |
| --- | --- | --- | --- | --- | --- | --- |
| [Apple Movement Disorder API](https://developer.apple.com/documentation/coremotion/cmmovementdisordermanager) | Built-in watchOS API; per-minute share of time with no, slight, mild, moderate or strong tremor ([CMTremorResult](https://developer.apple.com/documentation/coremotion/cmtremorresult)) | Apple Watch | Yes: resting Parkinsonian tremor, 3–7 Hz, plus dyskinesia | Apple Watch only (watchOS 5+) | Needs an Apple entitlement; only for clinically diagnosed patients | Free to approved apps |
| [MM4PD](https://europepmc.org/article/MED/33536284) (Powers et al., 2021) | Apple's published research system | Apple Watch | Yes: resting tremor and dyskinesia; tremor matched clinician severity at ρ = 0.80 | Research | Research, 343 participants, up to 6 months | Not a product |
| [StrivePD](https://www.statnews.com/2022/06/13/apple-watch-parkinsons-rune-fda/) (Rune Labs) | Patient app built on Apple's API, plus symptom and medication logging | Apple Watch | Yes, via Apple's API | Apple Watch + iPhone | FDA cleared, 510(k) K213519 (reported June 2022) | Not stated |
| [PD-Trends](https://pd-trends.com/) | Patient app showing tremor and movement patterns over time | Apple Watch | Yes, via Apple's MM4PD API | Apple Watch + iPhone; Android planned | Not stated | Not stated |
| [PKG](https://www.frontiersin.org/journals/neurology/articles/10.3389/fneur.2024.1470928/full) (PKG Health) | Wrist logger worn for 6 days, then a clinical report | 1 wrist | Yes | Dedicated device | FDA, CE IIa, TGA | £225 per report (NICE) |
| [Kinesia 360](https://www.frontiersin.org/journals/neurology/articles/10.3389/fneur.2024.1470928/full) (Great Lakes NeuroTech) | Home kit with app | Wrist + ankle | Yes, incl. essential tremor | Dedicated device + app | FDA, CE I, TGA | £224 per report (NICE) |
| [KinesiaU](https://www.frontiersin.org/journals/neurology/articles/10.3389/fneur.2024.1470928/full) (Great Lakes NeuroTech) | Wrist device | 1 wrist | Yes | Dedicated device | FDA, UKCA | £64 per patient (NICE) |
| [PDMonitor](https://www.frontiersin.org/journals/neurology/articles/10.3389/fneur.2024.1470928/full) (PD Neurotechnology) | Full-body monitoring | 5 body-worn | Yes | Dedicated devices | CE IIa | £350 per month (NICE) |
| [STAT-ON](https://www.frontiersin.org/journals/neurology/articles/10.3389/fneur.2024.1470928/full) (Sense4Care) | Waist sensor for ON/OFF, gait, falls | 1 waist | No | Dedicated device | CE IIa | £1,600 per year (NICE) |
| [Lifespark WALK](https://thebetterindia.com/changemakers/mumbai-wearable-device-parkinsons-freezing-of-gait-10966026) (Mumbai) | Leg wearable that cues walking during freezing of gait | Lower legs | No | Device + app | CDSCO licence, ISO 13485 | About ₹50,000 |
| **Kineon** | Watch or phone tremor tracking, doctor dashboard, signed reports | Apple Watch or phone | Yes, 3–12 Hz, rest and action | iPhone + Watch, Android (phone test) | None; hackathon prototype | Not set |

**What the market says is wrong.** A 2024 review of commercial Parkinson's monitors found adoption limited by "concerns about their accuracy, complexity of use, and lack of independent validation", and "serious issues with false positives" ([Rodríguez-Martín and Pérez-López, Front. Neurol. 2024](https://www.frontiersin.org/journals/neurology/articles/10.3389/fneur.2024.1470928/full)). PDMonitor's five sensors are named as a barrier to adherence. Kineon's refusal to guess speaks directly to the false-positive complaint.

**Where Kineon is weaker.** It has no clinical validation and no regulatory clearance; Apple, StrivePD, PKG and Kinesia all have one or both. In India we found Lifespark (gait, not tremor) but no smartwatch tremor tracker; absence from a web search is not proof none exists.

## What sets Kineon apart

No single feature below is unique; the combination is, and no product in the comparison above offers it. Only rows marked Built may be stated as fact on stage.

| Differentiator | Why it matters | Who lacks it | Status | Evidence |
| --- | --- | --- | --- | --- |
| Refuses to guess: bad or ambiguous data returns "Not enough data" with a reason, never a zero | Answers the review's false-positive complaint; a doctor never acts on a fake number | Not stated for any product we checked | Built | `score_window` returns `insufficient_data` + `reason`; `ScoreDisplay` on iOS and Android |
| Confidence band on every score, from three sub-windows | The doctor sees how sure the reading is | Apple reports percentages per minute, no band | Built | `sense/score.py` |
| Tells everyday movement apart from tremor (brushing, writing) | Wrist trackers misread repetitive daily movement | Apple limits itself to resting tremor | Not working yet | Today a steady 4 Hz brushing motion scores 69.2 as resting tremor; fixing this is the model plan above |
| Works on any Apple Watch with no entitlement, plus Android phones | Apple's API needs an Apple approval and is watch-only; StrivePD and PD-Trends are iPhone-only | Apple API, StrivePD, PD-Trends | Partial | iPhone + Watch ran end to end on 1 Dec 2026; Android builds and passes tests but has not run on a phone |
| Wider band, 3–12 Hz, covering action and postural tremor | Apple's documented band is resting tremor at 3–7 Hz | Apple API | Built | `sense/score.py` tremor band; not clinically validated |
| Reports anyone can verify: SHA-256 hash, Ed25519 signature, public check | A tampered PDF fails verification; trust without calling the clinic | Not stated for any product we checked | Built | `X-Report-Digest`, `GET /v1/verify/{digest}`, in-browser hashing; QR code on the PDF is planned |
| Personal baseline: each patient compared with their own last 200 good readings | Tremor varies between people; change matters more than a fixed number | Not stated for any product we checked | Partial | `twin/baseline.py`; no rest-only or time-of-day baseline yet |
| Patient-approved live sharing: the phone and the doctor both confirm a 6-digit link | Consent is explicit and two-sided; exports need consent and are audited | Not stated for any product we checked | Partial | `/v1/links`, consent and audit tables; auth is demo-grade (shared clinic key) |
| Indian languages in reports: Hindi and Kannada | Reaches patients and carers outside English | No product we checked states Indian-language support | Partial | `report/summary.py`; text is machine-written and unreviewed; the PDF is English-only |
| Calm Mode: breathing haptics on the watch and a voice script | Something to do in the moment, not just a chart | Not stated for any product we checked | Partial | Rules and haptics built; the ElevenLabs voice was never called against the real API |
| Live spectrum on the projector, next to a naive tracker that gets brushing wrong | Shows the refusal working, live | — | Planned | Plan tasks C1–C3 |
| Model chosen by a published head-to-head test | A model claim backed by numbers on our own watch | Not stated for the products we checked | Planned | Model plan above |
| Tested against a named list of 28 everyday look-alikes, including Indian ones (auto-rickshaw rides, rolling rotis, eating with the hand) | Published systems still mistake brushing, washing, stirring and typing for tremor; we report each look-alike's false-tremor rate per model | Not stated for the products we checked | Partial | Labeller buttons, look-alike tags and the notebook's look-alike report are built; recordings not made yet. [`false-positives.md`](false-positives.md) |

## Moats: what is hard to copy

Kineon's features can be copied in weeks; what cannot be copied is labelled data from Indian daily life, clinical evidence and trust built with doctors. The moat has to be earned through use, so the pitch should say "we are building" rather than "we have".

```mermaid
flowchart LR
  A["Patients wear Kineon<br/>watch or phone, every 10 s"] --> B["Doctors review readings<br/>review queue labels windows"]
  B --> C["Labelled daily-life data<br/>Indian activities: eating, cooking"]
  C --> D["Fewer false tremor calls<br/>model retrained and re-tested"]
  D --> E["More doctor trust<br/>signed, verifiable reports"]
  E --> A
```

Use creates labelled data that a copier cannot download; each turn of the loop adds data a copier lacks.

**Hard to copy, once earned**

1. **Labelled Apple Watch data from Indian daily life.** Public datasets come mostly from the UK, US and Europe. Eating with the hand, rolling rotis, stirring a pressure cooker and bike riding look different on a wrist. Each window a doctor reviews becomes training data. Today the review queue stores labels but not the raw motion, so the capture mode in the model plan must be built first.
2. **Validation evidence on our own device.** A head-to-head test on our watch recordings, and later a clinical study, takes months to repeat.
3. **Doctor and clinic relationships in India.** Workflows, report formats and trust in signed reports are slow to build and do not show up in code.
4. **Regulatory clearance (CDSCO), later.** Expensive and slow for a follower; it does not exist yet.
5. **A look-alike library measured on the Apple Watch.** Every everyday movement that fooled a model, recorded, tagged and re-tested after each retrain: Indian rides, kitchen work, electric toothbrushes. The published studies list a handful of look-alikes; none we found measures Indian daily life. It grows with every recording session, and a competitor has to rebuild it from scratch. See [`false-positives.md`](false-positives.md).
6. **Guardian-verified alerts.** Every alert a guardian answers ("false positive, she was brushing", "it was tremor, dose was late") is a real-life label of exactly the moments a model is unsure about, with context a sensor can't see. That data only exists for a product with families using it.
7. **Personal movement profiles.** Each person's own brushing, writing and cooking, recorded under normal conditions, make their false-positive rate lower than any shared model can. They're built per person and can't be downloaded.

**Not a moat, so do not pitch it as one**

- Signed reports, refusal to guess, Android support and the dashboard: all are open techniques that any team can rebuild.
- The model architecture: XGBoost and ssl-wearables are public. Only our data and test results are ours.
- Hindi and Kannada text: machine-written today, and easy to copy.

## Our moat at the hackathon

At the hackathon Kineon has no data moat yet: XGBoost is open source and the UK Biobank model belongs to Oxford. What it does have is a working system whose safety and trust choices run through every layer, plus a data engine designed to build the real moat. Pitch it as "today: head start and trust by design; tomorrow: data".

| Advantage now | Why it is hard to match quickly | Status |
| --- | --- | --- |
| Runs end to end on real hardware: Apple Watch → iPhone → backend → doctor dashboard → signed report | Most hackathon entries show a mock-up; ours scored real watch windows on 1 Dec 2026 | Built |
| Refusal built into every layer: scorer, API contract, iPhone, Watch and Android all show "Not enough data", never zero | Bolting this onto a product that already shows numbers means changing every screen and the API | Built |
| Trust chain: consent, audit log, two-sided live link, signed and verifiable reports | Each piece is simple; together they took the whole backend design | Built (demo-grade auth) |
| No Apple entitlement needed, and an Android app from the same contract | Products built on Apple's API cannot move to Android | Partial |
| Data engine designed in: raw capture, doctor review queue, dose log, consent records | This is how the future data moat gets built; competitors would start from zero | Built: every scored window's raw signal is stored, capture mode labels training sessions, team consent forms signed. Training consent for patients not yet |
| Real patient tremor, converted to look like our watch (PADS) | Public data from another device only helps once it is measured and aligned to ours; see the next section | Built: 2,445 PADS windows aligned and tested |
| Head-to-head model test on our own watch recordings | Shows judges we choose models by evidence, not hype | Built: three-way Colab run on 2,534 real windows. XGBoost deployed: 0% false tremor on every look-alike and PADS task; ssl-wearables found more tremor but called brushing, stirring and writing tremor |
| External test on real Parkinson's patients wearing a smartwatch the model never saw ([Monipar](https://zenodo.org/records/8104853): consumer smartwatch, about 50 Hz, a clinician's tremor grade on every sample) | The team has no patients; most entries never test on real tremor at all. We measured both the hits and the false alarms, and say which way the cutoff leans | Built: `scripts/eval_monipar.py`, 12 patients with graded tremor. XGBoost: **0% false alarms at rest, 0–7% in healthy hand exercises (rules 9–20%)**, catches 20.5% of clearly visible (grade 2) tremor at its strict cutoff. Details: [`public-datasets.md`](public-datasets.md) |

### Preprocessing: making public patient data look like our watch

We have no patients of our own yet, so the real tremor examples come from **PADS** (469 people, Apple Watch Series 4, CC BY-NC-SA), and our own recordings supply what PADS lacks: everyday movements that look like tremor (brushing, stirring, waving, writing). Mixing the two only works if PADS looks like what our watch actually sends. Measured on 1 Dec 2026, it didn't:

| | Kineon's watch | PADS as published |
| --- | --- | --- |
| Acceleration | gravity included (\|mean\| 0.985 g) | Apple's *user acceleration*, gravity removed (\|mean\| 0.011 g) |
| Rate | 50 Hz | 100 Hz |
| Start of each recording | — | a vibration to signal the start |

**What we do to every PADS recording** (`scripts/import_pads.py`):

1. **Cut the first 0.5 s**, where the watch vibrated (PADS recommends it).
2. **Rebuild gravity from the gyroscope** (`backend/app/sense/gravity.py`). Gravity on a wrist is not a fixed 1 g: when the wrist turns, its share on each axis changes, and a rotating tremor makes it swing at the tremor frequency. That swing is often the biggest part of what a watch feels during tremor, and user acceleration throws it away. We start from the direction our watch measures at rest and turn it with the recorded rotation, so PADS reads like a raw accelerometer again.
3. **Resample to 50 Hz**, our watch's rate, with filtering to avoid aliasing.
4. **Label carefully:** healthy controls as not tremor; Parkinson's and essential-tremor windows at rest or with the arms out only when they show clear tremor (weak labels, said so on every slide).

**How we know it works.** A classifier tries to tell our watch's rest windows from PADS healthy people at rest (0.5 = can't tell them apart). For comparison, one PADS person against the other 78 scores about 0.89:

| PADS conversion | Oxford's pre-trained model | Our XGBoost features |
| --- | --- | --- |
| None (as published) | 0.999: a different world | — |
| Fixed 1 g added | 0.769 | 0.932 |
| **Gravity rebuilt from the gyroscope (what we use)** | **0.763** | **0.915** |

After conversion, our watch looks to both models like just another PADS person. The effect on the model: on people it never saw, **brushing is called tremor 0% of the time** (the current rules: 64–80%), with 0–0.3% false tremor on PADS healthy people and 90% of patient tremor found. Details: [`pads-evaluation.md`](pads-evaluation.md).

**Is this a moat?** The technique isn't: any team could rebuild gravity from a gyroscope once they know to. What is hard to copy is knowing *that* it matters and having measured it on our device, plus the look-alike recordings from our own watch that PADS doesn't have. Pitch it as "we measured our watch against a public patient dataset and corrected the difference", not as secret technology.

### The cutoff: tuned for no false alarms, on purpose

The deployed XGBoost (`xgb-fv2-20261201-1421`) gives a tremor probability per 10 s window and says **"tremor" only at 0.995 or above**. "Not tremor" is 0.99 or below, and between them is "Not sure". The notebook set this cutoff so that **no everyday activity is called tremor more than 5% of the time**. For Kineon a false alarm (a guardian called because someone brushed their teeth) costs more than a missed window, because single windows never decide an alert: about a minute of tremor-like windows (including "not sure") raises a concern that nobody is called for, and only a long, steady run (3–4 minutes, steady rhythm) opens an alert.

**External test on Monipar** (12 Parkinson's patients wearing a smartwatch, never used in training, 1 Dec 2026):

| | Rules (score ≥ 45) | XGBoost (p ≥ 0.995, deployed) | ssl-wearables |
| --- | --- | --- | --- |
| False tremor at rest (patients graded no tremor, healthy) | 0% | **0%** | 0% |
| False tremor, healthy hand exercises (tapping, open-close, turning the hand, walking) | 9–20% | **0–7%** | 0% |
| Tremor found, grade 2 (clearly visible, 1–3 cm) | 7.7% | **20.5%** | 0% |
| Tremor found, grade 1 (slight, under 1 cm) | 0% | 0.5% | 0% |
| Ranking with no cutoff (AUC; 0.5 = chance) | 0.965 | 0.904 | 0.51 |

What it shows:
- **The model sees the tremor.** Its median probability is 0.90 for grade-2 tremor and 0.59 for grade-1, against 0.002 for patients at rest without tremor. The cutoff, not the model, is why it calls so little of it tremor.
- **The strict cutoff is a choice, and it works:** false alarms on healthy hand movements are a third of the rules' rate or less, and zero at rest.
- **The cost:** slight tremor is missed. Lowering the cutoff trades false alarms for hits. That choice is made on training data with a tremor-recall target, then checked on Monipar again; never tuned on Monipar itself.
- **ssl-wearables does not carry over to another watch** (about 0 for every window), which supports deploying XGBoost.
- **Limits:** 12 patients (134 of 295 tremor windows from one of them), only grades 0–2, no gyroscope.

**Be honest on stage about the model.** Say "we use XGBoost on features we designed", or "we compared against Oxford's pretrained wrist model as a research baseline". Do not call either one proprietary. If the Oxford model is shown at all, present it as a research comparison, because its licence is academic-only.

**Where the UK model fits in the demo.** The demo is the app: judges see the Apple Watch and the iPhone app. Scoring runs in the backend on a laptop on the same hotspot, as in the 1 Dec 2026 device test, so changing the model changes nothing in the app.

| Use of the UK model (ssl-wearables) | At the hackathon | In a product |
| --- | --- | --- |
| Candidate in the head-to-head test | Yes: the strongest comparison we can show | Yes, as research |
| Live scorer in the demo, in the backend | Only if it wins the test and the organisers or Oxford confirm the licence covers it | No, unless Oxford grants a commercial licence |
| Built into the iPhone or Android app | No: the licence forbids it, and it would split scoring between app and backend | No |

If the UK model loses the test or the licence answer is no, XGBoost takes the same place in the backend and the demo looks identical. XGBoost is also the model to use if scoring ever moves onto the phone: its licence allows it and it is far smaller.

**If a competitor builds on Apple's API.** Apple's API is a sensor reading, not a product, and StrivePD already uses it. Kineon competes on reach (Android, no Apple approval, 3–12 Hz), trust (refusal, signed reports, consent) and the doctor workflow. If Apple's readings become available to us, Kineon can show them next to its own. Never claim to be more accurate than Apple.

## Does the model learn on its own?

No. An XGBoost model is trained once, saved, and then only used: making a prediction never changes it. It gets better only when we deliberately retrain it on newly labelled data, test the new version against the old one, and ship it if it wins.

**Why not let it learn from every reading automatically?**

- **Readings have no labels.** The model does not know whether a window was really tremor, so learning from its own guesses would reinforce its mistakes.
- **One patient could skew it.** A loose watch or an unusual habit could quietly make it worse for everyone.
- **No one could check it.** A model that changes every day cannot be tested, and a doctor could not tell which version produced a report.
- **Regulators expect control.** The US FDA's December 2024 guidance on Predetermined Change Control Plans lets a cleared AI device change only through modifications, methods and tests described in advance ([Federal Register, 4 Dec 2024](https://www.govinfo.gov/content/pkg/FR-2024-12-04/html/2024-28361.htm)). India's rules for this are not covered here.

**How it improves instead: a controlled retraining cycle**

1. Collect raw windows from consenting users.
2. Label them: doctor reviews, patient tags on the watch, and the least-sure windows first.
3. Retrain on all labelled data. XGBoost can also continue training from a saved model ([XGBoost docs](https://xgboost.readthedocs.io/en/stable/python/python_api.html)), but a full retrain is easier to test.
4. Run the head-to-head test against the current model on held-out people.
5. Ship only if it wins, with a version number stored on every score and printed on every report.

**What does adapt automatically: the personal baseline.** Each patient's baseline is a rolling median of their own last 200 good readings (`twin/baseline.py`). It updates with every reading, but it is a statistic about that one patient, not a change to the shared model. Per-patient cutoffs would work the same way.

**For the pitch:** "The model is locked and versioned. It improves through a tested retraining cycle, and every report says which version produced it." The version number on reports is not built yet.

## Privacy and data rights

India's Digital Personal Data Protection Rules were notified on 13 November 2025, and most duties start 18 months later, around May 2027. Kineon already has consent records, an audit log and hashed secrets. It still lacks a training-use consent, data deletion, encryption at rest and authenticated patient routes. Until those exist, use only team data, with written consent.

| Rule | What it requires | Kineon today | Gap to close |
| --- | --- | --- | --- |
| DPDP notice and consent (Rule 3) | Itemised data and specific purposes; withdrawing consent must be as easy as giving it | Consent records gate exports and can be revoked (`/v1/patients/{pid}/consent`) | Add a separate purpose, "improve the tremor model", that patients can refuse without losing the app |
| DPDP security (Rule 6) | Encryption, masking or tokenisation; access control; logging; logs kept at least 1 year | Audit log; link codes and device keys stored as SHA-256 hashes | Patient routes have no authentication, no HTTPS, and the SQLite file is not encrypted |
| DPDP breach notice (Rule 7) | Tell the Data Protection Board and each affected person without delay; detailed report to the Board within 72 hours | No process | Write a one-page breach runbook |
| DPDP erasure (Rule 8) | Erase when the purpose ends or consent is withdrawn; tell the person 48 hours before erasing | Revoking consent stops exports but keeps stored readings | Add a delete-my-data route, and drop withdrawn users from the next training set |
| [Apple guideline 5.1.3](https://developer.apple.com/app-store/review/guidelines/) | Health and motion data may not be used for ads, marketing or data mining, except to improve health management or for health research with permission; no personal health data in iCloud; health research needs informed consent and approval from an independent ethics board | No ads, no iCloud storage of readings | If model training counts as research, it needs consent and an ethics approval before real patients take part |
| Third parties in our data | Emergency contacts are other people's personal data | Contacts are sent to the backend with the shared medical record | Send only what the doctor needs, or record the patient's assurance that contacts agreed |

The DPDP rows are from a law firm's summary of the Rules ([ILF, Nov 2025](https://www.ilflaw.com/publications/digital-personal-data-protection-rules-2025-notified/)); the Apple row is from the guideline text as read on 1 Dec 2026. Both need checking against the official text. This is not legal advice.

**Privacy by design, for the pitch**

- Pseudonymous participant codes; names kept in a separate list.
- Training uses only consenting users' raw windows, and withdrawn users leave the next training set.
- Doctors see a patient's data only after a two-sided, patient-approved link.
- Every export is consented, audited and signed.

**At the hackathon:** use only team members' own recordings, with written consent and participant codes. Keep recordings out of Git, and delete them after the event unless the team agrees to keep them.

## Presentation

**The claim:** "Kineon detects tremor-like wrist movement, tells it apart from everyday movement, and tracks it over time for the doctor." Not diagnosis: that stays with the clinician (see [`clinical-methods-and-pivot.md`](clinical-methods-and-pivot.md)).

Lead with the refusal: "Every wrist tracker scores something. Kineon is the one that says when it doesn't know." Then prove it live, and back every claim with the status in the table above.

**Say this**

1. The problem: wrist trackers misread everyday movement, and a 2024 review names false positives and missing validation as why doctors don't adopt them.
2. The refusal: bad or ambiguous data returns "Not enough data" with a reason, never a zero, on every screen.
3. The demo: a real Apple Watch on a wrist, a score with its confidence band, then brushing. Kineon refuses; a naive tracker beside it calls it tremor. Only show this once it passes rehearsal.
4. The doctor: 14-day history against the patient's own baseline (the illustrative demo patient, labelled as such), then a signed PDF; a tampered copy fails verification.
5. The model: "We tested three approaches head to head on our own watch recordings and shipped the one with the fewest false alarms." Show the real numbers.
6. Reach: works on any Apple Watch without Apple's approval, and on Android phones, with reports in Hindi and Kannada.
7. The moat: today, a working system with refusal and trust built into every layer; next, consented, labelled data from Indian daily life that grows with every doctor review.
8. False positives: "Even published tremor trackers mistake brushing teeth for tremor. We built a list of 28 everyday look-alikes, from auto-rickshaw rides to rolling rotis, record each one on the Apple Watch, and report for every model how often each look-alike fools it." Show the look-alike table once it has real numbers.
9. History, not a snapshot: "One 10-second reading never sets off an alarm. Kineon alerts only when tremor lasts, above that person's own usual level, after checking it against their own everyday movements. Then a guardian calls, and their answer goes to the doctor." Show the alert story from Laptop C step C6.
10. The exam: "The watch runs the neurologist's bedside tasks (rest, arms out, finger to nose, holding a weight, tapping with the other hand) and gives the doctor frequency, size and how they change." Say these are measurements for the doctor, not a diagnosis.
11. The external test: "We have no patients on the team, so we tested on 12 real Parkinson's patients wearing a smartwatch, from a public dataset the model never saw. It raised no false alarms at rest, and far fewer than the rules on healthy hand movements. We set its cutoff on purpose so a guardian isn't called for brushing: at that cutoff it catches about a fifth of clearly visible tremor in single 10-second readings, and alerts wait for tremor that lasts." Then say the next step: "Next we pick the cutoff with a tremor-catch target too, and test again."

**Do not say**

- "Diagnoses Parkinson's" or "detects Parkinson's". It tracks tremor; the doctor decides.
- That the exam tells Parkinson's from essential tremor, or spots functional tremor. It measures what neurologists use to judge that; they judge it.
- "State of the art" or "clinically validated", unless a published test backs it. Say "best of three on our test set" instead.
- "Better than Apple". Apple's system was validated on 343 patients; ours was not.
- "First in India", unless checked further. Our search found no Indian smartwatch tremor tracker, which is not proof.
- "No false positives" or "never mistakes brushing". Say the measured rate for each look-alike instead.
- An AUC on its own ("0.90 on real patients"). Always pair it with what the cutoff catches and what it misses. Don't say "detects Parkinson's tremor" as a percentage either: say "catches about a fifth of clearly visible tremor in single readings, with no false alarms at rest".
- That Hindi or Kannada text is reviewed, or that the Android app runs on phones, until both are done.

**Likely questions**

| Question | Answer |
| --- | --- |
| Why not just use Apple's Movement Disorder API? | It needs Apple's approval, is limited to diagnosed patients, runs only on Apple Watch, and its documented band is resting tremor at 3–7 Hz. Kineon reads the raw signal, covers 3–12 Hz, refuses when unsure, and runs on Android too. If Apple grants the entitlement, we can show both side by side. |
| What if someone builds this on Apple's API? | "Apple's API tells you how much someone shook in a minute. It doesn't tell a doctor whether to trust that number, it doesn't work on Android, and it only covers resting Parkinson's tremor. Kineon is the layer doctors need around the signal." |
| Does the AI run on the phone? | The watch and phone capture motion; scoring runs in our backend, so the model can be upgraded without updating the app. |
| How accurate is it? | Give the head-to-head numbers on held-out people: false-tremor rate on brushing and writing, tremor recall, "Not sure" rate. Then the external test: on 12 Parkinson's patients wearing a smartwatch (Monipar), 0% false alarms at rest, 0–7% in healthy hand exercises, 20.5% of clearly visible tremor caught per 10 s reading at the deployed cutoff. Say plainly that the team's own tremor was imitated, and that the patient tremor comes from public data. |
| Why does it miss so much slight tremor? | "On purpose, for now. The cutoff is set so everyday movement is almost never called tremor, because a false alarm calls a guardian. The model's own probability is clearly higher for tremor (0.90 against 0.002), so it sees it. The cutoff decides how much we call. And we don't rely on single readings: after about a minute of tremor-like readings, including the model's 'not sure' ones, Kineon shows a concern, and a long, steady run of 3–4 minutes makes it an alert. Next we choose the cutoff with a catch-rate target as well." |
| What data did you train on? | Our own Apple Watch recordings, labelled by activity; public data if access was granted. Name each source. |
| Your model is XGBoost; what is proprietary? | Not the algorithm. Today it is the working system and its refusal and trust design; next it is the consented, labelled data and the test results. |
| Does the model learn from patients automatically? | No. It is locked and versioned, and improves only through a tested retraining cycle on consented, labelled data. The personal baseline adapts per patient; the shared model does not. |
| How do you handle privacy? | Consent per purpose, including a separate opt-in for model training; pseudonymous codes; patient-approved doctor links; audited, signed exports. Be open that encryption at rest, patient authentication and deletion are still to build. |
| Is this a medical device? | Not yet. It is a tracking tool for doctors; clearance (CDSCO in India) is a later step. |
| What stops a big company copying you? | The features can be copied. The labelled Indian daily-life data, the validation and the clinic relationships cannot, and they grow with use. |
| What if the watch is loose or the patient is walking? | The quality checks refuse the window and say why. |
| Won't it raise lots of false alarms? | "After about a minute of tremor-like readings Kineon only shows a concern; it calls nobody. An alert needs a long, steady run (about 3–4 minutes of continuous tremor with a steady rhythm), or tremor that keeps coming back (3 separate bouts in 15 minutes with one rhythm), above the person's own usual level. Real tremor returns; a forced movement happens once. On the team's recordings no everyday activity raised an alert, and not matching their own recorded everyday movements. Then a person checks it, and that answer trains the next model." Give the measured false-alert rate once alerts have run |
| How is this like what a neurologist does? | "The doctor's history and bedside tasks are what we copy: notes and doses from the guardian, and a guided exam with the same tasks: rest, posture, movement, a 500 g weight and tapping. Wearables are good at frequency and amplitude; the interpretation stays with the doctor." |
| What about brushing teeth, or an auto-rickshaw ride? | "Those are exactly what fools wrist trackers; a 2025 study still found brushing, washing, stirring and typing in its false positives. We record 28 look-alikes on the Apple Watch, tag them so they can never count as tremor, and report each one's false-tremor rate for every model." Give the numbers from the look-alike table |
| Could fast vibration, like an electric toothbrush, fool the watch? | "The watch samples at 50 Hz, so vibration above 25 Hz could fold into the tremor band if it isn't filtered. We test it directly with an electric toothbrush and a vibrating phone." Only claim a result once the aliasing check is done |
| Who pays? | Open question for the team: clinic subscription, per report, or hospital licence. Do not improvise a number on stage. |

## Risks, licences and open questions

The two risks that can sink the pitch are the brushing demo failing live and a model claim we cannot back with numbers.

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Brushing still scores as tremor on stage | The core claim fails in front of judges | Rehearse 10+ times on the real watch; if it fails more than once, demo the rules with "Not sure" and use the backup video |
| ssl-wearables licence is academic only (Oxford Academic Use Licence) | Cannot ship it in a product, and a hackathon by a startup may not count as academic research | Ask the organisers or Oxford University Innovation (enquiries@innovation.ox.ac.uk); otherwise ship XGBoost or rules |
| Too few recordings, imitated tremor only | Results do not carry over to patients | Say so on stage; apply for the Levodopa Response Study data now, as Synapse access can take days |
| Model untested on our device | Good test numbers, poor live behaviour | Final test set is Apple Watch recordings from people held out of training |
| Judges ask about Apple's API | Looks like we missed the obvious | Use the prepared answer in the Q&A table; consider requesting the entitlement to compare |
| Demo-grade security (shared clinic key, open patient routes) | Health-track judges will probe it | Use only synthetic or team data; say that auth hardening is plan task C7 |
| PADS, Levodopa and ssl-wearables are noncommercial or research-only | Blocks a commercial product built on them | Track licences per data source; commercial use needs separate agreements |

**Open questions**

- [ ] Does the Levodopa Response Study have a tremor rating for each task? Check the data dictionary once access is granted.
- [ ] What units and gravity handling does ssl-wearables expect? Check its training code before fine-tuning.
- [ ] Does Apple's tremor API work without a clinical diagnosis for a demo, and how long does the entitlement take?
- [ ] Is pre-built code allowed on hack day? Plan task P0.1.
- [ ] Business model and price, before anyone is asked on stage.

## Sources

Pages opened for this doc, 1 Dec 2026, except the Levodopa Response Study and PADS links, which come from search results only. Repository facts come from the Kineon code on `main` (commit `a1487db`).

- [Apple: CMMovementDisorderManager](https://developer.apple.com/documentation/coremotion/cmmovementdisordermanager)
- [Apple: CMTremorResult](https://developer.apple.com/documentation/coremotion/cmtremorresult)
- [Powers et al., MM4PD, Sci Transl Med 2021 (Europe PMC record)](https://europepmc.org/article/MED/33536284)
- [STAT News: Rune Labs StrivePD FDA clearance, 13 June 2022](https://www.statnews.com/2022/06/13/apple-watch-parkinsons-rune-fda/) (paywalled after the opening)
- [Rodríguez-Martín and Pérez-López, Commercial symptom monitoring devices in Parkinson's disease, Front. Neurol. 2024](https://www.frontiersin.org/journals/neurology/articles/10.3389/fneur.2024.1470928/full) (device table and introduction read in full)
- [PD-Trends](https://pd-trends.com/)
- [The Better India: Lifespark WALK, 2 Jan 2026](https://thebetterindia.com/changemakers/mumbai-wearable-device-parkinsons-freezing-of-gait-10966026)
- [ssl-wearables README](https://github.com/OxWearables/ssl-wearables) · [hubconf.py](https://raw.githubusercontent.com/OxWearables/ssl-wearables/main/hubconf.py) · [project page](https://oxwearables.github.io/ssl-wearables) · [licence](https://github.com/OxWearables/ssl-wearables/blob/main/LICENSE.md)
- [Yuan et al., Self-supervised learning for human activity recognition using 700,000 person-days of wearable data](https://arxiv.org/html/2206.02909v3)
- [Michael J. Fox Foundation: Levodopa Response Study](https://www.michaeljfox.org/news/levodopa-response-study) · [dataset paper, Sci Data 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC7865022/)
- [PADS v1.0.0, PhysioNet](https://physionet.org/content/parkinsons-disease-smartwatch/1.0.0/)
- [ILF: Digital Personal Data Protection Rules, 2025 notified](https://www.ilflaw.com/publications/digital-personal-data-protection-rules-2025-notified/) (law-firm summary; the official PIB page refused automated access)
- [Apple App Review Guidelines, 5.1.3 Health and Health Research](https://developer.apple.com/app-store/review/guidelines/)
- [FDA: Predetermined Change Control Plan guidance for AI-enabled devices, Federal Register, 4 Dec 2024](https://www.govinfo.gov/content/pkg/FR-2024-12-04/html/2024-28361.htm)
- [XGBoost Python API (training continuation, `xgb_model`)](https://xgboost.readthedocs.io/en/stable/python/python_api.html)
