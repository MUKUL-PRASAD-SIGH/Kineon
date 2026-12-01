# Laptop B: training and comparing the models

You are **Person B**. You make sure the training pipeline works before real recordings exist, then train and compare the models in Google Colab, pick the winner, and hand it to Person A. **Person A** (Laptop A) records the Apple Watch data and runs the backend: their steps are in [`laptop-a-data-and-backend.md`](laptop-a-data-and-backend.md).

You don't need the iPhone or the watch. You need any laptop (Windows, macOS or Linux), a Google account and internet.

Do the steps in order. A ⏸ **WAIT** line means you need something from Person A before going on, and a 📤 **HAND OVER** line means Person A is waiting for something from you.

## How the two laptops depend on each other

| Phase | Laptop A | Laptop B (you) | Gate before the next phase |
| --- | --- | --- | --- |
| 1. Get ready | Sets up, connects iPhone and watch, records a 30 s test | Set up, dry run with fake data through Colab (B1–B10) | **Checkpoint 1:** A can save watch readings, *and* you have run Colab end to end on fake data. Tell each other in the team chat |
| 2. Record | Records the participants, builds and checks the training set | Read the notebook, settle the licence question, keep the feature code frozen (B11–B13) | **Checkpoint 2:** A hands you 3 files |
| 3. Train | Backs up, keeps the backend ready | Train in Colab, pick the winner, check it loads, hand back 2 files (B14–B21) | **Checkpoint 3:** A receives the model files |
| 4. Deploy | Loads the model and tests it on the wrist | Help read the results; prepare the numbers for the pitch (B22) | Done |

Neither laptop waits for the other in Phase 1: start now. The only hard dependencies are A's 3 data files coming to you, and your 2 model files going back to A.

**Rule for both laptops:** recordings, training sets and models are health data. They never go into Git, WhatsApp or email. Move them on an encrypted USB drive or a private, access-controlled shared drive the team controls.

## Progress

Checked 1 Dec 2026 against the repository and the files on the laptop where the dry run was done. Update this table as steps finish.

