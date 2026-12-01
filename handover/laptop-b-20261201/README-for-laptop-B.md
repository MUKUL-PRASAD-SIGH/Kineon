# Hand-over to Laptop B, 1 Dec 2026

Three files for the Colab notebook (`notebooks/kineon_training_colab.ipynb` on `main`): `windows.csv`, `windows_ssl.npz`, `manifest.json`. Health data under licence: encrypted USB or private team drive only, never Git, WhatsApp or email.

## What is in it

2,515 windows from 141 people, feature version 2, all 50 Hz, no synthetic data.

| Source | Label | Windows | Counts as |
| --- | --- | --- | --- |
| PADS healthy controls (79 people, all 11 tasks) | rest / other | 2,201 | not tremor |
| PADS Parkinson's + essential tremor, rest and arms-out tasks, rules score ≥ 33 | tremor_pads_weak | 225 | tremor (weak label) |
| Team p01, p02 (Kineon Apple Watch SE 3) | brushing, stirring, typing, walking, waving, writing, rest | 89 | not tremor |

- PADS windows were imported with the fixed `scripts/import_pads.py --weak-tremor`: decimated to 50 Hz, gravity-angle feature set to missing (PADS has gravity removed).
- The team's imitated tremor (19 windows) was **left out**: both the rules and a trial model reject it as voluntary movement, so it would teach the wrong thing.
- Licence: PADS is CC BY-NC-SA 4.0. Any model trained on this is non-commercial and must cite PADS (Varghese et al., npj Parkinson's Disease 2024; doi:10.13026/m0w9-zx22).

## One setting to change

In the notebook's settings cell set **`DECIDE_ON = "all"`** (not `"team"`). The team has no reliable tremor windows, so recall can only be judged on all held-out people.

## What a local XGBoost run already showed (grouped 5-fold by person)

- PADS healthy held out: 0–0.6% false tremor per task. PADS patient tremor held out: 96% found (but these windows were selected by the rules, so don't compare the rules with the model on them).
- Team brushing held out: p02 0% false tremor, p01 36% (the rules: 80% and 64%). Brushing is where the rules fail; more team people's brushing is what improves it.
- Details and the alignment check: `docs/pads-evaluation.md` on Laptop A's branch `aniket-capture-recording`.

Please send back the winner's `.onnx` + `.meta.json`. If you change `backend/app/sense/features.py`, tell Laptop A before training.

## Licence and consent

- PADS rows: Parkinson's Disease Smartwatch dataset v1.0.0 (PhysioNet), CC BY-NC-SA 4.0. Non-commercial use only, share alike, cite Varghese et al., npj Parkinson's Disease 2024; doi:10.13026/m0w9-zx22.
- Team rows (p01, p02): pseudonymous wrist-motion recordings made by the Kineon team for training and testing its tremor model. Do not use them for anything else.
