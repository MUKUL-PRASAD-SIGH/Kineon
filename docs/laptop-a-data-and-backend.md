# Laptop A: recording data and running the backend

You are **Person A**. You own the Apple Watch recordings and the Kineon backend that saves them, and at the end you put the trained model into the backend. **Person B** (Laptop B) trains and compares the models in Colab: their steps are in [`laptop-b-training.md`](laptop-b-training.md).

Do the steps in order. Each step says which device to use and what you should see. A ⏸ **WAIT** line means you need something from Person B before going on, and a 📤 **HAND OVER** line means Person B is waiting for something from you.

Background: [`Model_Training.md`](../Model_Training.md) explains the pipeline, [`labeling.md`](labeling.md) what each label means.

**Nothing in this guide has changed since you started.** Extra recordings added later (varied tremor styles, recording conditions, look-alikes, personal baselines and the alert demo) are in [`laptop-c-extra-recordings.md`](laptop-c-extra-recordings.md). Do them after your Checkpoint 1, on this laptop.

## How the two laptops depend on each other

| Phase | Laptop A (you) | Laptop B | Gate before the next phase |
| --- | --- | --- | --- |
| 1. Get ready | Set up the laptop, connect iPhone and watch, record a 30 s test (A1–A13) | Set up, dry run with fake data through Colab (B1–B10) | **Checkpoint 1:** you can save watch readings, *and* B has run Colab end to end on fake data. Tell each other in the team chat |
| 2. Record | Record the participants (A14–A20) | Reviews the notebook and the licence question; waits | **Checkpoint 2:** you build the training set, check it, and hand over 3 files (A21–A24) |
| 3. Train | Back up, keep the backend ready (A25) | Trains in Colab, picks the winner, checks it loads, hands back 2 files (B11–B18) | **Checkpoint 3:** you receive the model's `.onnx` and `.meta.json` |
| 4. Deploy | Load the model, test it on the wrist, rehearse (A26–A30) | Helps check the results | Done |

Neither laptop waits for the other in Phase 1: start now. The only hard dependencies are your 3 data files going to B, and B's 2 model files coming back to you.

**Rule for both laptops:** files under `backend/data/` (recordings, training set, models) are health data. They never go into Git, WhatsApp or email. Move them on an encrypted USB drive or a private, access-controlled shared drive the team controls.

---

## Phase 1. Get ready

### A0. Gather devices and things

| Device | What it does | Must have |
| --- | --- | --- |
| Laptop A (Windows 11) | Runs the backend (saves readings) and the labeller page | Charger, internet for setup |
| iPhone 17 | Relays readings from the watch to your laptop | Kineon (TremorTrack) installed, charger |
| Apple Watch SE 3 | Records wrist motion | Kineon watch app installed, paired with the iPhone, charged above 60% |
| A Wi-Fi hotspot | Puts the laptop and iPhone on one private network | The iPhone's Personal Hotspot works |

**Check the app opens.** An iPhone app installed from Xcode with a free Apple ID stops opening after 7 days. The day before recording, open Kineon on the iPhone and the watch. If it won't open, the teammate with the Mac reinstalls it from Xcode.

Props for the activities:

- [ ] Toothbrush (manual), and an electric one if you have it
- [ ] Pen, pencil, paper
- [ ] Cup with a spoon; pot or pressure cooker with a ladle
- [ ] Half-full water bottle
- [ ] A laptop or phone to type on
- [ ] Room to walk about 20 steps
- [ ] Printed consent forms (A12) and the session log (A13)

### A1. Open a terminal

This guide uses **Git Bash**, which comes with Git for Windows: press the Windows key, type `Git Bash`, press Enter. PowerShell versions are given where the syntax differs.

### A2. Check the tools

```bash
git --version
uv --version
node --version
```