| Step | Status | Evidence or what is left |
| --- | --- | --- |
| B1–B3 Terminal, tools, code | ✅ Done | Repository on `main`, Git and uv installed |
| B4 Backend tests | ✅ Done | `uv run pytest -q`: 165 passed on `main` after #24 (sign-in, alerts, public data) |
| B5 Read the files | ❔ Not checkable | Tick it yourself once read |
| B6 Fake recordings | ✅ Done | `backend/data/capture_synthetic/2026-12-01.ndjson`, 480 windows |
| B7 Fake training set | ✅ Done | `backend/data/training_synthetic/`: 480 windows, 6 participants, all synthetic |
| B8 Colab dry run | ✅ Done | All three candidates ran: the report has `rules`, `xgboost` and `ssl_wearables` columns, and the decision rule picked XGBoost. Two problems found and fixed in the notebook: `onnxscript` was missing from the install line, and ssl-wearables was exported as two files (`.onnx` + `.onnx.data`); it is now always one file |
| B9 Exported model loads | ✅ Done | Both the XGBoost and the ssl-wearables exports loaded into the backend gate and answered correctly. Step 5 done: `backend/data/models_synthetic/` and `Downloads/kineon-models-20261201-0844(.zip)` deleted |
| B10 "Laptop B ready" | ✅ Done | Posted in the team chat. For the real run, upload `notebooks/kineon_training_colab.ipynb` from `main` (B11b) |
| B11 Licence question | ✅ Done | Agreed: ssl-wearables may be used **for the hackathon demo only** (academic, non-commercial). Any product use needs a licence from Oxford University Innovation |
| B11b Newest notebook | ✅ Checked | The notebook on `main` has the look-alike report, results by condition and results by dataset |
| B12 Feature freeze | ⬜ Ongoing | `FEATURE_VERSION = 2`; `features.py` unchanged since the training set format was fixed |
| B13 Preparation | ✅ Done | Notebook settings and Colab GPU time checked |
| B13b Public data (PADS) | ✅ Done by Laptop A | `import_pads.py` is fixed (all 11 tasks, 0.5 s start trim, gravity rebuilt from the gyroscope, 50 Hz) and the PADS windows are already inside Laptop A's training set, so Laptop B doesn't need to import anything. The PADS part is in `handover/laptop-b-pads-20261201/`; the full set (with the team's recordings) comes privately |
| B14–B21 Real training | ⬜ Waiting | Needs Laptop A's 3 files (Checkpoint 2). No real recordings exist yet: `backend/data/capture/` is empty on Laptop A |
| B22 Pitch numbers | ⬜ Waiting | After B21 |

---

## Phase 1. Get ready

### B1. Open a terminal

- **Windows:** press the Windows key, type `Git Bash`, press Enter (Git Bash comes with Git for Windows).
- **macOS:** open *Terminal*.
- **Linux:** open your terminal.

All commands below are for that terminal.

### B2. Check the tools

```bash
git --version
uv --version
```

You should see two version numbers. If one is missing, install it: [Git](https://git-scm.com/downloads), [uv](https://docs.astral.sh/uv/getting-started/installation/). You don't need Node.js.

### B3. Get the code

Pick a folder for projects, then:

```bash
git clone https://github.com/MUKUL-PRASAD-SIGH/Kineon.git
cd Kineon
git switch main
```

If you already have a clone: `cd Kineon`, then `git switch main` and `git pull`. Person A uses the same branch, so you both run the same feature code.

### B4. Install and test the backend

The dataset builder and the model check use the backend's code, so you need it even though you won't record anything.

```bash
cd backend
uv sync
uv run pytest -q
cd ..
```

`uv sync` takes a minute the first time. The tests should end with `135 passed` (or more).

### B5. Read what you'll be running (about 20 minutes)

| File | What to look for |
| --- | --- |
| [`Model_Training.md`](../Model_Training.md) | The whole pipeline, the 3 candidates, how testing works, the decision rule |
| [`docs/labeling.md`](labeling.md) | The labels. `tremor_mimic` and `postural_bottle` are the tremor class; `none` and `unsure` are dropped; everything else is "not tremor" |
| `backend/app/sense/features.py` | The 15 features in `FEATURE_NAMES` and `FEATURE_VERSION = 2`. The backend computes exactly these at run time |
| `scripts/build_training_set.py` | What gets dropped and why; the 3 output files |
| `notebooks/kineon_training_colab.ipynb` | The settings cell at the top, and sections 3 (how candidates are judged) and 7 (compare and pick) |

### B6. Make fake recordings

From the `Kineon` folder:

```bash
cd backend
PYTHONPATH=. uv run python ../scripts/make_synthetic_capture.py data/capture_synthetic
```

You should see `wrote 480 synthetic windows to data/capture_synthetic/2026-12-01.ndjson`.

On Windows PowerShell instead of Git Bash: run `$env:PYTHONPATH = "."` on its own line first, then the same command with `..\scripts\...`.

### B7. Build the fake training set

```bash
PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture_synthetic --out data/training_synthetic
```

You should see:

```
kept 480 of 480 windows from 6 participants (96 tremor); ssl array 480
dropped: nothing
...
WARNING: 480 synthetic windows. Results on them only show the code runs.
wrote data/training_synthetic/windows.csv, windows_ssl.npz, manifest.json
```

### B8. Dry run in Colab

1. Open <https://colab.research.google.com> and sign in.
2. In the window that opens, choose **Upload** (or *File → Upload notebook*) and pick `Kineon/notebooks/kineon_training_colab.ipynb`.
3. *Runtime → Change runtime type → Hardware accelerator: **T4 GPU** → Save*. All three candidates always run, and ssl-wearables needs the GPU to finish in reasonable time. If T4 isn't offered (free GPU time is limited), try again later. On CPU the notebook still runs all three, but ssl-wearables takes much longer. Leave `RUN_SSL = True` in the second code cell.
4. *Runtime → Run all*. If Colab warns the notebook wasn't written by Google, press **Run anyway**.
5. The third code cell shows **Choose Files**. Select all three files in `Kineon/backend/data/training_synthetic/` together (Ctrl-click or Cmd-click): `windows.csv`, `windows_ssl.npz`, `manifest.json`.
6. Watch the progress lines, such as `xgboost: held out syn03 cutoffs ...`, then `ssl_wearables: held out ...`. Rules and XGBoost take a few minutes. ssl-wearables takes longer, because it trains once per participant. The table at the end must have **three** columns: `rules`, `xgboost`, `ssl_wearables`.
7. Under *7. Compare and pick*, find the table and the line `Decision rule picks: …`. With fake data it adds `*** synthetic data: do not report these numbers ***`.
8. The last cell downloads `kineon-models-<time>.zip`. Allow downloads from Colab if the browser asks.
9. *Runtime → Disconnect and delete runtime.*

**How to read the table:**

| Row | Means | Good is |
| --- | --- | --- |
| `tremor_recall` | Share of tremor windows answered "Tremor" | High |
| `missed_tremor` | Share of tremor windows answered "Not tremor" | Low |
| `not_sure` | Share of all windows answered "Not sure" | Under 0.33 |
| `avg_precision` | Overall ranking quality, 0 to 1 | High |
| `ap_95ci` | Range for that number when people are resampled | Narrow |
| `false_tremor_<activity>` | Share of that activity wrongly called "Tremor" | 0 or close |

### B9. Check the exported model loads into the backend

This proves the hand-over at the end will work.

1. Unzip `kineon-models-<time>.zip`.
2. Create the folder `Kineon/backend/data/models_synthetic/` and copy in `xgb-fv2-<time>.onnx` and `xgb-fv2-<time>.meta.json`.
3. Start the backend with that model, from `Kineon/backend`:

   ```bash
   KINEON_MODEL=data/models_synthetic/xgb-fv2-<time>.onnx uv run uvicorn app.main:app --port 8000
   ```

   It should print `model gate active: xgb-fv2-<time> (xgboost) - trained on SYNTHETIC data`.
4. In a second terminal: `curl localhost:8000/v2/model`. You should see `"active":true` and `"synthetic_data":true`.
5. Ctrl+C the backend. Delete `data/models_synthetic/` and the zip: a model trained on fake data must never reach Person A.

### B10. Tell Person A you're ready

✅ **Checkpoint 1, your half.** Post "Laptop B ready" in the team chat, with anything that went wrong.

| Problem | Fix |
| --- | --- |
| `AssertionError: need tremor and not-tremor windows from at least 3 participants` | Wrong files uploaded. Use `training_synthetic` |
| An error mentioning `weights_only` | In the ssl-wearables cell, remove the `#` before `os.environ["TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"] = "1"`, then *Run all* again |
| `HTTP Error 403: rate limit exceeded` | Wait 10 minutes and run again |
| `Cannot connect to GPU backend` | GPU time used up. Try again later, or run on CPU (much slower). Keep `RUN_SSL = True` |
| `WARNING: ssl-wearables did not run` | `RUN_SSL` was set to False. Set it back to True and *Run all* again |
| Nothing downloads | Colab's left bar → folder icon → `/content` → right-click the zip → Download |
| `No module named 'onnxscript'` | You are using an old copy of the notebook. Upload the current `notebooks/kineon_training_colab.ipynb` from `main` |
| The zip has an `ssl-harnet10-<time>.onnx.data` file | Also an old notebook copy: that model is split across two files and the backend refuses it without the `.data` file. Re-run with the current notebook; the ssl-wearables model is then one file of about 44 MB |
| `curl` shows `"active":false` | Read `error`: usually a wrong path, or the `.meta.json` not next to the `.onnx` |

---

## Phase 2. While Person A records

### B11. Settle the Oxford licence question

The team compares all three every time: the rules, XGBoost and ssl-wearables. The licence only matters for what happens **if ssl-wearables wins**. It is under Oxford's [Academic Use Licence](https://github.com/OxWearables/ssl-wearables/blob/main/LICENSE.md): academic, non-commercial research only; commercial use needs a licence from Oxford University Innovation. Read it, agree with Person A whether deploying it for the hackathon demo qualifies, or ask the organisers. Write the answer in the team chat. If it isn't cleared and ssl-wearables wins, you hand over the runner-up (B20) and report ssl-wearables' numbers as the research comparison.

### B11b. Use the newest notebook

The notebook gained a look-alike report and results by recording condition. Before the real run, upload the current `notebooks/kineon_training_colab.ipynb` from `main`, not a copy from the dry run. A quick check: section 7 should be followed by "Look-alike report" and "Results by recording condition".

### B12. Keep the feature code frozen

Person A's training set is built with the current `backend/app/sense/features.py`, and the backend computes the same features at run time. If you want to change a feature:

1. Do it **before** Person A builds the training set (A21), never after.
2. Bump `FEATURE_VERSION`, run `cd backend && uv run pytest -q`, and open a pull request.
3. Tell Person A to `git pull` before building the training set.

Otherwise leave it alone: a mismatch makes the backend refuse the model.

### B13. Prepare for the real run

- Decide whether to change any notebook settings (top code cell), for example `MAX_FALSE_TREMOR`. Change them before seeing real results, not after, so the choice isn't tuned to one dataset.
- Make sure your Colab account has GPU time for the real run: ssl-wearables trains once per participant. If the free GPU is used up, try again later or plan for a much slower CPU run.

### B13b. Add public data (optional, recommended)

Public datasets add people and real Apple Watch negatives; they do not replace Person A's recordings. Read `docs/public-datasets.md` first (5 minutes), especially the licence rules.

1. Download PADS v1.0.0 from <https://physionet.org/content/parkinsons-disease-smartwatch/1.0.0/> (free PhysioNet account) and extract it into `backend/data/pads/`.
2. Import the healthy controls as not-tremor windows:

   ```bash
   cd "<your Kineon folder>/backend"
   PYTHONPATH=. uv run python ../scripts/import_pads.py data/pads/<extracted folder> --out data/capture_public
   ```
3. When Person A's files arrive (B14), you get a **built** training set, not raw recordings. Person A already adds PADS before building (A21), so skip steps 1–2 if their set has a `dataset` column with `pads` rows. The notebook reports results per dataset; it decides on `team` when the team has tremor windows, otherwise on all held-out people.
5. Don't import PADS with an older `import_pads.py`: it kept 100 Hz, gravity-free data and skipped the rest tasks, and ssl-wearables then stops at "input does not look like g with gravity included" (median 0.03 g). The fixed importer rebuilds gravity from the gyroscope (median 0.99 g).
4. A model trained with PADS is non-commercial (CC BY-NC-SA). Fine for the demo; say so on the slide.

⏸ **WAIT** for Person A's three files (Checkpoint 2).

---

## Phase 3. Train on the real data

### B14. Receive the training set

Person A gives you, on the encrypted USB drive or private team drive:

- `windows.csv`
- `windows_ssl.npz`
- `manifest.json`

Put them in `Kineon/backend/data/training/` on your laptop (create the folder). Git ignores that folder.

### B15. Check what you received

Open `manifest.json` in a text editor and check:

- [ ] `synthetic_windows` is `0`.
- [ ] `participants` lists at least 3 codes (`p01`, …), and no test code such as `p00`.
- [ ] `tremor_windows` is well above zero.
- [ ] `look_alikes` lists the tagged look-alikes Person A recorded (they are all not tremor).
- [ ] `sample_rate_hz` has a median near 50 Hz.

If anything is off, ask Person A before training.

### B16. Run the notebook on the real data

Same as B8, with these files:

1. Colab → **Upload** → `notebooks/kineon_training_colab.ipynb`.
2. *Runtime → Change runtime type → T4 GPU*. Leave `RUN_SSL = True`.
3. *Runtime → Run all*, and upload the three files from `Kineon/backend/data/training/`.
4. Wait for *7. Compare and pick*. Check the table has three columns: `rules`, `xgboost`, `ssl_wearables`.

### B17. Read and record the results

1. **Screenshot the comparison table.** It's the evidence for the pitch.
2. Note the line `Decision rule picks: …`.
3. Look for `WARNING ... will never answer Tremor`. If the winner has it, don't hand it over: it needs more or cleaner data. Tell Person A to record more people.
4. Read the **Look-alike report** table after section 7. It shows, for each look-alike and each model, the share of windows answered Tremor. Screenshot it too: it's the evidence that look-alikes were tested. Any value above 0.05 is a look-alike that still fools that model. List those in the team chat, and add them to the open questions in [`false-positives.md`](false-positives.md).
5. Read **Results by recording condition**. For each tremor style, the share of tremor windows each model caught; for strap, wrist and hand, the false-tremor rate. Look for a style the winner misses (often "during movement"), or a condition where false tremor jumps (often a loose strap). Report both in the team chat: they tell Laptop C what to record more of.
6. Keep `report-<time>.md` from the zip; the look-alike and condition tables are in it.

### B18. Download and delete the Colab copy

The zip downloads at the end. Then *Runtime → Disconnect and delete runtime*, so the uploaded data leaves Google's machine.

### B19. Check the winner loads

As in B9, with the real model:

1. Unzip; copy the winner's two files into `Kineon/backend/data/models/`.
2. `KINEON_MODEL=data/models/<winner>.onnx uv run uvicorn app.main:app --port 8000`
3. `curl localhost:8000/v2/model`: `"active":true` and `"synthetic_data":false`.
4. Ctrl+C.

If the **rules** won, there's no model file: tell Person A to keep running without one.

If **ssl-wearables** won but the licence answer from B11 is no, hand over the runner-up instead, and say why in the team chat.

### B20. Hand over the model

📤 **HAND OVER to Person A** (Checkpoint 3): copy the winner's two files onto the encrypted USB drive or private team drive, with their names unchanged:

- `<winner>.onnx`
- `<winner>.meta.json`

Post in the team chat: the winner's name, the screenshot, and the cutoffs from the `.meta.json`.

### B21. Clean up

Once Person A confirms the model is live, delete `Kineon/backend/data/training/` and `data/models/` from your laptop, unless the team agrees to keep them for a second training run.

---

## Phase 4. Support the deploy

### B22. Help with the demo numbers

- While Person A tests on the wrist (A29), compare what happens with the table: brushing should be refused. With the PADS training set, imitated tremor usually is not scored; tremor is shown by replaying real PADS patients (A30).
- **Don't trust the "Decision rule picks" line alone.** On 1 Dec 2026 it picked ssl-wearables, which called held-out team brushing tremor 69% and stirring and writing 100%, because the team had no tremor windows to decide on. Read `false_tremor_*` in each `.meta.json` and send the model with 0% look-alike false tremor (that run: XGBoost).
- Write the pitch lines from the real numbers only, for example: "Tested on people it never saw, one at a time: brushing wrongly called tremor in X% of windows." Say where the tremor came from: weak labels from PADS patients, picked by the rules, not marked by a clinician.

## Quick reference

| Task | Command (from `Kineon/backend`) |
| --- | --- |
| Fake recordings | `PYTHONPATH=. uv run python ../scripts/make_synthetic_capture.py data/capture_synthetic` |
| Fake training set | `PYTHONPATH=. uv run python ../scripts/build_training_set.py data/capture_synthetic --out data/training_synthetic` |
| Check a model loads | `KINEON_MODEL=data/models/<file>.onnx uv run uvicorn app.main:app --port 8000`, then `curl localhost:8000/v2/model` |
| Colab | <https://colab.research.google.com> → Upload → `notebooks/kineon_training_colab.ipynb` |
