import json
import sqlite3
import struct
import threading
import uuid
import zlib
from datetime import UTC, date, datetime, timedelta

from app.schemas import (
    Alert, AlertVerdict, CalmOutcome, DoseEvent, Emergency, Episode, LivePhoneDay, LivePhoneReading, MotionWindow,
    PatientLocation, ReviewItem, ReviewVerdict, ScoreResult,
    TimelinePoint,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (id TEXT PRIMARY KEY, illustrative INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS scores (
    id INTEGER PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id), at TEXT NOT NULL,
    status TEXT NOT NULL, reason TEXT, activity TEXT,
    tremor_score REAL, band_low REAL, band_high REAL, dominant_hz REAL);
CREATE INDEX IF NOT EXISTS scores_by_patient ON scores(patient_id, at);
CREATE TABLE IF NOT EXISTS raw_windows (
    score_id INTEGER PRIMARY KEY REFERENCES scores(id), source TEXT NOT NULL, sample_rate_hz REAL NOT NULL,
    n INTEGER NOT NULL, accel BLOB NOT NULL, gyro BLOB, heart_rate_bpm REAL);
CREATE TABLE IF NOT EXISTS received_watch_windows (
    patient_id TEXT NOT NULL REFERENCES patients(id), upload_id TEXT NOT NULL, PRIMARY KEY(patient_id, upload_id));
CREATE TABLE IF NOT EXISTS doses (
    id INTEGER PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id),
    taken_at TEXT NOT NULL, label TEXT NOT NULL, tags TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS doses_by_patient ON doses(patient_id, taken_at);
CREATE TABLE IF NOT EXISTS calm_episodes (
    id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id), at TEXT NOT NULL,
    manual INTEGER NOT NULL, tremor_settled INTEGER, heart_rate_settled INTEGER);
CREATE INDEX IF NOT EXISTS episodes_by_patient ON calm_episodes(patient_id, at);
CREATE TABLE IF NOT EXISTS consents (
    id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id),
    granted_at TEXT NOT NULL, revoked_at TEXT);
CREATE TABLE IF NOT EXISTS exports (
    digest TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id),
    fmt TEXT NOT NULL, signed_at TEXT NOT NULL, signature TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, patient_id TEXT NOT NULL, action TEXT NOT NULL,
    consent_id TEXT, fmt TEXT, digest TEXT);
CREATE TABLE IF NOT EXISTS links (
    id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id), doctor_name TEXT NOT NULL,
    code_hash TEXT NOT NULL, claim_hash TEXT NOT NULL, patient_hash TEXT, token_hash TEXT, consent_id TEXT,
    state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS links_by_patient ON links(patient_id, created_at);
