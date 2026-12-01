# Hand-over to Laptop B: PADS part (1 Dec 2026)

Public-data part of the training set for `notebooks/kineon_training_colab.ipynb`. The team's own recordings (p01, p02: 89 everyday-activity windows) are **not** here; they are sent privately. Put these three files, plus the private team file if you have it merged in, into `backend/data/training/`.

- 2,426 windows from 139 PADS people, 50 Hz, built with `scripts/import_pads.py --weak-tremor` (all 11 tasks, decimated to 50 Hz, gravity-angle feature missing because PADS has gravity removed).
- Not tremor: 2,201 windows from 79 healthy controls. Tremor: 225 weak-label windows from Parkinson's and essential-tremor patients at rest or with arms out, rules score ≥ 33.
- In the notebook's settings set **`DECIDE_ON = "all"`**.

**Licence:** PADS v1.0.0 (PhysioNet), CC BY-NC-SA 4.0: non-commercial use, share alike, cite Varghese et al., npj Parkinson's Disease 2024; doi:10.13026/m0w9-zx22. Anything trained on it is non-commercial too. Method and results: `docs/pads-evaluation.md`.

**ssl-wearables input (fixed 1 Dec):** PADS has gravity removed, so `windows_ssl.npz` adds 1 g for PADS windows in the direction Kineon's watch measures at rest. The notebook's "expect ~1 g" check now passes (median 1.00 g). `windows.csv` features are unchanged.
