# Recording and training, step by step

This guide walks you from an empty laptop to a trained tremor model running in the backend, one small step at a time. Each step says what to do, which device to do it on, and what you should see. If you don't see it, check the problem table at the end of that part before moving on.

Written for a Windows 11 laptop, an iPhone 17 and an Apple Watch SE 3, the setup that ran the app on 1 Dec 2026. The background is in [`Model_Training.md`](../Model_Training.md), and what each label means is in [`labeling.md`](labeling.md).

**The route:**

| Part | What | Where | Time |
| --- | --- | --- | --- |
| 0 | Gather devices and things | Anywhere | 15 min |
| 1 | One-time laptop setup | Laptop | 15 min |
| 2 | Dry run with fake data, all the way to Colab | Laptop + browser | 30 min |
| 3 | Prepare people: consent, codes, rules | Paper + team | 30 min |
| 4 | Connect laptop, iPhone and watch | All three devices | 20 min |
| 5 | Record one person | All three devices | about 30 min per session |
| 6 | End the day safely | Laptop | 5 min |
| 7 | Build the training set | Laptop | 5 min |
| 8 | Train and compare in Colab | Browser | 20–60 min |
| 9 | Put the winning model into the backend | Laptop + watch | 15 min |

Do Part 2 before recording anyone. It shows you every screen with fake data, so on the real day you only have to think about the people.

---

## Part 0. Gather devices and things

**Devices**

| Device | What it does | Must have |
| --- | --- | --- |
| Windows laptop | Runs the backend (saves readings) and the labeller page | Charger, the Kineon repo, Wi-Fi |
| iPhone 17 | Relays readings from the watch to the laptop | Kineon (TremorTrack) installed, charger |
| Apple Watch SE 3 | Records wrist motion | Kineon watch app installed, paired with the iPhone, charged above 60% |
| A Wi-Fi hotspot | Puts the laptop and iPhone on one private network | The iPhone's own Personal Hotspot works; any trusted router or second phone also works |
| A second screen or person (optional) | One person presses label buttons while the other does the activity | — |

**The app expires.** An iPhone app installed from Xcode with a free Apple ID stops opening after 7 days. Check that Kineon still opens on the iPhone and the watch the day before recording. If it doesn't, the teammate with the Mac reinstalls it from Xcode.

**Things for the activities**

- [ ] A toothbrush (manual), and an electric one if you have it
- [ ] Pen, pencil and paper
- [ ] A cup with a spoon, and a pot or pressure cooker with a ladle
- [ ] A half-full water bottle
- [ ] A laptop or phone to type on
- [ ] Room to walk about 20 steps back and forth
- [ ] Printed consent forms (Part 3) and a pen
- [ ] The session log (Part 3), open on the laptop or on paper

**Accounts**

- [ ] A Google account, for Colab
- [ ] Access to the GitHub repo `MUKUL-PRASAD-SIGH/Kineon`

---

## Part 1. One-time laptop setup

You'll type commands into a terminal. This guide uses **Git Bash**, which came with Git for Windows: press the Windows key, type `Git Bash`, press Enter. PowerShell versions are given where the syntax differs.

**1.1 Check the tools are installed.** In Git Bash, type each line and press Enter:

```bash
git --version
uv --version
node --version
```