CREATE TABLE IF NOT EXISTS records (patient_id TEXT PRIMARY KEY REFERENCES patients(id), body TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS link_records (link_id TEXT PRIMARY KEY REFERENCES links(id), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS live_devices (link_id TEXT PRIMARY KEY REFERENCES links(id), device_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS phone_scores (
    score_id INTEGER PRIMARY KEY REFERENCES scores(id), device_hash TEXT NOT NULL, link_id TEXT REFERENCES links(id));
CREATE TABLE IF NOT EXISTS reviews (
    score_id INTEGER PRIMARY KEY REFERENCES scores(id), label TEXT NOT NULL, note TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS calibrations (
    id INTEGER PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id), activity TEXT NOT NULL,
    features TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS alerts (
    id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id), started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL, tremor_windows INTEGER NOT NULL, mean_score REAL NOT NULL, threshold REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'open', cause TEXT, note TEXT, medication_note TEXT, reported_by TEXT,
    resolved_at TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS alerts_by_patient ON alerts(patient_id, started_at);
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, role TEXT NOT NULL, password_hash TEXT NOT NULL,
    patient_id TEXT UNIQUE REFERENCES patients(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS guardian_invites (
    code_hash TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id), expires_at TEXT NOT NULL,
    used_by TEXT REFERENCES accounts(id));
CREATE TABLE IF NOT EXISTS guardian_links (
    guardian_id TEXT NOT NULL REFERENCES accounts(id), patient_id TEXT NOT NULL REFERENCES patients(id),
    created_at TEXT NOT NULL, PRIMARY KEY (guardian_id, patient_id));
CREATE TABLE IF NOT EXISTS doctor_invites (
    code_hash TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id), expires_at TEXT NOT NULL,
    access_days INTEGER NOT NULL, share_record INTEGER NOT NULL, created_at TEXT NOT NULL,
    used_by TEXT REFERENCES accounts(id));
CREATE TABLE IF NOT EXISTS doctor_shares (
    doctor_id TEXT NOT NULL REFERENCES accounts(id), patient_id TEXT NOT NULL REFERENCES patients(id),
    granted_at TEXT NOT NULL, expires_at TEXT NOT NULL, share_record INTEGER NOT NULL, revoked_at TEXT,
    PRIMARY KEY (doctor_id, patient_id));
CREATE TABLE IF NOT EXISTS emergencies (
    id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id), simulated INTEGER NOT NULL,
    started_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, tremor_windows INTEGER NOT NULL, peak_score REAL,
    dominant_hz REAL, state TEXT NOT NULL DEFAULT 'open', resolved_by TEXT, reason TEXT, note TEXT, resolved_at TEXT);
CREATE INDEX IF NOT EXISTS emergencies_by_patient ON emergencies(patient_id, started_at);
CREATE TABLE IF NOT EXISTS locations (
    patient_id TEXT PRIMARY KEY REFERENCES patients(id), latitude REAL NOT NULL, longitude REAL NOT NULL,
    accuracy_m REAL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS push_tokens (
    token TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), platform TEXT NOT NULL,
    created_at TEXT NOT NULL);
"""

LIVE_SECONDS = 120
_ARCHIVED_SCORE = """(p.score_id IS NULL OR (p.link_id IS NOT NULL AND
    (s.at <= ? OR EXISTS (SELECT 1 FROM links l WHERE l.id = p.link_id AND (l.state != 'active' OR l.expires_at <= ?)))))"""


def _archive_times() -> tuple[str, str]:
    now = datetime.now(UTC)
    return _iso(now - timedelta(seconds=LIVE_SECONDS)), _iso(now)


def _iso(dt: datetime) -> str:
    # Store UTC so string order is time order. Naive input is treated as UTC.
    return (dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)).isoformat()


def pack_xyz(xyz) -> bytes:
    """(x, y, z) samples as zlib-compressed little-endian float32, about 4 KB for a 10 s window at 50 Hz."""
    flat = [float(v) for p in xyz for v in p]
    return zlib.compress(struct.pack(f"<{len(flat)}f", *flat), 6)


def unpack_xyz(blob: bytes) -> list[tuple[float, float, float]]:
    raw = zlib.decompress(blob)
    flat = struct.unpack(f"<{len(raw) // 4}f", raw)
    return [tuple(flat[i:i + 3]) for i in range(0, len(flat), 3)]


class Store:
    """SQLite store. shortcut: one shared connection behind a lock, move to Postgres for production."""

    def __init__(self, path: str = ":memory:"):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)
        with self._db:
            cols = {r["name"] for r in self._db.execute("PRAGMA table_info(accounts)")}
            if "display_name" not in cols:  # added for doctor accounts; older databases lack it
                self._db.execute("ALTER TABLE accounts ADD COLUMN display_name TEXT")
            # Previously confirmed medical attachments become part of the durable patient file.
            self._db.execute(
                "INSERT OR IGNORE INTO records(patient_id, body, updated_at) "
                "SELECT patient_id, body, created_at FROM ("
                "SELECT l.patient_id, r.body, l.created_at, row_number() OVER "
                "(PARTITION BY l.patient_id ORDER BY l.created_at DESC, l.rowid DESC) AS rank "
                "FROM link_records r JOIN links l ON l.id = r.link_id WHERE l.consent_id IS NOT NULL"
                ") WHERE rank = 1"
            )

    def add_patient(self, pid: str, illustrative: bool = False) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO patients(id, illustrative) VALUES (?, ?) "
                "ON CONFLICT(id) DO UPDATE SET illustrative = excluded.illustrative",
                (pid, int(illustrative)),
            )

    def known(self, pid: str) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM patients WHERE id = ?", (pid,)).fetchone() is not None

    def illustrative(self, pid: str) -> bool:
        with self._lock:
            row = self._db.execute("SELECT illustrative FROM patients WHERE id = ?", (pid,)).fetchone()
        return bool(row and row["illustrative"])

    def add_score(self, pid: str, at: datetime, r: ScoreResult, *, watch_upload_id: str | None = None,
                  device_hash: str | None = None, raw: MotionWindow | None = None) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO patients(id) VALUES (?)", (pid,))
            at_iso = _iso(at)
            upload_key = f"{device_hash}:{watch_upload_id}" if device_hash and watch_upload_id else watch_upload_id
            if upload_key and not self._db.execute(
                "INSERT OR IGNORE INTO received_watch_windows(patient_id, upload_id) VALUES (?, ?)", (pid, upload_key)
            ).rowcount:
                return
            score = self._db.execute(
                "INSERT INTO scores(patient_id, at, status, reason, activity, tremor_score, band_low, band_high, dominant_hz) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (pid, at_iso, r.status, r.reason, r.activity, r.tremor_score, r.band_low, r.band_high, r.dominant_hz),
            )
            if raw is not None:
                # Kept for later analysis and model training, refused windows included.
                # shortcut: kept forever; add a retention period before real patient use.
                self._db.execute(
                    "INSERT INTO raw_windows VALUES (?,?,?,?,?,?,?)",
                    (score.lastrowid, raw.source, raw.sample_rate_hz, len(raw.accel), pack_xyz(raw.accel),
                     pack_xyz(raw.gyro) if raw.gyro else None, raw.heart_rate_bpm),
                )
            if device_hash:
                live = self._db.execute(
                    "SELECT l.id FROM links l JOIN live_devices d ON d.link_id = l.id "
                    "WHERE l.patient_id = ? AND d.device_hash = ? AND l.state = 'active' AND l.expires_at > ? "
                    "ORDER BY l.expires_at DESC, l.rowid DESC LIMIT 1",
                    (pid, device_hash, _iso(datetime.now(UTC))),
                ).fetchone()
                self._db.execute("INSERT INTO phone_scores VALUES (?, ?, ?)", (score.lastrowid, device_hash, live["id"] if live else None))

    def raw_windows(self, pid: str | None = None, since: datetime | None = None) -> list[dict]:
        """Stored windows with their scores, oldest first. Signals are unpacked to lists of (x, y, z) in g."""
        sql = ("SELECT s.id, s.patient_id, s.at, s.status, s.reason, s.activity, s.tremor_score, s.band_low, "
               "s.band_high, s.dominant_hz, w.source, w.sample_rate_hz, w.n, w.accel, w.gyro, w.heart_rate_bpm "
               "FROM raw_windows w JOIN scores s ON s.id = w.score_id WHERE 1=1")
        params: list = []
        if pid:
            sql += " AND s.patient_id = ?"
            params.append(pid)
        if since:
            sql += " AND s.at >= ?"
            params.append(_iso(since))
        with self._lock:
            rows = self._db.execute(sql + " ORDER BY s.patient_id, s.at", params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["accel"] = unpack_xyz(d["accel"])
            d["gyro"] = unpack_xyz(d["gyro"]) if d["gyro"] else None
            out.append(d)
        return out

    # Personal movement baseline (app/sense/personal.py)
    def add_calibration(self, pid: str, activity: str, features: list[float]) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO patients(id) VALUES (?)", (pid,))
            self._db.execute("INSERT INTO calibrations(patient_id, activity, features, at) VALUES (?,?,?,?)",
                             (pid, activity, json.dumps([None if f != f else f for f in features]),
                              _iso(datetime.now(UTC))))

    def calibrations(self, pid: str) -> dict[str, list[list[float]]]:
        with self._lock:
            rows = self._db.execute("SELECT activity, features FROM calibrations WHERE patient_id = ? ORDER BY id",
                                    (pid,)).fetchall()
        out: dict[str, list[list[float]]] = {}
        for r in rows:
            out.setdefault(r["activity"], []).append([float("nan") if f is None else f for f in json.loads(r["features"])])
        return out

    def clear_calibrations(self, pid: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM calibrations WHERE patient_id = ?", (pid,))

    # Alerts from sustained episodes (app/sense/history.py), resolved by a guardian or the patient
    def record_episode(self, pid: str, e: Episode, merge_seconds: float) -> tuple[Alert, bool]:
        """Extends the open alert if this episode is close to it, otherwise opens a new one. (alert, is_new)."""
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT * FROM alerts WHERE patient_id = ? AND status = 'open' ORDER BY ended_at DESC LIMIT 1", (pid,)
            ).fetchone()
            if row and e.started_at - datetime.fromisoformat(row["ended_at"]) <= timedelta(seconds=merge_seconds):
                ended = max(datetime.fromisoformat(row["ended_at"]), e.ended_at)
                windows = max(row["tremor_windows"], e.tremor_windows) if e.started_at <= datetime.fromisoformat(
                    row["ended_at"]) else row["tremor_windows"] + e.tremor_windows
                self._db.execute("UPDATE alerts SET ended_at = ?, tremor_windows = ?, mean_score = ? WHERE id = ?",
                                 (_iso(ended), windows, max(row["mean_score"], e.mean_score), row["id"]))
                aid, created = row["id"], False
            else:
                created = True
                aid = uuid.uuid4().hex[:12]
                self._db.execute(
                    "INSERT INTO alerts(id, patient_id, started_at, ended_at, tremor_windows, mean_score, threshold, "
                    "created_at) VALUES (?,?,?,?,?,?,?,?)",
                    (aid, pid, _iso(e.started_at), _iso(e.ended_at), e.tremor_windows, e.mean_score, e.threshold,
                     _iso(datetime.now(UTC))),
                )
            return self._alert(self._db.execute("SELECT * FROM alerts WHERE id = ?", (aid,)).fetchone()), created

    def alerts(self, pid: str) -> list[Alert]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM alerts WHERE patient_id = ? ORDER BY started_at DESC", (pid,)).fetchall()
        return [self._alert(r) for r in rows]

    def alert(self, aid: str) -> Alert | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM alerts WHERE id = ?", (aid,)).fetchone()
        return self._alert(row) if row else None

    def resolve_alert(self, aid: str, v: AlertVerdict) -> Alert | None:
        with self._lock, self._db:
            if not self._db.execute(
                "UPDATE alerts SET status = ?, cause = ?, note = ?, medication_note = ?, reported_by = ?, "
                "resolved_at = ? WHERE id = ?",
                (v.verdict, v.cause, v.note, v.medication_note, v.reported_by, _iso(datetime.now(UTC)), aid),
            ).rowcount:
                return None
            return self._alert(self._db.execute("SELECT * FROM alerts WHERE id = ?", (aid,)).fetchone())

    def alert_patient_ids(self) -> list[str]:
        with self._lock:
            return [r["patient_id"] for r in self._db.execute("SELECT DISTINCT patient_id FROM alerts ORDER BY patient_id")]

    def open_alert_ids(self, pid: str) -> set[str]:
        with self._lock:
            return {r["id"] for r in self._db.execute(
                "SELECT id FROM alerts WHERE patient_id = ? AND status = 'open'", (pid,)).fetchall()}

    # The clinic dashboard: readings with their IDs, and one reading's raw signal
    def readings(self, pid: str, since: datetime | None = None, limit: int = 5000) -> list[dict]:
        """The newest `limit` readings after `since`, oldest first, with the signal's source when it was kept."""
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM (SELECT s.*, w.source AS source, w.score_id IS NOT NULL AS has_raw FROM scores s "
                "LEFT JOIN raw_windows w ON w.score_id = s.id WHERE s.patient_id = ? AND s.at > ? "
                "ORDER BY s.at DESC, s.id DESC LIMIT ?) ORDER BY at, id",
                (pid, _iso(since) if since else "", limit)).fetchall()
        return [{"id": r["id"], "at": datetime.fromisoformat(r["at"]), "source": r["source"], "has_raw": bool(r["has_raw"]),
                 "result": self._point(r).result} for r in rows]

    def raw_window(self, pid: str, score_id: int) -> dict | None:
        with self._lock:
            r = self._db.execute(
                "SELECT s.*, w.source, w.sample_rate_hz, w.accel, w.gyro, w.heart_rate_bpm FROM scores s "
                "JOIN raw_windows w ON w.score_id = s.id WHERE s.id = ? AND s.patient_id = ?", (score_id, pid)).fetchone()
        if r is None:
            return None
        return {"id": r["id"], "patient_id": pid, "at": datetime.fromisoformat(r["at"]), "source": r["source"],
                "sample_rate_hz": r["sample_rate_hz"], "accel": unpack_xyz(r["accel"]),
                "gyro": unpack_xyz(r["gyro"]) if r["gyro"] else None, "heart_rate_bpm": r["heart_rate_bpm"],
                "result": self._point(r).result}

    # Guardian emergencies and the patient's last shared location (app/main.py `_watch_emergency`)
    def set_location(self, pid: str, loc: PatientLocation) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO locations(patient_id, latitude, longitude, accuracy_m, at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(patient_id) DO UPDATE SET latitude = excluded.latitude, longitude = excluded.longitude, "
                "accuracy_m = excluded.accuracy_m, at = excluded.at",
                (pid, loc.latitude, loc.longitude, loc.accuracy_m, _iso(loc.at)))

    def location(self, pid: str) -> PatientLocation | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM locations WHERE patient_id = ?", (pid,)).fetchone()
        return PatientLocation(latitude=r["latitude"], longitude=r["longitude"], accuracy_m=r["accuracy_m"],
                               at=datetime.fromisoformat(r["at"])) if r else None

    def add_emergency(self, pid: str, simulated: bool, started_at: datetime, last_seen_at: datetime, windows: int,
                      peak: float | None, hz: float | None) -> Emergency:
        eid = uuid.uuid4().hex[:12]
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO emergencies(id, patient_id, simulated, started_at, last_seen_at, tremor_windows, "
                "peak_score, dominant_hz) VALUES (?,?,?,?,?,?,?,?)",
                (eid, pid, int(simulated), _iso(started_at), _iso(last_seen_at), windows, peak, hz))
        return self.emergency(eid)

    def extend_emergency(self, eid: str, last_seen_at: datetime, windows: int, peak: float | None,
                         hz: float | None) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE emergencies SET last_seen_at = MAX(last_seen_at, ?), tremor_windows = MAX(tremor_windows, ?), "
                "peak_score = MAX(COALESCE(peak_score, 0), COALESCE(?, 0)), dominant_hz = COALESCE(?, dominant_hz) "
                "WHERE id = ?", (_iso(last_seen_at), windows, peak, hz, eid))

    def emergency(self, eid: str) -> Emergency | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM emergencies WHERE id = ?", (eid,)).fetchone()
        return self._emergency(r) if r else None

    def emergencies(self, pid: str, limit: int = 20) -> list[Emergency]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM emergencies WHERE patient_id = ? ORDER BY started_at DESC LIMIT ?",
                                    (pid, limit)).fetchall()
        return [self._emergency(r) for r in rows]

    def resolve_emergency(self, eid: str, state: str, by: str, reason: str | None = None,
                          note: str | None = None) -> Emergency | None:
        with self._lock, self._db:
            if not self._db.execute(
                "UPDATE emergencies SET state = ?, resolved_by = ?, reason = COALESCE(?, reason), "
                "note = COALESCE(?, note), resolved_at = ? WHERE id = ?",
                (state, by, reason, note, _iso(datetime.now(UTC)), eid)).rowcount:
                return None
        return self.emergency(eid)

    @staticmethod
    def _emergency(r: sqlite3.Row) -> Emergency:
        when = lambda k: datetime.fromisoformat(r[k]) if r[k] else None  # noqa: E731
        return Emergency(id=r["id"], patient_id=r["patient_id"], simulated=bool(r["simulated"]),
                         started_at=when("started_at"), last_seen_at=when("last_seen_at"),
                         tremor_windows=r["tremor_windows"], peak_score=r["peak_score"], dominant_hz=r["dominant_hz"],
                         state=r["state"], resolved_by=r["resolved_by"], reason=r["reason"], note=r["note"],
                         resolved_at=when("resolved_at"))

    # Accounts, sessions, guardian links and push tokens (app/auth.py)
    def add_account(self, email: str, role: str, password_hash: str, patient_id: str | None,
                    display_name: str | None = None) -> dict | None:
        """None if the email, or the patient id, already has an account."""
        aid = uuid.uuid4().hex[:16]
        with self._lock, self._db:
            if patient_id:
                self._db.execute("INSERT OR IGNORE INTO patients(id) VALUES (?)", (patient_id,))
            try:
                self._db.execute("INSERT INTO accounts(id, email, role, password_hash, patient_id, created_at, "
                                 "display_name) VALUES (?,?,?,?,?,?,?)",
                                 (aid, email, role, password_hash, patient_id, _iso(datetime.now(UTC)), display_name))
            except sqlite3.IntegrityError:
                return None
        return self.account(aid)

    def account(self, aid: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM accounts WHERE id = ?", (aid,)).fetchone()
        return dict(row) if row else None

    def account_by_email(self, email: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM accounts WHERE email = ?", (email,)).fetchone()
        return dict(row) if row else None

    def add_session(self, token_hash: str, aid: str, expires_at: datetime) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO sessions VALUES (?,?,?)", (token_hash, aid, _iso(expires_at)))

    def session_account(self, token_hash: str) -> dict | None:
        with self._lock:
            row = self._db.execute(
                "SELECT a.* FROM sessions s JOIN accounts a ON a.id = s.account_id "
                "WHERE s.token_hash = ? AND s.expires_at > ?", (token_hash, _iso(datetime.now(UTC)))).fetchone()
        return dict(row) if row else None

    def end_session(self, token_hash: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    def add_guardian_invite(self, code_hash: str, pid: str, expires_at: datetime) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO guardian_invites(code_hash, patient_id, expires_at) VALUES (?,?,?)",
                             (code_hash, pid, _iso(expires_at)))

    def use_guardian_invite(self, code_hash: str, guardian_id: str) -> str | None:
        """Links the guardian to the invite's patient. The patient id, or None if the code is wrong, used or old."""
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT patient_id FROM guardian_invites WHERE code_hash = ? AND used_by IS NULL AND expires_at > ?",
                (code_hash, _iso(datetime.now(UTC)))).fetchone()
            if not row:
                return None
            self._db.execute("UPDATE guardian_invites SET used_by = ? WHERE code_hash = ?", (guardian_id, code_hash))
            self._db.execute("INSERT OR IGNORE INTO guardian_links VALUES (?,?,?)",
                             (guardian_id, row["patient_id"], _iso(datetime.now(UTC))))
            return row["patient_id"]

    def guardian_patients(self, guardian_id: str) -> list[str]:
        with self._lock:
            return [r["patient_id"] for r in self._db.execute(
                "SELECT patient_id FROM guardian_links WHERE guardian_id = ? ORDER BY created_at", (guardian_id,))]

    def patient_guardians(self, pid: str) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(
                "SELECT a.id, a.email, l.created_at FROM guardian_links l JOIN accounts a ON a.id = l.guardian_id "
                "WHERE l.patient_id = ? ORDER BY l.created_at", (pid,))]

    def remove_guardian_link(self, guardian_id: str, pid: str) -> bool:
        with self._lock, self._db:
            return bool(self._db.execute("DELETE FROM guardian_links WHERE guardian_id = ? AND patient_id = ?",
                                         (guardian_id, pid)).rowcount)

    # Doctor shares: the patient's consent, given with a one-time code, for a set number of days; revocable.
    def add_doctor_invite(self, code_hash: str, pid: str, expires_at: datetime, access_days: int,
                          share_record: bool) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO doctor_invites(code_hash, patient_id, expires_at, access_days, share_record, "
                             "created_at) VALUES (?,?,?,?,?,?)",
                             (code_hash, pid, _iso(expires_at), access_days, int(share_record), _iso(datetime.now(UTC))))

    def use_doctor_invite(self, code_hash: str, doctor_id: str) -> str | None:
        """Grants the doctor access for the invite's days. The patient id, or None if the code is wrong, used or old."""
        now = datetime.now(UTC)
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT patient_id, access_days, share_record FROM doctor_invites "
                "WHERE code_hash = ? AND used_by IS NULL AND expires_at > ?", (code_hash, _iso(now))).fetchone()
            if not row:
                return None
            self._db.execute("UPDATE doctor_invites SET used_by = ? WHERE code_hash = ?", (doctor_id, code_hash))
            self._db.execute(
                "INSERT INTO doctor_shares VALUES (?,?,?,?,?,NULL) ON CONFLICT(doctor_id, patient_id) DO UPDATE SET "
                "granted_at = excluded.granted_at, expires_at = excluded.expires_at, "
                "share_record = excluded.share_record, revoked_at = NULL",
                (doctor_id, row["patient_id"], _iso(now), _iso(now + timedelta(days=row["access_days"])),
                 row["share_record"]))
            return row["patient_id"]

    def doctor_share(self, doctor_id: str, pid: str) -> dict | None:
        """The doctor's share for this patient if it is in force (not revoked, not expired)."""
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM doctor_shares WHERE doctor_id = ? AND patient_id = ? AND revoked_at IS NULL "
                "AND expires_at > ?", (doctor_id, pid, _iso(datetime.now(UTC)))).fetchone()
        return dict(row) if row else None

    def doctor_patients(self, doctor_id: str) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(
                "SELECT * FROM doctor_shares WHERE doctor_id = ? AND revoked_at IS NULL AND expires_at > ? "
                "ORDER BY granted_at DESC", (doctor_id, _iso(datetime.now(UTC))))]

    def patient_doctors(self, pid: str) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(
                "SELECT s.*, a.email, a.display_name FROM doctor_shares s JOIN accounts a ON a.id = s.doctor_id "
                "WHERE s.patient_id = ? AND s.revoked_at IS NULL AND s.expires_at > ? ORDER BY s.granted_at",
                (pid, _iso(datetime.now(UTC))))]

    def revoke_doctor_share(self, doctor_id: str, pid: str) -> bool:
        with self._lock, self._db:
            return bool(self._db.execute(
                "UPDATE doctor_shares SET revoked_at = ? WHERE doctor_id = ? AND patient_id = ? AND revoked_at IS NULL",
                (_iso(datetime.now(UTC)), doctor_id, pid)).rowcount)

    def add_push_token(self, aid: str, platform: str, token: str) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO push_tokens VALUES (?,?,?,?) ON CONFLICT(token) DO UPDATE SET "
                             "account_id = excluded.account_id, platform = excluded.platform",
                             (token, aid, platform, _iso(datetime.now(UTC))))

    def remove_push_token(self, aid: str, token: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM push_tokens WHERE token = ? AND account_id = ?", (token, aid))

    def guardian_push_tokens(self, pid: str) -> list[tuple[str, str]]:
        """(platform, token) for every device of every guardian linked to the patient."""
        with self._lock:
            return [(r["platform"], r["token"]) for r in self._db.execute(
                "SELECT t.platform, t.token FROM guardian_links l JOIN push_tokens t ON t.account_id = l.guardian_id "
                "WHERE l.patient_id = ?", (pid,))]

    @staticmethod
    def _alert(r: sqlite3.Row) -> Alert:
        d = dict(r)
        d.pop("created_at", None)
        return Alert(**d)

    def add_dose(self, pid: str, d: DoseEvent) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO patients(id) VALUES (?)", (pid,))
            self._db.execute(
                "INSERT INTO doses(patient_id, taken_at, label, tags) VALUES (?,?,?,?)",
                (pid, _iso(d.taken_at), d.label, json.dumps(d.tags)),
            )

    def points(self, pid: str, *, device_hash: str | None = None, archived: bool = False) -> list[TimelinePoint]:
        with self._lock:
            visibility = _ARCHIVED_SCORE if archived else "(p.score_id IS NULL OR p.device_hash = ?)"
            params = _archive_times() if archived else (device_hash,)
            rows = self._db.execute(
                f"SELECT s.* FROM scores s LEFT JOIN phone_scores p ON p.score_id = s.id "
                f"WHERE s.patient_id = ? AND {visibility} ORDER BY s.at, s.id", (pid, *params),
            ).fetchall()
        return [self._point(r) for r in rows]

    def latest_live_phone_reading(self, pid: str, device_hash: str) -> LivePhoneReading | None:
        with self._lock:
            row = self._db.execute(
                "SELECT s.*, w.sample_rate_hz, w.n FROM scores s JOIN phone_scores p ON p.score_id = s.id "
                "JOIN raw_windows w ON w.score_id = s.id "
                "WHERE s.patient_id = ? AND p.device_hash = ? AND w.source = 'phone' "
                "ORDER BY s.at DESC, s.id DESC LIMIT 1",
                (pid, device_hash),
            ).fetchone()
        if row is None:
            return None
        point = self._point(row)
        return LivePhoneReading(at=point.at, result=point.result, sample_rate_hz=row["sample_rate_hz"], sample_count=row["n"])

    def live_phone_days(self, pid: str, device_hash: str, start: date, end: date) -> list[LivePhoneDay]:
        with self._lock:
            rows = self._db.execute(
                "WITH readings AS ("
                "SELECT substr(s.at, 1, 10) AS day, CASE WHEN s.status = 'ok' THEN s.tremor_score END AS score "
                "FROM scores s JOIN phone_scores p ON p.score_id = s.id "
                "JOIN raw_windows w ON w.score_id = s.id "
                "WHERE s.patient_id = ? AND p.device_hash = ? AND w.source = 'phone' AND s.at >= ? AND s.at < ?"
                ") SELECT day, count(*) AS windows, count(score) AS scored_windows, avg(score) AS average_score, "
                "min(score) AS min_score, max(score) AS max_score FROM readings GROUP BY day ORDER BY day",
                (pid, device_hash, start.isoformat(), end.isoformat()),
            ).fetchall()
        return [LivePhoneDay(**dict(row)) for row in rows]

    def history(self, pid: str, since: datetime | None = None) -> list[TimelinePoint]:
        """Every scored watch window of a patient, whichever phone relayed it, oldest first. For monitoring.

        Phone tests are left out: they are on-demand checks, not continuous wear.
        """
        with self._lock:
            rows = self._db.execute(
                "SELECT s.* FROM scores s LEFT JOIN raw_windows w ON w.score_id = s.id "
                "WHERE s.patient_id = ? AND s.at >= ? AND (w.source IS NULL OR w.source = 'watch') ORDER BY s.at, s.id",
                (pid, _iso(since) if since else ""),
            ).fetchall()
        return [self._point(r) for r in rows]

    @staticmethod
    def _point(r: sqlite3.Row) -> TimelinePoint:
        return TimelinePoint(
            at=datetime.fromisoformat(r["at"]),
            result=ScoreResult(
                status=r["status"], reason=r["reason"], activity=r["activity"],
                tremor_score=r["tremor_score"], band_low=r["band_low"],
                band_high=r["band_high"], dominant_hz=r["dominant_hz"],
            ),
        )

    def live_point(self, pid: str, token_hash: str) -> TimelinePoint | None:
        with self._lock:
            cutoff, now = _archive_times()
            row = self._db.execute(
                "SELECT s.* FROM links l JOIN live_devices d ON d.link_id = l.id "
                "JOIN phone_scores p ON p.device_hash = d.device_hash JOIN scores s ON s.id = p.score_id "
                "WHERE l.patient_id = ? AND l.token_hash = ? AND s.patient_id = l.patient_id AND p.link_id IS NOT NULL "
                "AND l.state = 'active' AND l.expires_at > ? AND s.at > ? ORDER BY s.at DESC, s.id DESC LIMIT 1",
                (pid, token_hash, now, cutoff),
            ).fetchone()
        return self._point(row) if row else None

    def doses(self, pid: str) -> list[DoseEvent]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM doses WHERE patient_id = ? ORDER BY taken_at, id", (pid,)).fetchall()
        return [
            DoseEvent(taken_at=datetime.fromisoformat(r["taken_at"]), label=r["label"], tags=json.loads(r["tags"]))
            for r in rows
        ]

    def add_episode(self, pid: str, manual: bool) -> str:
        eid = uuid.uuid4().hex
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO calm_episodes(id, patient_id, at, manual) VALUES (?,?,?,?)",
                (eid, pid, _iso(datetime.now(UTC)), int(manual)),
            )
        return eid

    def episodes_since(self, pid: str, since: datetime) -> int:
        with self._lock:
            return self._db.execute(
                "SELECT COUNT(*) FROM calm_episodes WHERE patient_id = ? AND at >= ?", (pid, _iso(since))
            ).fetchone()[0]

    def set_outcome(self, pid: str, o: CalmOutcome) -> bool:
        hr = None if o.heart_rate_settled is None else int(o.heart_rate_settled)
        with self._lock, self._db:
            cur = self._db.execute(
                "UPDATE calm_episodes SET tremor_settled = ?, heart_rate_settled = ? WHERE id = ? AND patient_id = ?",
                (int(o.tremor_settled), hr, o.episode_id, pid),
            )
        return cur.rowcount > 0

    def uncertain(self, limit: int = 50, min_width: float = 10.0, pid: str | None = None, *, archived: bool = False) -> list[ReviewItem]:
        """Good scores with a wide confidence band that no neurologist has reviewed yet, widest first."""
        with self._lock:
            visibility = _ARCHIVED_SCORE if archived else "p.score_id IS NULL"
            rows = self._db.execute(
                "SELECT s.* FROM scores s LEFT JOIN reviews r ON r.score_id = s.id "
                "LEFT JOIN phone_scores p ON p.score_id = s.id "
                "WHERE s.status = 'ok' AND r.score_id IS NULL AND s.band_high - s.band_low >= ? "
                f"AND (? IS NULL OR s.patient_id = ?) AND {visibility} "
                "ORDER BY s.band_high - s.band_low DESC, s.id LIMIT ?",
                (min_width, pid, pid, *(_archive_times() if archived else ()), limit),
            ).fetchall()
        return [
            ReviewItem(
                id=str(r["id"]), patient_id=r["patient_id"], at=datetime.fromisoformat(r["at"]),
                result=ScoreResult(
                    status=r["status"], reason=r["reason"], activity=r["activity"],
                    tremor_score=r["tremor_score"], band_low=r["band_low"],
                    band_high=r["band_high"], dominant_hz=r["dominant_hz"],
                ),
            )
            for r in rows
        ]

    def add_review(self, score_id: int, v: ReviewVerdict, *, pid: str | None = None) -> bool:
        with self._lock, self._db:
            visibility = _ARCHIVED_SCORE if pid is not None else "p.score_id IS NULL"
            if self._db.execute(
                "SELECT 1 FROM scores s LEFT JOIN phone_scores p ON p.score_id = s.id "
                f"WHERE s.id = ? AND (? IS NULL OR s.patient_id = ?) AND {visibility}",
                (score_id, pid, pid, *(_archive_times() if pid is not None else ())),
            ).fetchone() is None:
                return False
            self._db.execute(
                "INSERT OR REPLACE INTO reviews(score_id, label, note, at) VALUES (?,?,?,?)",
                (score_id, v.label, v.note, _iso(datetime.now(UTC))),
            )
        return True

    def add_consent(self, pid: str) -> str:
        cid = uuid.uuid4().hex
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO consents(id, patient_id, granted_at) VALUES (?,?,?)",
                (cid, pid, _iso(datetime.now(UTC))),
            )
        return cid

    def revoke_consent(self, pid: str, cid: str) -> bool:
        with self._lock, self._db:
            cur = self._db.execute(
                "UPDATE consents SET revoked_at = ? WHERE id = ? AND patient_id = ? AND revoked_at IS NULL",
                (_iso(datetime.now(UTC)), cid, pid),
            )
        return cur.rowcount > 0

    def consent_active(self, pid: str, cid: str) -> bool:
        with self._lock:
            return self._db.execute(
                "SELECT 1 FROM consents WHERE id = ? AND patient_id = ? AND revoked_at IS NULL", (cid, pid)
            ).fetchone() is not None

    def add_export(self, digest: str, pid: str, fmt: str, signed_at: datetime, signature: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO exports(digest, patient_id, fmt, signed_at, signature) VALUES (?,?,?,?,?)",
                (digest, pid, fmt, _iso(signed_at), signature),
            )

    def get_export(self, digest: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM exports WHERE digest = ?", (digest,)).fetchone()
        return dict(row) if row else None

    def add_audit(self, pid: str, action: str, consent_id: str | None = None, fmt: str | None = None, digest: str | None = None) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO audit(at, patient_id, action, consent_id, fmt, digest) VALUES (?,?,?,?,?,?)",
                (_iso(datetime.now(UTC)), pid, action, consent_id, fmt, digest),
            )

    def audit(self, pid: str) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM audit WHERE patient_id = ? ORDER BY id", (pid,)).fetchall()
        return [dict(r) for r in rows]

    # ---- doctor access links. Only hashes of codes, secrets and tokens are stored.
    def create_link(self, pid: str, doctor_name: str, code_hash: str, claim_hash: str, expires_at: datetime) -> str:
        lid = uuid.uuid4().hex
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO patients(id) VALUES (?)", (pid,))
            self._db.execute(
                "INSERT INTO links(id, patient_id, doctor_name, code_hash, claim_hash, state, created_at, expires_at) "
                "VALUES (?,?,?,?,?,'pending',?,?)",
                (lid, pid, doctor_name, code_hash, claim_hash, _iso(datetime.now(UTC)), _iso(expires_at)),
            )
        return lid

    def link(self, lid: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM links WHERE id = ?", (lid,)).fetchone()
        return dict(row) if row else None

    def pending_link(self, pid: str) -> dict | None:
        """The newest request for this patient that is still waiting for the patient."""
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM links WHERE patient_id = ? AND state = 'pending' ORDER BY created_at DESC, rowid DESC LIMIT 1", (pid,)
            ).fetchone()
        return dict(row) if row else None

    def set_link(self, lid: str, **cols) -> None:
        assert set(cols) <= {"state", "attempts", "patient_hash", "token_hash", "consent_id", "expires_at"}
        if "expires_at" in cols:
            cols["expires_at"] = _iso(cols["expires_at"])
        with self._lock, self._db:
            self._db.execute(f"UPDATE links SET {', '.join(f'{k} = ?' for k in cols)} WHERE id = ?", (*cols.values(), lid))

    def record_link_attempt(self, lid: str, attempts: int, patient_hash: str | None, record: str | None,
                            device_hash: str | None = None) -> bool:
        with self._lock, self._db:
            state = "patient_approved" if patient_hash else "pending"
            updated = self._db.execute(
                "UPDATE links SET attempts = attempts + 1, state = ?, patient_hash = ? "
                "WHERE id = ? AND state = 'pending' AND attempts = ? AND expires_at > ?",
                (state, patient_hash, lid, attempts, _iso(datetime.now(UTC))),
            ).rowcount
            if updated and record is not None:
                self._db.execute("INSERT INTO link_records(link_id, body) VALUES (?, ?)", (lid, record))
            if updated and patient_hash and device_hash:
                self._db.execute("INSERT INTO live_devices VALUES (?, ?)", (lid, device_hash))
            return bool(updated)

    def confirm_link(self, lid: str, pid: str, token_hash: str, expires_at: datetime) -> str | None:
        cid = uuid.uuid4().hex
        with self._lock, self._db:
            now = _iso(datetime.now(UTC))
            updated = self._db.execute(
                "UPDATE links SET state = 'active', token_hash = ?, consent_id = ?, expires_at = ? "
                "WHERE id = ? AND state = 'patient_approved' AND expires_at > ?",
                (token_hash, cid, _iso(expires_at), lid, now),
            ).rowcount
            if not updated:
                return None
            self._db.execute("INSERT INTO consents(id, patient_id, granted_at) VALUES (?, ?, ?)", (cid, pid, now))
            self._db.execute(
                "UPDATE phone_scores SET link_id = ? WHERE link_id IS NULL "
                "AND device_hash = (SELECT device_hash FROM live_devices WHERE link_id = ?) "
                "AND score_id IN (SELECT id FROM scores WHERE patient_id = ?)", (lid, lid, pid),
            )
            record = self._db.execute("SELECT body FROM link_records WHERE link_id = ?", (lid,)).fetchone()
            if record:
                self._write_record(pid, record["body"], now)
            return cid

    def revoke_link(self, lid: str) -> str | None:
        with self._lock, self._db:
            self._db.execute("UPDATE links SET state = 'revoked' WHERE id = ?", (lid,))
            row = self._db.execute("SELECT consent_id FROM links WHERE id = ?", (lid,)).fetchone()
            cid = row["consent_id"] if row else None
            if cid:
                self._db.execute(
                    "UPDATE consents SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                    (_iso(datetime.now(UTC)), cid),
                )
            self._db.execute("DELETE FROM link_records WHERE link_id = ?", (lid,))
            return cid

    def active_link(self, pid: str, token_hash: str) -> dict | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM links WHERE patient_id = ? AND token_hash = ? AND state = 'active' AND expires_at > ?",
                (pid, token_hash, _iso(datetime.now(UTC))),
            ).fetchone()
        return dict(row) if row else None

    def set_record(self, pid: str, body_json: str) -> None:
        with self._lock, self._db:
            self._write_record(pid, body_json, _iso(datetime.now(UTC)))

    def _write_record(self, pid: str, body_json: str, now: str) -> None:
        self._db.execute(
            "INSERT INTO records(patient_id, body, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(patient_id) DO UPDATE SET body = excluded.body, updated_at = excluded.updated_at",
            (pid, body_json, now),
        )

    def record(self, pid: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT body FROM records WHERE patient_id = ?", (pid,)).fetchone()
        return row["body"] if row else None

    def set_link_record(self, lid: str, body_json: str) -> bool:
        with self._lock, self._db:
            now = _iso(datetime.now(UTC))
            link = self._db.execute(
                "SELECT patient_id, state FROM links WHERE id = ? AND state IN ('patient_approved', 'active') AND expires_at > ?",
                (lid, now),
            ).fetchone()
            if link is None:
                return False
            if link["state"] == "active":
                self._write_record(link["patient_id"], body_json, now)
            else:
                self._db.execute(
                    "INSERT INTO link_records(link_id, body) VALUES (?, ?) "
                    "ON CONFLICT(link_id) DO UPDATE SET body = excluded.body", (lid, body_json),
                )
            return True

    def link_record(self, lid: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT body FROM link_records WHERE link_id = ?", (lid,)).fetchone()
        return row["body"] if row else None
