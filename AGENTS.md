# Repository Guidelines

## Project Structure and Module Organization

- `backend/app/` contains FastAPI routes (`main.py`), Pydantic schemas (`schemas.py`), tremor scoring (`sense/`), and SQLite persistence (`store/`). Backend tests live in `backend/tests/`.
- `dashboard/src/` contains the React and TypeScript dashboard. Static assets live in `dashboard/public/`.
- `ios/TremorTrack/` and `ios/TremorTrackWatch/` contain the SwiftUI apps. Shared models, networking, and Swift Testing tests live under `ios/TremorKit/`.
- `contracts/openapi.json` defines the shared API. See `docs/` for watch feasibility and `Model_Training.md` for the XGBoost training workflow.

## Build, Test, and Development Commands

- From `backend/`, run `uv sync` with Python 3.12 or newer. Run `uv run uvicorn app.main:app --port 8000` to start the API. Optionally seed the illustrative patient with `uv run python -m app.store.seed`.
- From `dashboard/`, run `npm ci`, then `npm run dev` for the Vite dashboard on port 5173. Run `npm run build` for TypeScript checks and a production build, and `npm run lint` for Oxlint.
- From `ios/TremorKit/`, run `swift test` on macOS with a Swift 6.4-compatible toolchain. Run `xcodegen` from `ios/` after changing `project.yml`.

## Coding Style and API Changes

Use four spaces in Python and Swift, and two in TypeScript and JSX. Follow existing naming patterns such as `score_window` in Python and `PatientView` for React components. After a route or schema change, run `PYTHONPATH=. uv run python ../scripts/dump_openapi.py` from `backend/`, then `npm run gen` from `dashboard/`. Update affected Swift wire models and run their contract tests.

## Testing Guidelines

Name pytest files and functions `test_*`. Run `uv run pytest` from `backend/`, or target a file such as `tests/test_sense.py`. Use seeded synthetic inputs and clear inherited database, signing-key, and voice-cache overrides before testing. Add regression coverage for behavior changes. Display insufficient readings as “Not enough data” and label demo data as illustrative.

## Commits and Pull Requests

Use short, descriptive commit subjects such as `docs: add XGBoost model training guide`. In pull requests, explain the change, list verification commands, link related issues when available, and attach screenshots for visible UI changes. Keep patient data, local databases, and credentials out of Git.