You should see three version numbers. If one says "command not found", install it: [Git](https://git-scm.com/download/win), [uv](https://docs.astral.sh/uv/getting-started/installation/), [Node.js LTS](https://nodejs.org).

**1.2 Go to the project folder:**

```bash
cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon"
```

**1.3 Get the training branch:**

```bash
git fetch
git switch training-pipeline
git pull
```

You should see `Already on 'training-pipeline'` or `Switched to branch 'training-pipeline'`. (Once pull request #3 is merged, use `main` instead.)

**1.4 Install the backend's packages:**

```bash
cd backend
uv sync
```

The first time takes a minute or two. It ends without errors.

**1.5 Check the backend works:**

```bash
uv run pytest -q
```

You should see `130 passed` (or more) at the end.

**1.6 Install the dashboard's packages:**

```bash
cd ../dashboard
npm install
cd ..
```

**1.7 Set the laptop clock to automatic.** Readings are labelled by *when they were recorded*, so the laptop's clock must match the iPhone's within a second or two.

*Windows Settings → Time & language → Date & time*: turn on **Set time automatically**, then press **Sync now**.

The iPhone does this by default: *Settings → General → Date & Time → Set Automatically* should be on.

| Problem | Fix |
| --- | --- |
| `git switch` says the branch doesn't exist | Run `git fetch origin` and try again |
| `uv sync` fails downloading Python | Check the internet connection and run it again |
| Fewer than 130 tests pass | Stop here and send the error output to the team |

---

## Part 2. Dry run with fake data (do this first)

This runs the whole pipeline on **fake** readings, so you see every screen before recording real people. The results mean nothing.

**2.1 Make fake recordings** (Git Bash, from the `Kineon` folder):

```bash
cd backend
PYTHONPATH=. uv run python ../scripts/make_synthetic_capture.py data/capture_synthetic
```

You should see: `wrote 480 synthetic windows to data\capture_synthetic\2026-12-01.ndjson`.

**2.2 Turn them into a training set:**

```bash
PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture_synthetic --out data/training_synthetic
```

You should see:

```
kept 480 of 480 windows from 6 participants (96 tremor); ssl array 480
dropped: nothing
labels: {...}
WARNING: 480 synthetic windows. Results on them only show the code runs.
wrote data/training_synthetic/windows.csv, windows_ssl.npz, manifest.json
```

PowerShell instead of Git Bash:

```powershell
cd backend
$env:PYTHONPATH = "."
uv run python ..\scripts\make_synthetic_capture.py data\capture_synthetic
uv run python ..\scripts\build_training_set.py data\capture_synthetic --out data\training_synthetic
```

**2.3 Open the notebook in Colab.** On the laptop's browser:

1. Go to <https://colab.research.google.com> and sign in with your Google account.
2. In the window that opens, choose the **Upload** tab. (If no window opens: *File → Upload notebook*.)
3. Choose `Kineon\notebooks\kineon_training_colab.ipynb`.

**2.4 Turn on the GPU.** *Runtime → Change runtime type → Hardware accelerator: T4 GPU → Save*.

If T4 isn't offered (free GPU time is limited), set `RUN_SSL = False` in the second code cell and continue on CPU. Rules and XGBoost don't need a GPU.

**2.5 Run everything.** *Runtime → Run all*. If Colab warns that the notebook was not authored by Google, press **Run anyway**.

**2.6 Upload the three files.** The third code cell shows a **Choose Files** button. Select all three files from `Kineon\backend\data\training_synthetic\` together, holding Ctrl to pick several:

- `windows.csv`
- `windows_ssl.npz`
- `manifest.json`

The cell prints the three names when they are uploaded.

**2.7 Wait and watch.** Each section prints progress lines such as `xgboost: held out syn03 cutoffs 0.055 / 0.060`. Rules and XGBoost take a few minutes. ssl-wearables takes longer, because it trains once per participant on the GPU.

**2.8 Read the comparison table** under *7. Compare and pick*. You'll see one column per candidate:

| Row | Means | Good is |
| --- | --- | --- |
| `tremor_recall` | Share of tremor windows answered "Tremor" | High |
| `missed_tremor` | Share of tremor windows answered "Not tremor" | Low |
| `not_sure` | Share of all windows answered "Not sure" | Under 0.33 |
| `avg_precision` | Overall ranking quality, 0 to 1 | High |
| `ap_95ci` | Range for that number when people are resampled | Narrow |
| `false_tremor_<activity>` | Share of that activity wrongly called "Tremor" | 0 or close |

The line `Decision rule picks: …` names the winner. With fake data it says `*** synthetic data: do not report these numbers ***`.

**2.9 Download the results.** The last cell downloads `kineon-models-<time>.zip`. If the browser asks to allow downloads from Colab, allow it.

**2.10 Delete the Colab copy.** *Runtime → Disconnect and delete runtime*. That removes the uploaded files from Google's machine.

**You've now seen every screen.** Delete the dry-run zip; don't use a model trained on fake data.

| Problem | Fix |
| --- | --- |
| `AssertionError: need tremor and not-tremor windows from at least 3 participants` | You uploaded the wrong folder's files. Use `training_synthetic` |
| An error mentioning `weights_only` | In the ssl-wearables cell, remove the `#` in front of `os.environ["TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"] = "1"`, then *Runtime → Run all* again |
| `HTTP Error 403: rate limit exceeded` | Wait 10 minutes and run again; the notebook already avoids the usual cause |
| `Cannot connect to GPU backend` | Free GPU time is used up. Set `RUN_SSL = False`, or try again later |
| Nothing downloads at the end | Open the folder icon on Colab's left bar, open `/content`, right-click the zip → Download |

---

## Part 3. Prepare the people

**3.1 Read the rules together.** Everyone who records reads [`labeling.md`](labeling.md), especially "What each label means". Change anything the team disagrees with *before* the first recording, never in the middle of a day.

**3.2 Consent.** Each participant signs a short form before recording. At minimum it says:

- what is recorded: wrist motion from the Apple Watch while doing everyday activities and imitating a tremor;
- what it is for: training and testing Kineon's tremor model;
- who sees it: the Kineon team, and the files uploaded to Google Colab for training;
- that it is stored under a code, not their name;
- that they can withdraw at any time, and their recordings will be deleted from the next training set;
- their signature and the date.

This is a team practice step, not legal advice. Real patients need a proper consent process and ethics approval.

**3.3 Codes.** Give each person a code: `p01`, `p02`, `p03`, … Write *name ↔ code* in one private list that is not shared in chat and not stored in the repo.

**3.4 Session log.** Make a sheet with these columns and keep it open while recording:

| Date | Participant | Session | Label | Start time | Wrist | Strap | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |

**3.5 Plan the sessions.** Each person does three sessions, each with all eight activities for 60 seconds:

| Session | Wrist | Strap |
| --- | --- | --- |
| `s1` | Usual watch wrist | Snug |
| `s2` | Other wrist | Snug |
| `s3` | Usual watch wrist | Loose (one notch looser than comfortable) |

Mix up the activity order between sessions.

---

## Part 4. Connect laptop, iPhone and watch (each recording day)

**4.1 Start the hotspot.** On the iPhone: *Settings → Personal Hotspot → Allow Others to Join*: on. Note the Wi-Fi password.

You can use another trusted network instead, as long as the laptop and the iPhone are on the same one. Don't use public Wi-Fi: the backend has no login.

**4.2 Connect the laptop** to that Wi-Fi network.

**4.3 Make the network private on Windows.** *Windows Settings → Network & internet → Wi-Fi → (the network's name) → Network profile type: Private network*. Windows blocks incoming connections on "Public" networks, which would stop the iPhone reaching the laptop.

**4.4 Find the laptop's address.** In Git Bash or PowerShell:

```bash
ipconfig
```

Find the section **Wireless LAN adapter Wi-Fi** and the line **IPv4 Address**. On an iPhone hotspot it looks like `172.20.10.2`. Write it down; this guide calls it `<laptop IP>`.

**4.5 Start the backend in capture mode.** Open Git Bash (**Terminal 1**) and run:

```bash
cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon/backend"
KINEON_CAPTURE_DIR=data/capture KINEON_DB=data/capture.db uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

PowerShell instead (use a fresh window, because these settings stay in that window):

```powershell
cd "C:\Users\Mukul Prasad\Desktop\PROJECTS\Kineon\backend"
$env:KINEON_CAPTURE_DIR = "data/capture"; $env:KINEON_DB = "data/capture.db"
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

You should see `Uvicorn running on http://0.0.0.0:8000`. **Leave this window open all session.** Closing it stops the saving.

`KINEON_DB=data/capture.db` keeps these practice readings in their own database, separate from real patient history.

**4.6 Allow it through the firewall.** The first time, Windows asks whether to allow Python on networks. Tick **Private networks** and press **Allow access**.

If you missed the prompt, open PowerShell **as administrator** and run once:

```powershell
New-NetFirewallRule -DisplayName "Kineon backend 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

**4.7 Check the iPhone can reach the laptop.** On the iPhone, open Safari and go to `http://<laptop IP>:8000/docs`. You should see a page titled **TremorTrack+ API**. If it doesn't load, see the table at the end of this part.

**4.8 Point the app at the laptop.** On the iPhone, open **Kineon → Account**:

- **Server**: type `http://<laptop IP>:8000` (with `http://` and `:8000`), then tap **Test connection**. It should succeed.
- **Patient ID**: type `capture-rig`. This keeps recordings apart from any real patient ID. Use the same ID all day, for every participant; the labeller tracks who is who.

**4.9 Keep the iPhone awake.** *Settings → Display & Brightness → Auto-Lock → Never* (set it back afterwards). Plug the iPhone in, keep Kineon open on screen, and keep the iPhone within a few metres of the watch.

**4.10 Start the labeller page.** Open a second Git Bash (**Terminal 2**):

```bash
cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon/dashboard"
npm run dev
```

You should see `Local: http://localhost:5173/`. Leave this window open too. In the laptop's browser, go to **<http://localhost:5173/capture>**. You should see **Capture labeller** with three boxes and a grid of buttons.

**4.11 Fill in the labeller:**

- **Patient id in the app**: `capture-rig`
- **Participant code**: the person's code, for example `p01`
- **Session**: `s1`

**4.12 Prepare the watch.** On the watch, open Kineon:

- Make sure **All day** is **off**. All-day readings arrive minutes late, have no gyroscope, and would mix into the session.
- Check there is **no "Simulated signal"** label. If there is, the app is not reading the real sensor.

**4.13 Do a 30-second connection test.**

1. In the labeller, press **Between activities**. The "Now labelling" box says **Between activities** and `0 windows saved`.
2. On the watch, tap **Start live**. It says *First reading in about 10 seconds*.
3. Wait 30 seconds without moving much.
4. The labeller should now say **2 or 3 windows saved**, and Terminal 1 shows lines like `POST /v1/windows HTTP/1.1" 200`.

If the count goes up, everything is connected. Move on to Part 5.

| Problem | Fix |
| --- | --- |
| Safari can't open `/docs` | Check that laptop and iPhone are on the same Wi-Fi; that the network is Private (4.3); the firewall rule (4.6); and that the address has `:8000` |
| **Test connection** fails but Safari works | Check the Server field: `http://` at the start, no spaces, `:8000` at the end |
| Labeller says "Capture mode is off" | Terminal 1 was started without `KINEON_CAPTURE_DIR`. Stop it with Ctrl+C and redo 4.5 |
| Count stays at 0 | Is the watch's **Start live** on? Is Kineon open on the iPhone? Look at *Account → Uploads → Waiting to upload* on the iPhone, and press **Send now** |
| Watch says "Finish setup on your iPhone" | Open Kineon on the iPhone and finish sign-in; the watch picks it up |
| Watch says "Keep the app open" | Keep the Kineon watch screen showing; tap the screen if it dims |

---

## Part 5. Record one person

Two people make this easy: **the participant** wears the watch and does the activities, and **the operator** presses buttons in the labeller and fills in the log.

**5.1 Put the watch on** the wrist for this session (`s1`: usual wrist, snug). Check the labeller shows the right participant code and session.

**5.2 For each activity, the same five steps:**

1. Operator presses **Between activities**.
2. Participant starts the activity and settles into it for about 5 seconds.
3. Operator presses the activity's button. The timer starts at 0s.
4. Participant keeps going until the timer reaches **60s** and says "done: press Between".
5. Operator presses **Between activities** and writes the line in the session log.

About 6 windows are saved per minute. A minute of activity should add about 6 to "windows saved".

**5.3 The eight activities**, in any order (change the order next session):

| Button | Participant does | Prop |
| --- | --- | --- |
| **Rest** | Sits, forearm on the table or lap, hand still | — |
| **Tremor (imitated)** | Forearm resting, hand shaking steadily about 4–6 times a second, small and even | — |
| **Postural, bottle** | Holds the bottle out at shoulder height and imitates a fine steady shake | Half-full bottle |
| **Brushing** | Brushes teeth normally (`s1` manual, `s2` electric) | Toothbrush |
| **Writing** | Writes sentences (`s1` pen, `s2` pencil) | Paper, pen or pencil |
| **Stirring** | Stirs the cup, then the pot | Cup, pot, spoon, ladle |
| **Walking** | Walks at a normal pace, arms swinging | Space to walk |
| **Waving** | Waves hello at different speeds | — |

**Typing** and **Other** (eating with the hand, rolling rotis, chopping) are welcome extras. For **Other**, write in the log what it was.

**5.4 If something goes wrong** (the participant sneezes, drops the bottle, stops early), the operator presses **Mark unsure** at once. Then press **Between activities**, and redo that activity.

**5.5 Breaks.** Press **Between activities** before anyone takes a break, adjusts the strap, or switches wrist.

**5.6 Change session.** To start `s2`: press **Between activities**, move the watch to the other wrist, change **Session** to `s2` in the labeller, then carry on with 5.2.

**5.7 Change person.** Before typing the next participant's code:

1. Press **Between activities**.
2. Wait about 20 seconds.
3. On the iPhone, check *Account → Uploads → Waiting to upload* is **0**. If not, press **Send now** and wait.
4. Swap the watch to the next person, change **Participant code** (and set **Session** back to `s1`), and carry on.

The wait makes sure every reading of the last person arrives before the code changes. Labels are matched by recording time, so a late reading would still be labelled correctly, but a clean handover avoids surprises.

**Target for the first training set:** at least **4 people × 8 activities × 3 sessions**, about 576 windows. More people helps more than more minutes from the same people.

---

## Part 6. End the day safely

1. Press **Between activities**.
2. On the watch, tap **Stop live**.
3. On the iPhone, check *Waiting to upload* is 0.
4. In Terminal 2 (dashboard), press **Ctrl+C**.
5. In Terminal 1 (backend), press **Ctrl+C**.
6. **Back up the recordings.** Copy the folder `Kineon\backend\data\capture\` to a private place: an encrypted USB drive, or a private shared drive the team controls. It holds one `.ndjson` file per day plus `labels.ndjson`. Don't put it in Git (it is already ignored), WhatsApp or email.
7. Switch the iPhone's Auto-Lock back on, and turn off the hotspot.

---

## Part 7. Build the training set

**7.1** In Git Bash:

```bash
cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon/backend"
PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture --out data/training
```

**7.2 Read what it prints.** For example:

```
kept 540 of 610 windows from 4 participants (130 tremor); ssl array 540
dropped: {'label_none': 48, 'label_unknown_or_changed_during_window': 12, 'quality_motion_artefact_or_noise': 10}
labels: {'brushing': 72, 'postural_bottle': 64, 'rest': 70, ...}
wrote data/training/windows.csv, windows_ssl.npz, manifest.json
```

Check:

- [ ] **No `WARNING ... synthetic`** line. If there is one, you pointed it at the fake folder.
- [ ] **At least 3 participants**, each with tremor *and* non-tremor windows. Open `data/training/manifest.json` and look at `participants`, or open `windows.csv` in Excel and filter.
- [ ] **`label_none` is around 10–20%** of lines. That is the time between activities, which is expected.
- [ ] **Quality drops are small.** If `quality_motion_artefact_or_noise` or `quality_no_motion_signal` is large, the strap was too loose or the watch slipped.
- [ ] **`label_unknown_or_changed_during_window`** is a small number. If it is large, check the laptop clock (Part 1.7).

**7.3 Decide about the Oxford model.** The ssl-wearables model is under Oxford's Academic Use Licence, which covers academic research only. As a team, decide whether this counts, or ask the hackathon organisers or Oxford University Innovation. If unsure, set `RUN_SSL = False` in Colab, so only the rules and XGBoost are compared.

---

## Part 8. Train and compare in Colab

Same as the dry run in Part 2, with the real files:

1. Open <https://colab.research.google.com> → **Upload** → `notebooks/kineon_training_colab.ipynb`.
2. *Runtime → Change runtime type → T4 GPU → Save* (or set `RUN_SSL = False`).
3. *Runtime → Run all*.
4. At **Choose Files**, select `windows.csv`, `windows_ssl.npz` and `manifest.json` from `Kineon\backend\data\training\`.
5. Wait for *7. Compare and pick*. **Screenshot the table.** It is your evidence for the pitch.
6. Look for `WARNING ... will never answer Tremor`. If it appears, that model needs more or cleaner data; don't deploy it.
7. The zip downloads at the end. Keep it; it contains the model, its ONNX copy, its settings and `report-<time>.md`.
8. *Runtime → Disconnect and delete runtime*.

**What to say about the numbers:** "Tested on people the model never saw, one at a time. The tremor was imitated by the team, not recorded from patients."

---

## Part 9. Put the winning model into the backend

**9.1 Unzip** `kineon-models-<time>.zip`. The winner is named in `report-<time>.md` (`Decision rule picks: …`).

**9.2 Copy two files** of the winner into `Kineon\backend\data\models\` (create the folder):

- XGBoost: `xgb-fv2-<time>.onnx` and `xgb-fv2-<time>.meta.json`
- ssl-wearables: `ssl-harnet10-<time>.onnx` and `ssl-harnet10-<time>.meta.json`

**If the rules won,** there is nothing to copy. Keep running without a model.

**9.3 Start the backend with the model,** without capture mode:

```bash
cd "/c/Users/Mukul Prasad/Desktop/PROJECTS/Kineon/backend"
KINEON_MODEL=data/models/xgb-fv2-<time>.onnx uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Terminal 1 should log `model gate active: xgb-fv2-<time> (xgboost)`.

**9.4 Check it is live.** In a second Git Bash:

```bash
curl localhost:8000/v2/model
```

You should see `"active":true`, the model's name, its two cutoffs, and `"synthetic_data":false`. If `active` is false, the `error` field says why: usually a wrong path, or a model built with a different feature version.

**9.5 Try it on the wrist.** With the iPhone pointed at the laptop (Part 4) and **Start live** on the watch:

- Brush teeth for 30 s. The watch and iPhone should show **Not enough data**, not a score.
- Imitate a steady tremor for 30 s. A score should appear.
- Make a movement it can't decide on. It says the movement could not be told apart from tremor.

Rehearse the brushing moment at least 10 times before the demo. If it fails more than once, use the rules and the backup video.

---

## Quick reference

| Task | Command (Git Bash, from `Kineon/backend`) |
| --- | --- |
| Backend in capture mode | `KINEON_CAPTURE_DIR=data/capture KINEON_DB=data/capture.db uv run uvicorn app.main:app --host 0.0.0.0 --port 8000` |
| Labeller page | `cd ../dashboard && npm run dev`, then <http://localhost:5173/capture> |
| Build training set | `PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture --out data/training` |
| Fake data for practice | `PYTHONPATH=. uv run python ../scripts/make_synthetic_capture.py data/capture_synthetic` |
| Backend with a model | `KINEON_MODEL=data/models/<file>.onnx uv run uvicorn app.main:app --host 0.0.0.0 --port 8000` |
| Which model is live | `curl localhost:8000/v2/model` |
| Laptop IP | `ipconfig` → Wireless LAN adapter Wi-Fi → IPv4 Address |