You should see three version numbers. If one says "command not found", install it: [Git](https://git-scm.com/download/win), [uv](https://docs.astral.sh/uv/getting-started/installation/), [Node.js LTS](https://nodejs.org).

### A3. Get the latest code

```bash
cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon"
git switch main
git pull
```

You should see `Already up to date.` or a list of updated files. The training pipeline is on `main` (it was merged from `training-pipeline`). Person B uses the same branch.

### A4. Install and test the backend

```bash
cd backend
uv sync
uv run pytest -q
```

`uv sync` takes a minute the first time. The tests should end with `135 passed` (or more).

### A5. Install the dashboard

```bash
cd ../dashboard
npm install
cd ..
```

### A6. Set the laptop clock to automatic

Readings are labelled by *when they were recorded*, so your laptop's clock must match the iPhone's within a second or two.

*Windows Settings → Time & language → Date & time*: turn on **Set time automatically**, then press **Sync now**. On the iPhone, *Settings → General → Date & Time → Set Automatically* should already be on.

### A7. Start the hotspot and join it

1. **iPhone:** *Settings → Personal Hotspot → Allow Others to Join*: on. Note the password.
2. **Laptop:** connect to that Wi-Fi network.
3. **Laptop:** *Windows Settings → Network & internet → Wi-Fi → (the network) → Network profile type: **Private network***. Windows blocks incoming connections on "Public" networks, which would stop the iPhone reaching the laptop.

Don't use public Wi-Fi: the backend has no login.

### A8. Find your laptop's address

```bash
ipconfig
```

Under **Wireless LAN adapter Wi-Fi**, read **IPv4 Address**. On an iPhone hotspot it looks like `172.20.10.2`. This guide calls it `<laptop IP>`.

### A9. Start the backend in capture mode (Terminal 1)

```bash
cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon/backend"
KINEON_CAPTURE_DIR=data/capture KINEON_DB=data/capture.db uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

PowerShell (use a fresh window, because these settings stay in that window):

```powershell
cd "C:\Users\Mukul Prasad\Desktop\PROJECTS\Kineon\backend"
$env:KINEON_CAPTURE_DIR = "data/capture"; $env:KINEON_DB = "data/capture.db"
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

You should see `Uvicorn running on http://0.0.0.0:8000`. **Keep this window open while recording.** `capture.db` keeps practice readings separate from real patient history.

**Firewall:** the first time, Windows asks about Python. Tick **Private networks** and press **Allow access**. If you missed it, run once in PowerShell **as administrator**:

```powershell
New-NetFirewallRule -DisplayName "Kineon backend 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

### A10. Connect the iPhone

1. **iPhone, Safari:** open `http://<laptop IP>:8000/docs`. You should see **TremorTrack+ API**.
2. **iPhone, Kineon → Account:**
   - **Server:** `http://<laptop IP>:8000`, then tap **Test connection**. It should succeed.
   - **Patient ID:** `capture-rig`. Use it all day, for every participant; the labeller tracks who is who.
3. **iPhone:** *Settings → Display & Brightness → Auto-Lock → Never* (set it back afterwards). Keep it plugged in, Kineon open on screen, and within a few metres of the watch.

### A11. Start the labeller (Terminal 2) and test with the watch

1. Open a second Git Bash:

   ```bash
   cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon/dashboard"
   npm run dev
   ```

   You should see `Local: http://localhost:5173/`. Keep this window open too.
2. **Laptop browser:** open <http://localhost:5173/capture>. Fill in **Patient id in the app** `capture-rig`, **Participant code** `p00`, **Session** `test`.
3. **Watch, Kineon:** make sure **All day** is **off** (all-day readings arrive minutes late and would mix in), and that there's no "Simulated signal" label.
4. **Labeller:** press **Between activities**.
5. **Watch:** tap **Start live**. It says *First reading in about 10 seconds*.
6. Wait 30 seconds. The labeller should show **2–3 windows saved**, and Terminal 1 shows `POST /v1/windows HTTP/1.1" 200`.
7. **Watch:** tap **Stop live**.

✅ **Checkpoint 1, your half:** watch readings reach your laptop. Post "Laptop A ready" in the team chat.

The test used code `p00` and the label "Between activities", so it is dropped from training automatically.

| Problem | Fix |
| --- | --- |
| Safari can't open `/docs` | Same Wi-Fi on both? Network Private (A7)? Firewall (A9)? Address includes `:8000`? |
| **Test connection** fails but Safari works | Server field: `http://` at the start, no spaces, `:8000` at the end |
| Labeller says "Capture mode is off" | Terminal 1 was started without `KINEON_CAPTURE_DIR`. Ctrl+C and redo A9 |
| Count stays at 0 | Watch **Start live** on? Kineon open on the iPhone? iPhone *Account → Uploads → Waiting to upload*: press **Send now** |
| Watch says "Finish setup on your iPhone" | Open Kineon on the iPhone and finish sign-in |
| Watch says "Keep the app open" | Keep the Kineon watch screen showing; tap it if it dims |

### A12. Prepare consent and codes

Do this while Person B does their dry run.

1. Everyone who records reads [`labeling.md`](labeling.md). Agree any changes now, never in the middle of a recording day.
2. Each participant signs a short form before recording. It says:
   - what is recorded (wrist motion during everyday activities and imitated tremor);
   - what it is for (training and testing Kineon's tremor model);
   - who sees it (the team, and Google Colab during training);
   - that it is stored under a code, not a name;
   - that they can withdraw any time, and their data leaves the next training set;
   - signature and date.

   This is team practice, not legal advice. Real patients need a proper consent process and ethics approval.
3. Give each person a code: `p01`, `p02`, … Keep *name ↔ code* in one private list, not in chat and not in the repo.

### A13. Make the session log

A sheet with these columns, open while recording:

| Date | Participant | Session | Label | Start time | Wrist | Strap | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |

⏸ **WAIT** for Person B's "Laptop B ready" (Checkpoint 1) before recording real people. If their dry run finds a problem in the pipeline, it's better to fix it before you spend hours recording.

---

## Phase 2. Record

### A14. Plan each person's sessions

| Session | Wrist | Strap | Props |
| --- | --- | --- | --- |
| `s1` | Usual watch wrist | Snug | Manual brush, pen, cup |
| `s2` | Other wrist | Snug | Electric brush, pencil, pot |
| `s3` | Usual watch wrist | Loose (one notch looser) | Any |

Mix up the activity order between sessions. **Target:** at least 4 people × 8 activities × 3 sessions. More people helps more than more minutes from the same people.

### A15. Start up for a recording day

Repeat A7 (hotspot), A9 (Terminal 1), A10 (iPhone) and A11 steps 1–3 (Terminal 2, labeller page, watch check). In the labeller, enter `capture-rig`, the participant's code and `s1`.

### A16. Record one activity (repeat for each)

Two people make it easy: the **participant** wears the watch, the **operator** presses the buttons.

1. **Watch:** **Start live** (once per session).
2. Operator presses **Between activities**.
3. Participant starts the activity and settles in for about 5 s.
4. Operator presses the activity's button. The timer starts.
5. Participant keeps going until the timer says **60s** and "done: press Between".
6. Operator presses **Between activities** and writes the line in the session log.

"Windows saved" should rise by about 6 per minute.

| Button | Participant does | Prop |
| --- | --- | --- |
| **Rest** | Sits, forearm on table or lap, hand still | — |
| **Tremor (imitated)** | Forearm resting, hand shaking steadily about 4–6 times a second, small and even | — |
| **Postural, bottle** | Holds the bottle out at shoulder height, fine steady shake | Bottle |
| **Brushing** | Brushes teeth normally | Toothbrush |
| **Writing** | Writes sentences | Paper, pen or pencil |
| **Stirring** | Stirs the cup, then the pot | Cup, pot |
| **Walking** | Normal pace, arms swinging | Space |
| **Waving** | Waves hello at different speeds | — |

**Typing** and **Other** (eating with the hand, rolling rotis, chopping) are welcome extras; for **Other**, write what it was in the log.

### A17. When something goes wrong

The participant sneezes, drops the bottle, or stops early: the operator presses **Mark unsure** at once, then **Between activities**, and redoes the activity. Press **Between activities** before any break or strap change.

### A18. Next session

Press **Between activities**, move the watch to the session's wrist and strap, change **Session** in the labeller (`s2`, `s3`), and repeat A16.

### A19. Next person

1. Press **Between activities**, wait about 20 seconds.
2. **iPhone:** *Account → Uploads → Waiting to upload* shows **0**. If not, press **Send now** and wait.
3. Move the watch to the next person, change **Participant code**, set **Session** back to `s1`, and repeat A16.

### A20. End each recording day

1. **Between activities**, then **Stop live** on the watch.
2. **iPhone:** *Waiting to upload* is 0.
3. Ctrl+C in Terminal 2, then Terminal 1.
4. **Back up** `Kineon\backend\data\capture\` (one `.ndjson` per day plus `labels.ndjson`) to the encrypted USB drive or private team drive.
5. iPhone Auto-Lock back on; hotspot off.

### A21. Build the training set

When enough people are recorded (at least 3 with tremor and non-tremor windows; aim for 4+):

```bash
cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon/backend"
PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture --out data/training
```

PowerShell: `$env:PYTHONPATH = "."` on its own line, then the same `uv run python ..\scripts\build_training_set.py data\capture --out data\training`.

**Adding PADS (recommended; what Laptop A did on 1 Dec):** imitated tremor turned out unreliable (the rules and a model both reject it as voluntary movement), so the tremor examples come from real patients in PADS, and the team's recordings provide the everyday look-alikes PADS lacks (brushing, stirring, waving, writing). Download PADS into `data/pads/` (open access, also `aws s3 sync --no-sign-request s3://physionet-open/parkinsons-disease-smartwatch/1.0.0/ data/pads/`), then:

```bash
PYTHONPATH=. uv run python ../scripts/import_pads.py data/pads --out data/capture_public --weak-tremor
mkdir -p data/capture_mix && cp data/capture/*.ndjson data/capture_public/*.ndjson data/capture_mix/   # labels.ndjson too
PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture_mix --out data/training
```

Leave the team's imitated tremor out of what you hand over (filter rows with `dataset == "team"` and `y == 1`). The importer trims each recording's start vibration, rebuilds gravity from the gyroscope and decimates to 50 Hz; why, and the results, are in `docs/pads-evaluation.md`.

You should see something like:

```
kept 540 of 610 windows from 4 participants (130 tremor); ssl array 540
dropped: {'label_none': 48, 'label_unknown_or_changed_during_window': 12, ...}
wrote data/training/windows.csv, windows_ssl.npz, manifest.json
```

### A22. Check it before handing over

- [ ] **No** `WARNING ... synthetic` line.
- [ ] At least **3 participants**, each with tremor *and* non-tremor windows. Look at `participants` in `data/training/manifest.json`, or open `windows.csv` in Excel and filter by participant and `y`.
- [ ] `label_none` is around 10–20% of lines (time between activities; expected).
- [ ] Quality drops (`quality_...`) are small. Large ones mean a loose strap.
- [ ] `label_unknown_or_changed_during_window` is small. Large means the laptop clock is off (A6).
- [ ] The test windows from `p00` are not in `participants`. If they are, they were recorded under a real label; tell Person B to ignore that participant.

### A23. Settle the Oxford licence question, together

The comparison always includes all three: the rules, XGBoost and Oxford's ssl-wearables model. The only open question is whether ssl-wearables may be **deployed** if it wins. It is under Oxford's Academic Use Licence, which covers academic, non-commercial research. Agree with Person B whether your use qualifies, or ask the hackathon organisers or Oxford University Innovation. If it isn't cleared and ssl-wearables wins, Person B hands over the runner-up instead.

### A24. Hand over the training set

📤 **HAND OVER to Person B** (Checkpoint 2): copy these three files from `Kineon\backend\data\training\` onto the encrypted USB drive or private team drive:

- `windows.csv`
- `windows_ssl.npz`
- `manifest.json`

Post in the team chat: the number of windows and participants from A21, and the licence answer from A23.

---

## Phase 3. While Person B trains

### A25. Keep the backend ready

- Keep the `data/capture` backup safe; it's the only copy of the raw recordings.
- Pull any code changes Person B has merged (`git pull`). **If they changed `backend/app/sense/features.py`, you must pull before loading their model,** or the backend will refuse it as a different feature version.
- If you have time, record more people. A second training run with more participants is the best way to improve the model.

⏸ **WAIT** for Person B's two model files (Checkpoint 3).

---

## Phase 4. Deploy and test

### A26. Receive the model

✅ **Done 1 Dec 2026:** `xgb-fv2-20261201-1421` (XGBoost) is in `backend/data/models/laptop-b/`. The notebook picked ssl-wearables, but on held-out team people it called brushing tremor 69%, stirring and writing 100%, waving 60%; XGBoost had 0% false tremor on every look-alike, so XGBoost is deployed. Its training set's `windows.csv` SHA-256 starts `0d81e481`, the fixed PADS conversion.

Person B gives you two files for the winning model, for example:

- `xgb-fv2-<time>.onnx` and `xgb-fv2-<time>.meta.json` if XGBoost won, or
- `ssl-harnet10-<time>.onnx` and `ssl-harnet10-<time>.meta.json` if ssl-wearables won

Copy both into `Kineon\backend\data\models\` (create the folder). Keep their names exactly; the backend finds the `.meta.json` next to the `.onnx`.

If the **rules** won the comparison, there are no files: keep running without a model.

### A27. Start the backend with the model

```bash
cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon/backend"
KINEON_MODEL=data/models/xgb-fv2-<time>.onnx uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Terminal 1 should print `model gate active: xgb-fv2-<time> (xgboost)` (or `(ssl)` for ssl-wearables). Use the winner's actual file name in the command.

### A28. Check it is live

In a second Git Bash:

```bash
curl localhost:8000/v2/model
```

You should see `"active":true`, the model name, two cutoffs, and `"synthetic_data":false`. If `active` is false, the `error` says why: usually a wrong path, or a feature-version mismatch (pull the latest code, A25).

### A29. Test it on the wrist

With the iPhone pointed at the laptop (A10) and **Start live** on the watch, keep the backend in capture mode as well (add `KINEON_CAPTURE_DIR=data/capture KINEON_DB=data/capture.db` to the A27 command) and label with a **new participant code**, so the test is on a person the model never saw.

- Watch each window's decision live: the labeller page shows a **Model decisions** table (model answer, tremor probability, the rules, what the app showed), and the iPhone's Summary shows a **Model check** card. Both update every few seconds.
- Brush teeth for 60 s: the watch and iPhone should show **Not enough data**, not a score. 1 Dec 2026, p03: 5 of 5 windows not tremor (the rules would have shown 94 and 86).
- Imitated tremor will usually **not** score: the model needs probability ≥ 0.995, and imitations peaked at 0.13. That is expected; use the replay in A30 to show tremor.

### A30. Rehearse for the demo

Do the brushing moment at least 10 times. If it fails more than once, demo with the rules (start the backend without `KINEON_MODEL`) and use the backup video.

**Show real tremor by replaying a PADS patient.** Set the iPhone's **Account → Patient ID** to `pads-replay` (never `capture-rig` or a real person's id), then:

```bash
PYTHONPATH=. uv run python ../scripts/replay_pads.py data/pads --patient pads-replay --with-healthy
```

It sends one window every 10 s, as the watch would: a healthy person at rest (refused), then Parkinson's patients 060 and 223 at rest (score 94–100 at 4–4.5 Hz). Watch the Model check card; pull down on Summary for the Tremor card and History. The 8 patient windows also open an episode alert, which a linked guardian sees (A31). Say on stage that it is a replayed recording of a real patient from PADS.

### A31. Build and test the guardian alerts on the iPhone (with the teammate's Mac)

The iPhone app has new screens: a **Tremor alerts** card on the Guardian home and a **Guardian alerts** section in the patient's Account tab. They were written on Windows and have **never been compiled**. This step needs the Mac and Xcode 26 or later, so do it with the teammate who has the Mac. It does not depend on the recordings or the model, so it can happen any time after the sign-in pull request (#24) is merged.

**On the Mac** (Terminal, from the `Kineon` folder):

1. Get the latest code: `git checkout main && git pull`.
2. Add the new Swift files to the Xcode project:

   ```bash
   cd ios
   xcodegen
   ```
3. Put back the shared schemes, which xcodegen deletes:

   ```bash
   git checkout -- TremorTrack.xcodeproj/xcshareddata
   ```
4. Run the shared package tests, including the contract check for the new models:

   ```bash
   cd TremorKit && swift test && cd ..
   ```

   Every test should pass. If `modelKeysMatchContract` fails, a model's keys differ from `contracts/openapi.json`. Say which model in the team chat.
5. Open `TremorTrack.xcodeproj`, pick the **TremorTrack** scheme and your iPhone, and build (⌘B). Fix any compile errors in `ServerSession.swift` and `ServerViews.swift`, then commit and push the fixes on a branch and open a pull request.
6. Install the app on the iPhone (⌘R). The watch app comes with it.

**Test the whole flow.** Use the laptop backend, started as in A9 or A27, with the iPhone pointed at it (A10).

7. **Patient creates a code:** sign in to the app as the Patient. Go to **Account → Guardian alerts → Create account**. The patient ID is filled in from Setup. Tap **Create invite code** and write the 8-character code down.
8. **Guardian links:** on the same iPhone, tap **Switch to Guardian**, or use a second phone. On the Guardian home, find **Tremor alerts** and create a guardian account. Enter the code and tap **Link patient**. Allow notifications when asked. The card should say **Nothing sustained right now**.
9. **Alert appears:** keep the Guardian home open. Run the PADS replay (A30) with `--patient` set to this patient's ID; an imitated tremor will not pass the model. Alerts now come in two stages: about 30 s in, the card shows **Watching** (concern, nobody called); an alert needs a long, steady run, so add `--repeat 3` to the replay (24 windows, about 4 minutes in real time). The alert should open after about 3 minutes. (Under the old rule the alert opened with 8 windows on 1 Dec 2026; the two-stage rule is tested in `tests/test_monitoring.py`, not yet with a real replay.) Within about 30 s, the card should show an open alert and the phone should show a **Kineon alert** notification.
10. **Guardian answers:** tap **I called them. Answer**. Pick **False positive**, choose a cause and add a note, then send. The alert moves to **Recently answered**. Check that the doctor sees it: open the dashboard's Alert log for that patient.

There is no server push. The team decided not to set up an Apple push key or Firebase, so alerts only appear while the guardian's app is open on the Guardian home. Keep it open during the demo.

Write the result in the team chat: which steps passed, and any that failed with a screenshot.

## Quick reference

| Task | Command (Git Bash, from `Kineon/backend`) |
| --- | --- |
| Backend in capture mode | `KINEON_CAPTURE_DIR=data/capture KINEON_DB=data/capture.db uv run uvicorn app.main:app --host 0.0.0.0 --port 8000` |
| Labeller | `cd ../dashboard && npm run dev`, then <http://localhost:5173/capture> |
| Build training set | `PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture --out data/training` |
| Backend with model | `KINEON_MODEL=data/models/<file>.onnx uv run uvicorn app.main:app --host 0.0.0.0 --port 8000` |
| Latest model decisions | `curl 'localhost:8000/v2/model/recent?patient_id=capture-rig'` |
| Replay a real patient | `PYTHONPATH=. uv run python ../scripts/replay_pads.py data/pads --patient pads-replay --with-healthy` |
| Which model is live | `curl localhost:8000/v2/model` |
| Laptop IP | `ipconfig` → Wireless LAN adapter Wi-Fi → IPv4 Address |
