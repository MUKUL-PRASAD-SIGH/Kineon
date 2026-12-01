# Laptop C: extra recordings and the alert demo

These are the recordings and checks added after Laptop A's guide was written. They use **Laptop A's setup**: the backend in capture mode, the labeller page, the iPhone and the Apple Watch. Do them on Laptop A, or on another laptop set up the same way.

Who: Person A, or a third person (Person C) working with Person A. Read [`labeling.md`](labeling.md) and [`false-positives.md`](false-positives.md) first.

## How Laptop C depends on the other laptops

| Step | Needs first | Gives to |
| --- | --- | --- |
| C1 Get the new labeller | Laptop A's **Checkpoint 1** (A1–A11: the watch saves readings to the laptop) | — |
| C2–C4 Varied tremor, conditions, look-alikes | C1 | Laptop A's training set at **A21**: record these before A builds it, so they go to Laptop B in the same 3 files |
| C5 Personal movement baselines | C1 and the participant's everyday activities recorded (A16 or C4) | The backend: each person's profile |
| C6 Alert demo | Laptop A's backend running (capture mode or normal) and the guardian page | The team: rehearsed alert story |
| C7 Re-build and hand over | C2–C4 recorded | Laptop B (Checkpoint 2) |

⏸ **WAIT** for Laptop A's Checkpoint 1 before C1. 📤 **HAND OVER** to Laptop B happens once, at A24 or C7, with everything recorded so far.

---

## C1. Get the new labeller

The new fields need the latest code. On the laptop running the backend, in Git Bash:

```bash
cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon"
git switch main
git pull
cd backend && uv sync && cd ..
```

Restart Terminal 1 (backend, Laptop A step A9) and Terminal 2 (labeller, step A11), then reload <http://localhost:5173/capture>. You should now see a **Recording conditions** box (Wrist, Dominant hand, Strap, Tremor style) and a **Look-alikes** section.

If `git pull` says you have local changes, stop and ask before going further.

## C2. Set the recording conditions every session

At the start of each session, in **Recording conditions**:

| Field | Set it to |
| --- | --- |
| Wrist | Left or Right: the wrist wearing the watch |
| Dominant hand | Yes if that's the hand the person writes with |
| Strap | Snug, or Loose for session `s3` |

They're saved with every label, so the notebook can report results by condition, for example "a loose strap causes more false tremor".

## C3. Record varied tremor imitations

One way of shaking teaches the model one person's imitation. Record each of these for **60 seconds**, using the five steps from A16 (Between, settle, button, 60 s, Between).

| Tremor style (set first) | Then press | What to do |
| --- | --- | --- |
| Slow, fine | **Tremor (imitated)** | Forearm resting; a small, even shake about 4 times a second |
| Slow, large | **Tremor (imitated)** | Same speed, wider movement |
| Fast, fine | **Postural, bottle** | Bottle held out; a small shake about 8 times a second |
| Fast, large | **Postural, bottle** | Same speed, wider |
| During movement | **Tremor (imitated)** | Keep shaking while slowly pouring water from a bottle into a cup, or moving the finger to the nose |

Tips:

- Count "one-and-two-and" in your head to keep the speed steady. Don't speed up or slow down on purpose.
- "During movement" is the hardest case for the model and the one Kineon had none of; don't skip it.
- If the imitation goes wrong, press **Mark unsure**.

## C4. Record look-alikes

Everyday movements that wrist trackers mistake for tremor. Use the **Look-alikes** buttons at the bottom of the labeller, with the same five steps, 60 seconds each. The panel then says "(look-alike, not tremor)". They're always saved as not tremor; the backend refuses anything else.

If time is short, start with these ten:

1. Electric toothbrush
2. Washing hands
3. Washing dishes
4. Eating with the hand
5. Chopping vegetables or Rolling rotis
6. Phone gaming
7. Clapping
8. Talking with gestures
9. Auto-rickshaw ride or Two-wheeler, pillion (**passenger only**, never while driving)
10. Tapping the watch

Rules:

- Turn on **Do Not Disturb** on the watch while recording, so notification taps don't add vibration.
- If the participant shows a real tremor during a look-alike (caffeine, cold, stress), press **Mark unsure**. A real tremor must never be saved as a look-alike.
- **Once, on one watch, do the aliasing check** from [`false-positives.md`](false-positives.md#recording-plan-for-look-alikes): a switched-on electric toothbrush held still, and a continuously vibrating phone, 60 s each.

## C5. File each person's personal movement baseline

The backend can learn each person's own way of brushing, writing, stirring and so on. A later tremor-like window that matches their own movement is then not counted as tremor. This is the person's **personal movement baseline**.

**Safety:**

- Rest is never filed; for someone with rest tremor, their "normal rest" would be the tremor.
- A perfectly steady rhythm is never explained away, even if it matches.
- Record the activities **under normal conditions, while someone watches**: no imitated tremor, no caffeine just before.

**Steps:**

1. Make sure the participant has at least 3 windows (30 s) of each everyday activity from A16 or C4.
2. Decide which patient ID this baseline is for. For the team, use their app ID, such as `capture-rig` for test runs.
3. Get a sign-in token for that patient. Calibration is now protected: only the patient or a linked guardian may file it. Make a patient account once (the dashboard's `/account` page does the same), then copy the `token` from the answer:

   ```bash
   curl -s -X POST localhost:8000/v2/auth/register -H "Content-Type: application/json"      -d '{"email":"rig@example.com","password":"choose-8-chars","role":"patient","patient_id":"capture-rig"}'
   # next time: curl -s -X POST localhost:8000/v2/auth/login -H "Content-Type: application/json" -d '{"email":"rig@example.com","password":"choose-8-chars"}'
   ```
4. In Git Bash, with the backend running:

   ```bash
   cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon/backend"
   PYTHONPATH=. uv run python ../scripts/calibrate_from_capture.py data/capture --participant p01 --patient-id capture-rig --token <token> --server http://localhost:8000
   ```

   You should see `filed N windows` and `ready: ['brushing', 'writing', ...]`: activities with 3 or more windows are now used.
5. Check: `curl -H "Authorization: Bearer <token>" localhost:8000/v2/patients/capture-rig/calibration`.
6. To start over: `curl -X DELETE -H "Authorization: Bearer <token>" localhost:8000/v2/patients/capture-rig/calibration`.

## C6. Rehearse the alert story

Shows the history-aware detection and the guardian loop: a single tremor-like window never alerts; sustained tremor does, and the guardian's answer reaches the doctor.

1. Laptop browser, a second tab: <http://localhost:5173/guardian>. Enter the patient ID the phone uses (for example `capture-rig`).
2. Watch: **Start live**.
3. Brush teeth for 20 seconds. The guardian page should **not** alert: one or two tremor-like windows are not an episode.
4. Imitate a steady tremor for about 40 seconds. Within a few windows the page shows **"Tremor-like movement is going on right now"** and an alert card.
5. Answer it as the guardian would after a call:
   - **It was tremor**, or
   - **False positive**, choose what it really was and write a note ("was brushing with the electric brush"), or
   - **Not sure**.

   Add a medication note if relevant ("evening dose 2 hours late").
6. Open the doctor dashboard (<http://localhost:5173>), the same patient, and check **Alert log**: the answer, cause and notes are there.

The alert level is shown on the guardian page: score 20, or the person's usual score + 15 once they have 20 or more earlier readings. These numbers are first guesses; see [`clinical-methods-and-pivot.md`](clinical-methods-and-pivot.md).

## C7. Re-build the training set and hand over

If you recorded C2–C4 after Laptop A's A21, build the training set again, the same way as A21:

```bash
cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon/backend"
PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture --out data/training
```

Check, in addition to A22:

- [ ] `look_alikes` in `manifest.json` lists what you recorded, for example `other:auto_rickshaw`.
- [ ] `sample_rate_hz` has a median near 50 and few windows `under_45hz`.
- [ ] `windows.csv` has the `variant`, `wrist`, `strap` columns filled for the new recordings.

📤 **HAND OVER to Laptop B**, exactly as A24: the three files on the encrypted USB drive or private team drive.
