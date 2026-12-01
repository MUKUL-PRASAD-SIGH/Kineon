# Kineon: Model Choice, Moats and Competitive Position

1 Dec 2026 · Mukund Gaur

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

**Not a moat, so do not pitch it as one**

- Signed reports, refusal to guess, Android support and the dashboard: all are open techniques that any team can rebuild.
- The model architecture: XGBoost and ssl-wearables are public. Only our data and test results are ours.
- Hindi and Kannada text: machine-written today, and easy to copy.

## Presentation

Lead with the refusal: "Every wrist tracker scores something. Kineon is the one that says when it doesn't know." Then prove it live, and back every claim with the status in the table above.

**Say this**

1. The problem: wrist trackers misread everyday movement, and a 2024 review names false positives and missing validation as why doctors don't adopt them.
2. The refusal: bad or ambiguous data returns "Not enough data" with a reason, never a zero, on every screen.
3. The demo: a real Apple Watch on a wrist, a score with its confidence band, then brushing. Kineon refuses; a naive tracker beside it calls it tremor. Only show this once it passes rehearsal.
4. The doctor: 14-day history against the patient's own baseline (the illustrative demo patient, labelled as such), then a signed PDF; a tampered copy fails verification.
5. The model: "We tested three approaches head to head on our own watch recordings and shipped the one with the fewest false alarms." Show the real numbers.
6. Reach: works on any Apple Watch without Apple's approval, and on Android phones, with reports in Hindi and Kannada.
7. The moat: labelled data from Indian daily life that grows with every doctor review.

**Do not say**

- "Diagnoses Parkinson's" or "detects Parkinson's". It tracks tremor; the doctor decides.
- "State of the art" or "clinically validated", unless a published test backs it. Say "best of three on our test set" instead.
- "Better than Apple". Apple's system was validated on 343 patients; ours was not.
- "First in India", unless checked further. Our search found no Indian smartwatch tremor tracker, which is not proof.
- That Hindi or Kannada text is reviewed, or that the Android app runs on phones, until both are done.

**Likely questions**

| Question | Answer |
| --- | --- |
| Why not just use Apple's Movement Disorder API? | It needs Apple's approval, is limited to diagnosed patients, runs only on Apple Watch, and its documented band is resting tremor at 3–7 Hz. Kineon reads the raw signal, covers 3–12 Hz, refuses when unsure, and runs on Android too. If Apple grants the entitlement, we can show both side by side. |
| How accurate is it? | Give the head-to-head numbers on held-out people: false-tremor rate on brushing and writing, tremor recall, "Not sure" rate. Say plainly that the tremor was imitated by the team, not recorded from patients. |
| What data did you train on? | Our own Apple Watch recordings, labelled by activity; public data if access was granted. Name each source. |
| Is this a medical device? | Not yet. It is a tracking tool for doctors; clearance (CDSCO in India) is a later step. |
| What stops a big company copying you? | The features can be copied. The labelled Indian daily-life data, the validation and the clinic relationships cannot, and they grow with use. |
| What if the watch is loose or the patient is walking? | The quality checks refuse the window and say why. |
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

Pages opened for this doc, 1 Dec 2026, except the last two, which come from search results only. Repository facts come from the Kineon code on `main` (commit `a1487db`).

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
