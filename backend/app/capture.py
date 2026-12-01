"""Capture mode: save raw, labelled motion windows as NDJSON so a model can be trained on them.

Off unless KINEON_CAPTURE_DIR is set. When on, every window posted to /v1/windows or /v1/phone-test is
appended to <dir>/<UTC date>.ndjson with the label currently set for that patient id (or "none"), and every
label change is appended to <dir>/labels.ndjson with its time.
Watch windows reach the backend seconds (or, from all-day recording, minutes) after they were recorded, so
build_training_set.py relabels each window by when it was recorded, using labels.ndjson. The label stored with
the window is the label at arrival and is only a fallback.
Scoring is unaffected, and a failed write never fails the upload.
Lines carry a pseudonymous participant code and a hashed stream id, not the patient id, so the files can leave
the laptop without the app's identifiers. They still hold health data: keep them out of Git and share only
with consent.
"""
import hashlib
import json
import logging
import threading
from datetime import UTC, datetime
from pathlib import Path

from app.schemas import CaptureLabel, CaptureState, MotionWindow

CAPTURE_VERSION = 2  # 2: adds "stream" to windows and the labels.ndjson change log
UNASSIGNED = "unassigned"
LABELS_FILE = "labels.ndjson"
log = logging.getLogger(__name__)


def stream_id(patient_id: str) -> str:
    """Links a patient id's windows to its label changes without writing the id itself into the files."""
    return hashlib.sha256(patient_id.encode()).hexdigest()[:16]


class Capture:
    def __init__(self, root: str | None):
        self.root = Path(root) if root else None
        self._labels: dict[str, CaptureState] = {}
        self._lock = threading.Lock()
        # The last label per stream from labels.ndjson, so a backend restart keeps labelling where it left off
        # (build_training_set.py treats the last change as still in force too). The log has no patient id, so a
        # restored label is matched to a patient id by its stream id on first use.
        self._restored: dict[str, dict] = self._load_last_labels()

    def _load_last_labels(self) -> dict[str, dict]:
        if self.root is None or not (self.root / LABELS_FILE).exists():
            return {}
        last: dict[str, dict] = {}
        try:
            for line in (self.root / LABELS_FILE).read_text(encoding="utf-8").splitlines():
                try:
                    d = json.loads(line)
                    last[d["stream"]] = d
                except (ValueError, KeyError, TypeError):
                    continue
        except OSError:
            log.exception("could not read %s; labels start empty", LABELS_FILE)
        return last

    def _current(self, patient_id: str) -> CaptureState | None:
        """Caller holds the lock."""
        state = self._labels.get(patient_id)
        if state is None and (d := self._restored.pop(stream_id(patient_id), None)) is not None:
            try:
                state = CaptureState(patient_id=patient_id, participant=d["participant"], session=d["session"],
                                     label=d["label"], detail=d.get("detail"), variant=d.get("variant"),
                                     wrist=d.get("wrist"), dominant_hand=d.get("dominant_hand"), strap=d.get("strap"),
                                     set_at=datetime.fromisoformat(d["set_at"]), windows_recorded=0)
                self._labels[patient_id] = state
            except (ValueError, KeyError, TypeError):
                state = None
        return state

    @property
    def enabled(self) -> bool:
        return self.root is not None

    def set_label(self, c: CaptureLabel) -> CaptureState:
        state = CaptureState(**c.model_dump(), set_at=datetime.now(UTC), windows_recorded=0)
        with self._lock:
            self._labels[c.patient_id] = state
            self._append(LABELS_FILE, {"set_at": state.set_at.isoformat(), "stream": stream_id(c.patient_id),
                                       "participant": c.participant, "session": c.session, "label": c.label,
                                       "detail": c.detail, "variant": c.variant, "wrist": c.wrist,
                                       "dominant_hand": c.dominant_hand, "strap": c.strap})
        return state

    def state(self, patient_id: str) -> CaptureState | None:
        with self._lock:
            return self._current(patient_id)

    def record(self, w: MotionWindow, *, route: str, upload_id: str | None = None) -> None:
        if not self.enabled:
            return
        with self._lock:
            state = self._current(w.patient_id)
            line = {
                "capture_version": CAPTURE_VERSION,
                "received_at": datetime.now(UTC).isoformat(),
                "stream": stream_id(w.patient_id),
                "participant": state.participant if state else UNASSIGNED,
                "session": state.session if state else UNASSIGNED,
                "label": state.label if state else "none",
                "detail": state.detail if state else None,
                "variant": state.variant if state else None,
                "wrist": state.wrist if state else None,
                "dominant_hand": state.dominant_hand if state else None,
                "strap": state.strap if state else None,
                "route": route,
                "source": w.source,
                "upload_id": upload_id,
                "started_at": w.started_at.isoformat(),
                "sample_rate_hz": w.sample_rate_hz,
                "accel": [list(s) for s in w.accel],
                "gyro": [list(s) for s in w.gyro] if w.gyro else None,
            }
            if self._append(f"{datetime.now(UTC):%Y-%m-%d}.ndjson", line) and state:
                state.windows_recorded += 1

    def _append(self, name: str, line: dict) -> bool:
        path = self.root / name
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(line, separators=(",", ":")) + "\n")
            return True
        except OSError:
            log.exception("capture write to %s failed; the window was still scored", path)
            return False
