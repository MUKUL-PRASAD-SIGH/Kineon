# Hand-over to Laptop B: PADS part (1 Dec 2026)

Public-data part of the training set for `notebooks/kineon_training_colab.ipynb`. The team's own recordings (p01, p02: 89 everyday-activity windows) are **not** here; the full set comes privately. Put the three files into `backend/data/training/`.

- 2,445 windows from 143 PADS people at 50 Hz, built with `scripts/import_pads.py --weak-tremor`: first 0.5 s of each recording dropped (start vibration), gravity rebuilt from the gyroscope (|mean| 0.985 g, the same as Kineon's watch), all 11 tasks.
- Not tremor: 2,203 windows from 79 healthy controls. Tremor: 242 weak-label windows from Parkinson's and essential-tremor patients at rest or with arms out, rules score ≥ 34.
- The ssl input passes the notebook's "expect ~1 g" check (median 0.99 g). No notebook patch needed.

**Licence:** PADS v1.0.0 (PhysioNet), CC BY-NC-SA 4.0: non-commercial use, share alike, cite Varghese et al., npj Parkinson's Disease 2024; doi:10.13026/m0w9-zx22. Method and results: `docs/pads-evaluation.md`.
