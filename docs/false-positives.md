# False positives: what can look like tremor on an Apple Watch

1 Dec 2026. Research for the Kineon tremor model, and what the code does about each case.

A wrist tracker sees tremor as a steady, narrow rhythm between 3 and 12 Hz. Anything else that puts a rhythm or a vibration into that band can be mistaken for it. The published systems all still make some of these mistakes: the authors of a 2025 open-source algorithm write that "it may not be feasible to eliminate all false positives using gyroscope signals" ([Timmermans et al. 2025](https://europepmc.org/article/PMC/PMC12246068)). So Kineon plans for them instead of hoping they won't happen:

1. **Record them.** The labeller has 28 one-tap look-alike buttons.
2. **Keep them out of the tremor class.** Each is saved under a not-tremor label with a `detail` tag. The API refuses a tag on a tremor label, and the training-set builder drops any file line that tries.
3. **Measure them.** The Colab notebook reports, for each look-alike and each model, how often it was answered "Tremor".

No new labels were added: the tag rides on the existing not-tremor labels (mostly `other`).

## What the evidence says

| Source | Finding | How sure |
| --- | --- | --- |
| [Timmermans et al., npj Parkinson's Disease 2025](https://europepmc.org/article/PMC/PMC12246068) (open-source tremor algorithm, wrist gyroscope at 200 Hz, downsampled to 50 or 100 Hz) | In people without tremor, false positives "included brushing teeth, washing the hands or dishes, stirring in a cup of tea, nodding and typing". Specificity 0.97 overall, 0.99 in non-Parkinson's controls. Filtering out windows with non-tremor arm movement (gyroscope power at 0.5–3 Hz) gave "a 25% reduction in false positives" | Read in the open-access full text |
| [Powers et al., Sci Transl Med 2021](https://europepmc.org/article/MED/33536284) (Apple's MM4PD, Apple Watch) | 343 participants with Parkinson's; tremor matched clinician ratings at ρ = 0.80 | Abstract read; the full text is paywalled |
| Same paper, as summarised by search results | False positives in young healthy controls during manual teeth brushing (8%) and playing a musical instrument (2%); a loose watch band also caused false tremor readings | **Not checked against the paper.** Do not quote these numbers until someone reads the full text |
| [Donié et al., Sci Rep 2025](https://europepmc.org/article/PMC/PMC12126584) (Parkinson's patients, GENEActiv at 50 Hz, MJFF Levodopa study tasks) | Tremor false positives were over-represented during fine-motor tasks: drawing, nuts-and-bolts assembly, drinking, organising papers | Read via a summary of the open-access text; counts not quoted here |
| [San-Segundo et al., Sensors 2020](https://europepmc.org/article/PMC/PMC7602495) (tremor in the wild, wrist accelerometers) | "It is difficult to distinguish PD symptoms, such as tremor, from normal activities of daily living"; normal movement energy mostly 0–3 Hz, tremor 3–9 Hz | Read in the open-access full text |
| [Tremor review, Am Fam Physician 2003](https://www.aafp.org/afp/2003/1015/p1545.html) | Rest tremor 3–6 Hz; postural 4–12 Hz; essential tremor 4–12 Hz; Parkinson's 4–6 Hz. Enhanced physiologic tremor comes from thyrotoxicosis, low blood sugar, drugs such as caffeine, lithium and beta-agonists, and alcohol or benzodiazepine withdrawal | Read |
| [Apple WWDC23, What's new in Core Motion](https://developer.apple.com/videos/play/wwdc2023/10179/) | `CMBatchedSensorManager` gives an 800 Hz accelerometer and 200 Hz device motion, one batch per second, on Apple Watch Series 8 and Ultra, and needs an active HealthKit workout session | Read |
| Vehicle studies, from search results only: two-wheeler ([SAE 2013-01-2859](https://saemobilus.sae.org/content/2013-01-2859)), auto-rickshaw ([SAE 2018-28-0089](https://saemobilus.sae.org/papers/optimization-study-occupant-comfort-a-three-wheeled-indian-auto-rickshaw-ride-low-frequency-vibrations-2018-28-0089)) | Two-wheeler suspension responses at 3.5–5.5 Hz; an auto-rickshaw at 50 km/h has vibration modes near 10 Hz and 25 Hz besides a 0.5 Hz sway. Both sit inside or near the tremor band | Search summaries, not opened |
| Toothbrush makers and reviews, from search results only | Sonic electric toothbrushes vibrate at roughly 200–400 Hz (sources disagree on how they count a "stroke"); oscillating-rotating ones are slower | Search summaries, not opened |
| Shivering patents, from search results only | Shivering measured by accelerometer at about 6.75 Hz or 9.5 Hz | Weak: single patents |

**What this means:** brushing teeth is the look-alike every source agrees on, and it is also the one Kineon already fails on today (a steady 4 Hz brushing motion scores 69.2 as resting tremor). Washing, stirring, typing and fine-motor tasks come next. Vehicles and electric devices aren't well studied for wrist tremor trackers, so Kineon has to measure them itself.

## Risks specific to the Apple Watch

| Risk | Why it matters | What Kineon does | Status |
| --- | --- | --- | --- |
| **Aliasing.** The watch is read at 50 Hz, so the highest frequency it can represent is 25 Hz. A vibration above 25 Hz that reaches the sample stream folds back to a lower frequency | Kineon's own arithmetic, not a measurement: a 260 Hz sonic toothbrush would fold to \|260 − 5 × 50\| = 10 Hz, inside the tremor band, *if* it isn't filtered out before sampling. Apple doesn't document how Core Motion filters the sensor. The same applies to vehicle engines (20–100 Hz), phone vibration motors and the watch's own haptics | Look-alike buttons for the electric toothbrush, phone vibrating, mixer, hair dryer and rides, plus an aliasing test (below) | ⬜ **Untested.** The most important Apple Watch question |
| **High-rate sensor available on some watches.** 800 Hz accelerometer during a workout session (Series 8 and Ultra) | At 800 Hz, vibration above 25 Hz is visible as itself, so a window with strong 25–400 Hz energy could be refused as "vibration" instead of risking a fold-back | Not used yet. Whether the Apple Watch SE 3 supports it is unknown: check `CMBatchedSensorManager.isAccelerometerSupported` on the device | ⬜ Plan item |
| **Sample rate drops** when Core Motion falls behind | Fewer samples per second shift what the spectrum can see | The watch measures the real rate from timestamps and drops windows with gaps over 0.5 s; the training-set builder reports the min, median and number of windows under 45 Hz; the backend refuses anything under 25 Hz | ✅ Built |
| **Loose strap** | The watch rattles and slides on the wrist | Session `s3` is recorded loose on purpose; the quality gate refuses strong high-frequency noise | 🟡 Partly |
| **The watch's own haptics** (notifications tap the wrist) | A haptic burst is a vibration on the sensor itself | Turn on Do Not Disturb on the watch during recording and live sessions | ⬜ Add to the app later; for now, a recording rule |
| **All-day recording** | No gyroscope, and windows arrive minutes late | Switched off during recording; labels matched by recording time | ✅ Built |
| **Which arm** | Look-alikes are more frequent on the dominant hand; tremor is measured on the most affected arm | Session `s2` records the other wrist | ✅ In the plan |

## Everything that can look like tremor

Grouped by where the rhythm comes from. "Record as" is the label and look-alike tag to use in the labeller; every one is **not tremor**. "Handled today" says which layer of Kineon deals with it now:

- **Q**: the quality gate refuses the window;
- **R**: the rules may withhold it as voluntary movement (when its rhythm is broad or wandering);
- **M**: the trained model must learn it;
- **–**: nothing yet.

### Rhythmic hand work (the biggest group)

| Look-alike | Why it can look like tremor | Record as | Handled today |
| --- | --- | --- | --- |
| Brushing teeth (manual) | Steady 3–5 Hz strokes; in every study | `brushing` | **Fails today** (scores 69.2); M |
| Washing hands | Rubbing rhythm; in Timmermans 2025 | `other:washing_hands` | R or M |
| Washing dishes | Scrubbing rhythm; in Timmermans 2025 | `other:washing_dishes` | R or M |
| Washing clothes by hand | Scrubbing and wringing | `other:washing_clothes` | M |
| Stirring | Circular rhythm; in Timmermans 2025 | `stirring` | R or M |
| Typing | Rapid small taps; in Timmermans 2025 | `typing` | M |
| Writing, drawing | Fine-motor strokes; in Donié 2025 | `writing` | M |
| Chopping vegetables | Steady 2–5 Hz cutting | `other:chopping` | M |
| Kneading dough, rolling rotis | Rhythmic pressing and rolling | `other:kneading_dough`, `other:rolling_roti` | M |
| Grinding (sil-batta, mortar) | Rhythmic back-and-forth | `other:grinding` | M |
| Eating with the hand | Repeated lift-to-mouth plus small movements | `other:eating_with_hand` | R or M |
| Combing hair, shaving, make-up | Short rhythmic strokes near the head | `other:combing_hair`, `other:shaving_makeup` | M |
| Knitting, sewing | Fine repetitive finger and wrist movement | `other:knitting_sewing` | M |
| Scratching | Fast short strokes | `other:scratching` | M |
| Wiping, sweeping | Broad rhythmic strokes | `other:wiping_sweeping` | R or M |
| Playing an instrument (tabla, guitar, …) | Rhythm by design; reported for MM4PD | `other:instrument` | M |
| Phone gaming | Repeated taps and swipes | `other:phone_gaming` | M |
| Clapping, waving | Strong rhythm at 2–5 Hz | `other:clapping`, `waving` | R or M |
| Tapping the watch screen | Taps on the sensor itself | `other:tapping_watch` | Q or M |
| Talking with gestures, nodding | Nodding is in Timmermans 2025; gestures add arm rhythm | `other:talking_gestures` | M |

### Vibration from outside the body

| Look-alike | Why it can look like tremor | Record as | Handled today |
| --- | --- | --- | --- |
| Auto-rickshaw ride | Sway near 0.5 Hz plus road vibration near 10 and 25 Hz (search summary) | `other:auto_rickshaw` | – (untested) |
| Two-wheeler, pillion | Suspension responses 3.5–5.5 Hz (search summary) | `other:two_wheeler` | – (untested) |
| Bus, car (passenger), train or metro | Road and engine vibration across 0.5–80 Hz | `other:bus`, `other:car_passenger`, `other:train_metro` | – (untested) |
| Electric toothbrush | 200–400 Hz; may alias into the tremor band | `brushing:electric_toothbrush` | – (untested) |
| Phone vibrating in the hand | Vibration motor; may alias | `other:phone_vibrating` | – (untested) |
| Mixer-grinder, hair dryer, massager, power tools | Motor vibration through the hand | `other:mixer_grinder`, `other:hair_dryer` | – (untested) |

**Safety:** record rides as a **passenger only**. Never record, or look at the labeller, while driving or riding a two-wheeler.

### The body itself

| Case | What it is | What to do |
| --- | --- | --- |
| Physiological tremor | Everyone has a tiny 6–12 Hz tremor. It is real tremor, just very small | Nothing: its amplitude gives a near-zero score. Don't record it as anything |
| Enhanced physiological tremor | Visible tremor from caffeine, stress, low blood sugar, thyroid disease, some drugs, or alcohol withdrawal | It **is** tremor, so it must not be recorded as a look-alike either. If a participant has it, press **Mark unsure** for that activity |
| Shivering from cold | Involuntary rhythmic contraction, around 6–10 Hz (weak evidence) | Don't record in a cold room. If it happens, **Mark unsure** |
| Resting after exercise | Tired muscles can twitch or shake | `rest:after_exercise`. If the shake is visible, **Mark unsure** instead |
| Dyskinesia (Parkinson's patients on medication) | Irregular writhing movement, not a steady rhythm | Only with real patients and a clinician; not part of team recordings |
| Walking and running arm swing | Gait harmonics fall in 3–12 Hz | `walking`; the rules already withhold strong gait (R) |

The rule for anything in this table: if you aren't sure whether it's tremor or not, press **Mark unsure**. It's dropped from training, which is safer than putting it on either side.

### The data pipeline

| Case | Risk | Status |
| --- | --- | --- |
| A window recorded across a label change | Half brushing, half tremor | ✅ Dropped by the builder |
| Windows arriving late | Labelled with the wrong activity | ✅ Labels matched by recording time |
| Laptop clock out of step with the iPhone | Labels shifted in time | 🟡 Laptop clock must be automatic (guide step A6) |
| Simulated signal | Fake watch data in a recording | ✅ The watch shows "Simulated signal"; synthetic files are flagged |

## How Kineon defends against false positives

Each layer catches some, and the model is trained on what is left:

1. **Quality gate** (`score.py`): refuses flat, clipped, noisy, too-short and too-slow windows.
2. **Rules** (`score.py`): withhold broad or wandering rhythms and strong gait as `voluntary_movement`.
3. **Model** (`model_gate.py`): trained with every look-alike as not tremor, and allowed to answer "Not sure" instead of guessing.
4. **Look-alike report** (notebook): false tremor per look-alike, per model. The target is the same as for the main activities: at most 5% of each look-alike's windows answered "Tremor".
5. **Personal baseline**: a one-off spike is compared with the patient's own history.

Not covered yet: aliasing from high-frequency vibration, a dedicated vehicle detector, and the watch's own haptics.

## Recording plan for look-alikes

After the eight main activities, each participant records look-alikes with the labeller's **Look-alikes** buttons: 60 seconds each, the same way as any activity. If time is short, start with the ten most likely:

1. Brushing with an electric toothbrush
2. Washing hands
3. Washing dishes
4. Eating with the hand
5. Chopping or rolling rotis
6. Phone gaming or typing on a phone
7. Clapping
8. Talking with gestures
9. An auto-rickshaw or two-wheeler ride, as a passenger
10. Tapping the watch screen

**Aliasing check** (once, on one watch). This shows whether high-frequency vibration reaches the tremor band:

1. Hold a switched-on electric toothbrush in the watch hand, not brushing, for 60 s: press **Electric toothbrush**.
2. Hold a phone set to vibrate continuously (a ringing alarm) for 60 s: press **Phone vibrating in hand**.
3. Build the training set and open `windows.csv`. For those windows, look at `dominant_hz` and `tremor_rms_g`. A strong, steady peak between 3 and 12 Hz means vibration is folding into the tremor band, and a vibration detector (high-rate sensor or a new feature) becomes a priority.

## Open questions

- [ ] Does high-frequency vibration alias into 3–12 Hz on the Apple Watch SE 3? (Aliasing check above)
- [ ] Does the SE 3 support `CMBatchedSensorManager`'s 800 Hz accelerometer? Check `isAccelerometerSupported` on the device
- [ ] What are MM4PD's false-positive rates for brushing and instruments in the full paper?
- [ ] Should the watch app turn on a no-haptics mode during live sessions?
- [ ] Which look-alikes still fool the winning model after the first real training run?
