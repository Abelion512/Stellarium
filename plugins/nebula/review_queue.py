"""Bounded local queue of redaction candidates for human review.

The guard masks values in memory only; this module is the one place that writes
a candidate to disk so a person can confirm or reject it later. It is not a
restore map: no token resolves from it and the guard never reads it back.

``record`` runs on the request path, so every failure is silent by design: a
read-only home, a full disk or a bad override must never raise into the host or
hold a request back. Bounds come first, then detail:

- one JSONL file, mode 0600 inside a 0700 directory;
- at most ``MAX_RECORDS`` records and ``MAX_BYTES`` bytes; at a cap a new
  candidate is dropped, never written over an older one;
- one record per (rule, value) pair;
- ``purge`` and ``purge_session`` rewrite the file without the dropped records.

Set ``NEBULA_REVIEW_DIR`` to move the queue; tests point it at a temporary
directory so a suite run never touches a real home.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import os
import threading
import time
from pathlib import Path

MAX_RECORDS = 200
MAX_BYTES = 512 * 1024
MAX_SPAN = 512
MAX_CONTEXT = 200
MAX_TTL_HOURS = 168
DIR_MODE = 0o700
FILE_MODE = 0o600
ENV_DIR = "NEBULA_REVIEW_DIR"
ENV_TTL = "NEBULA_REVIEW_TTL_HOURS"


class _State:
    """Per-path cache so the file is read once, not once per candidate."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.path: str | None = None
        self.seen: set[tuple[str, str]] = set()
        self.count = 0
        self.size = 0


_STATE = _State()


def queue_path() -> Path:
    """Absolute path of the queue file, from ``NEBULA_REVIEW_DIR`` or the Hermes home."""
    override = os.environ.get(ENV_DIR)
    if override:
        return Path(override).expanduser() / "queue.jsonl"
    home = os.environ.get("HERMES_HOME") or "~/.hermes"
    return Path(home).expanduser() / "nebula" / "review" / "queue.jsonl"


def _read(path: Path) -> list[dict]:
    """Every parseable record in the file; unreadable or corrupt lines are skipped."""
    try:
        raw = path.read_bytes()
    except OSError:
        return []
    rows = []
    for line in raw.splitlines():
        try:
            row = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _load(path: Path) -> None:
    """Fill the cache for ``path`` if it was not loaded yet."""
    if _STATE.path == str(path):
        return
    rows = _read(path)
    _STATE.seen = {
        (str(row.get("rule", "")), str(row.get("value_sha256", ""))) for row in rows
    }
    _STATE.count = len(rows)
    try:
        _STATE.size = path.stat().st_size
    except OSError:
        _STATE.size = 0
    _STATE.path = str(path)


def _write(path: Path, rows: list[dict]) -> None:
    """Replace the file atomically, keeping owner-only permissions."""
    payload = "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows
    )
    temp = path.with_name(path.name + ".tmp")
    handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, FILE_MODE)
    try:
        os.write(handle, payload.encode("utf-8"))
    finally:
        os.close(handle)
    os.replace(temp, path)


def _record_id(rule: str, digest: str) -> str:
    return hashlib.sha256(f"{rule}\x00{digest}".encode("utf-8")).hexdigest()[:16]


def record(
    *,
    kind: str,
    rule: str,
    value: str,
    context: str = "",
    field: str = "",
    session: str = "",
) -> str | None:
    """Append one candidate to the queue and return its id, or None when nothing was written.

    Drops (returns None) when the value is not a bounded string, when the same
    rule already recorded this value, or when a cap is reached.
    """
    try:
        if not isinstance(value, str) or not value or len(value) > MAX_SPAN:
            return None
        path = queue_path()
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
        with _STATE.lock:
            _load(path)
            key = (str(rule), digest)
            if key in _STATE.seen or _STATE.count >= MAX_RECORDS:
                return None
            record_id = _record_id(str(rule), digest)
            row = {
                "id": record_id,
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "kind": str(kind),
                "rule": str(rule),
                "span": value,
                "value_sha256": digest,
                "context": str(context)[:MAX_CONTEXT],
                "field": str(field)[:64],
                "session": str(session)[:64],
            }
            line = json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
            encoded = line.encode("utf-8")
            if _STATE.size + len(encoded) > MAX_BYTES:
                return None
            path.parent.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
            created = not path.exists()
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, FILE_MODE)
            try:
                os.write(handle, encoded)
            finally:
                os.close(handle)
            if created:
                os.chmod(path, FILE_MODE)
            _STATE.seen.add(key)
            _STATE.count += 1
            _STATE.size += len(encoded)
            return record_id
    except Exception:  # the request path must never fail because of the queue
        return None


