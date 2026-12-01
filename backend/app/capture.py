"""Capture mode: save raw, labelled motion windows as NDJSON so a model can be trained on them.

Off unless KINEON_CAPTURE_DIR is set. When on, every window posted to /v1/windows or /v1/phone-test is
appended to <dir>/<UTC date>.ndjson with the label currently set for that patient id (or "none").
Scoring is unaffected, and a failed write never fails the upload.
Lines carry a pseudonymous participant code, not the patient id, so the files can leave the laptop
without the app's identifiers. They still hold health data: keep them out of Git and share only with consent.
"""
import json
import logging
import threading
from datetime import UTC, datetime
from pathlib import Path

from app.schemas import CaptureLabel, CaptureState, MotionWindow

CAPTURE_VERSION = 1
UNASSIGNED = "unassigned"
log = logging.getLogger(__name__)


class Capture:
    def __init__(self, root: str | None):
        self.root = Path(root) if root else None
        self._labels: dict[str, CaptureState] = {}
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self.root is not None

    def set_label(self, c: CaptureLabel) -> CaptureState:
        state = CaptureState(**c.model_dump(), set_at=datetime.now(UTC), windows_recorded=0)
        with self._lock:
            self._labels[c.patient_id] = state
        return state

    def state(self, patient_id: str) -> CaptureState | None:
        with self._lock:
            return self._labels.get(patient_id)

    def record(self, w: MotionWindow, *, route: str, upload_id: str | None = None) -> None:
        if not self.enabled:
            return
        with self._lock:
            state = self._labels.get(w.patient_id)
            line = {
                "capture_version": CAPTURE_VERSION,
                "received_at": datetime.now(UTC).isoformat(),
                "participant": state.participant if state else UNASSIGNED,
                "session": state.session if state else UNASSIGNED,
                "label": state.label if state else "none",
                "route": route,
                "source": w.source,
                "upload_id": upload_id,
                "started_at": w.started_at.isoformat(),
                "sample_rate_hz": w.sample_rate_hz,
                "accel": [list(s) for s in w.accel],
                "gyro": [list(s) for s in w.gyro] if w.gyro else None,
            }
            path = self.root / f"{datetime.now(UTC):%Y-%m-%d}.ndjson"
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(line, separators=(",", ":")) + "\n")
            except OSError:
                log.exception("capture write failed; the window was still scored")
                return
            if state:
                state.windows_recorded += 1