def purge(record_id: str) -> int:
    """Drop one record, the verdict path; returns how many records were removed."""
    try:
        with _STATE.lock:
            path = queue_path()
            rows = _read(path)
            keep = [row for row in rows if row.get("id") != record_id]
            if len(keep) == len(rows):
                return 0
            _write(path, keep)
            _STATE.path = None
            return len(rows) - len(keep)
    except Exception:
        return 0


def purge_session(session: str) -> int:
    """Drop every record from one session, called when the host ends that session."""
    try:
        if not session:
            return 0
        with _STATE.lock:
            path = queue_path()
            rows = _read(path)
            keep = [row for row in rows if row.get("session") != session]
            if len(keep) == len(rows):
                return 0
            _write(path, keep)
            _STATE.path = None
            return len(rows) - len(keep)
    except Exception:
        return 0


def ttl_seconds() -> int:
    """Record lifetime in seconds, from ``NEBULA_REVIEW_TTL_HOURS`` or one week."""
    try:
        hours = int(os.environ.get(ENV_TTL, MAX_TTL_HOURS))
    except (TypeError, ValueError):
        hours = MAX_TTL_HOURS
    return max(0, hours) * 3600


def _age(row: dict) -> float:
    """Seconds since the record was written; 0.0 when its stamp is unusable."""
    try:
        stamp = calendar.timegm(time.strptime(str(row.get("ts", "")), "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, time.time() - stamp)


def records(limit: int | None = None) -> list[dict]:
    """Queue rows in the order they were written, for the reader.

    File order is insertion order because the file is append-only; sorting by
    ``ts`` would reorder candidates written in the same second. A corrupt line
    is skipped, never raised.
    """
    try:
        rows = [row for row in _read(queue_path()) if row.get("id")]
    except Exception:
        return []
    if limit is not None:
        try:
            rows = rows[: max(0, int(limit))]
        except (TypeError, ValueError):
            return []
    return rows


def purge_expired(ttl: int | None = None) -> int:
    """Drop records older than the TTL; returns how many were removed.

    This is what keeps a crash from leaving values on disk forever: step 1 only
    purged on verdict and at session end.
    """
    try:
        limit = ttl_seconds() if ttl is None else max(0, int(ttl))
        if not limit:
            return 0
        with _STATE.lock:
            path = queue_path()
            rows = _read(path)
            keep = [row for row in rows if _age(row) <= limit]
            if len(keep) == len(rows):
                return 0
            _write(path, keep)
            _STATE.path = None
            return len(rows) - len(keep)
    except Exception:
        return 0


def restore(row: dict) -> bool:
    """Put a purged record back, for undo; the same caps and dedupe still apply."""
    try:
        if not isinstance(row, dict) or not row.get("id"):
            return False
        if not isinstance(row.get("span"), str):
            return False
        with _STATE.lock:
            path = queue_path()
            rows = _read(path)
            if any(existing.get("id") == row.get("id") for existing in rows):
                return True
            if len(rows) >= MAX_RECORDS:
                return False
            line = json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
            encoded = line.encode("utf-8")
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            if size + len(encoded) > MAX_BYTES:
                return False
            path.parent.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
            created = not path.exists()
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, FILE_MODE)
            try:
                os.write(handle, encoded)
            finally:
                os.close(handle)
            if created:
                os.chmod(path, FILE_MODE)
            _STATE.path = None
            return True
    except Exception:
        return False
