"""Bounded local queue of redaction candidates for human review.

The guard masks values in memory only; this module is the one place that writes
a candidate to disk so a person can confirm or reject it later. It is not a
restore map: no token resolves from it and the guard never reads it back.

``record`` runs on the request path, so every failure is silent by design: a
read-only home, a full disk or a bad override must never raise into the host or
hold a request back. A dropped candidate is logged, rate limited, because a
silent audit gap is worse than a loud one.

Bounds come first, then detail:

- one JSONL file, mode 0600 inside a 0700 directory, enforced on every write so
  a file created by something else does not keep its wider mode;
- at most ``MAX_RECORDS`` records and ``MAX_BYTES`` bytes; at a cap a new
  candidate is dropped, never written over an older one;
- one record per (rule, value, session) pair;
- every write, purge and rewrite happens under an exclusive lock on a sibling
  ``.lock`` file, so the guard and the review UI cannot interleave a rewrite
  with an append;
- expired records are dropped on the way in, not only when a reviewer loads the
  cards, so a queue nobody opens cannot fill with dead rows;
- ``purge`` and ``purge_session`` rewrite the file without the dropped records.

Set ``NEBULA_REVIEW_DIR`` to move the queue; tests point it at a temporary
directory so a suite run never touches a real home.
"""

from __future__ import annotations

import calendar
import contextlib
import fcntl
import hashlib
import json
import logging
import math
import os
import threading
import time
from pathlib import Path

MAX_RECORDS = 200
MAX_BYTES = 512 * 1024
MAX_SPAN = 512
MAX_CONTEXT = 200
MAX_TTL_HOURS = 168
MAX_PENDING = 64
DIR_MODE = 0o700
FILE_MODE = 0o600
ENV_DIR = "NEBULA_REVIEW_DIR"
ENV_TTL = "NEBULA_REVIEW_TTL_HOURS"
WARN_EVERY_SECONDS = 60.0

_LOG = logging.getLogger(__name__)
_WARN_LOCK = threading.Lock()
_WARN_STATE = {"at": 0.0}


def queue_path() -> Path:
    """Absolute path of the queue file, from ``NEBULA_REVIEW_DIR`` or the Hermes home."""
    override = os.environ.get(ENV_DIR)
    if override:
        return Path(override).expanduser() / "queue.jsonl"
    home = os.environ.get("HERMES_HOME") or "~/.hermes"
    return Path(home).expanduser() / "nebula" / "review" / "queue.jsonl"


def _warn(reason: str) -> None:
    """Log a dropped candidate at most once a minute; the request path stays quiet otherwise."""
    with _WARN_LOCK:
        now = time.monotonic()
        if now - _WARN_STATE["at"] < WARN_EVERY_SECONDS:
            return
        _WARN_STATE["at"] = now
    _LOG.warning("nebula review queue: %s; candidate not recorded", reason)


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


def _write_all(handle: int, data: bytes) -> None:
    """Write every byte; a short write is an error, never a truncated record."""
    view = memoryview(data)
    while view:
        written = os.write(handle, view)
        if written <= 0:
            raise OSError("short write")
        view = view[written:]


def _secure(handle: int, path: Path) -> None:
    """Owner-only on the file and its directory, whatever mode they already had."""
    try:
        os.fchmod(handle, FILE_MODE)
    except OSError:
        pass
    try:
        os.chmod(path.parent, DIR_MODE)
    except OSError:
        pass


def _write(path: Path, rows: list[dict]) -> None:
    """Replace the file atomically, keeping owner-only permissions."""
    payload = "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows
    )
    temp = path.with_name(path.name + ".tmp")
    handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, FILE_MODE)
    try:
        _secure(handle, temp)
        _write_all(handle, payload.encode("utf-8"))
    finally:
        os.close(handle)
    os.replace(temp, path)
    try:
        os.chmod(path, FILE_MODE)
    except OSError:
        pass


@contextlib.contextmanager
def _locked(path: Path):
    """Hold an exclusive lock on the queue's sibling lock file for one operation."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
    try:
        os.chmod(path.parent, DIR_MODE)
    except OSError:
        pass
    lock_path = path.with_name(path.name + ".lock")
    handle = os.open(lock_path, os.O_WRONLY | os.O_CREAT, FILE_MODE)
    try:
        _secure(handle, lock_path)
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(handle, fcntl.LOCK_UN)
        finally:
            os.close(handle)


def _record_id(rule: str, digest: str, session: str) -> str:
    return hashlib.sha256(f"{rule}\x00{digest}\x00{session}".encode("utf-8")).hexdigest()[:16]


def _append_json(path: Path, row: dict) -> None:
    """Append one JSON row; a separate path from the queue's atomic rewrite on purpose."""
    line = json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, FILE_MODE)
    try:
        _secure(handle, path)
        _write_all(handle, line.encode("utf-8"))
    finally:
        os.close(handle)


def _pending_path() -> Path:
    """Where session purges that could not finish are written down, beside the queue."""
    return queue_path().with_name("pending.jsonl")


def _purge_id(path: Path, record_id: str) -> int:
    """Drop one record by id; the caller holds the lock."""
    rows = _read(path)
    keep = [row for row in rows if row.get("id") != record_id]
    if len(keep) == len(rows):
        return 0
    _write(path, keep)
    return len(rows) - len(keep)


def _purge_rows(path: Path, session: str) -> int:
    """Drop one session's rows; the caller holds the lock."""
    rows = _read(path)
    keep = [row for row in rows if row.get("session") != session]
    if len(keep) == len(rows):
        return 0
    _write(path, keep)
    return len(rows) - len(keep)


def _forget_pending(pending_path: Path, session: str) -> None:
    """Remove one nonce from the pending list; the caller holds the lock."""
    rows = [row for row in _read(pending_path) if row.get("session") != session]
    if not rows:
        try:
            pending_path.unlink()
        except OSError:
            pass
        return
    _write(pending_path, rows)


def _position(row: dict, fallback: int) -> float:
    """Sort key for one row: its recorded position, or its file index when unusable."""
    try:
        raw = row.get("pos", fallback)
        if isinstance(raw, bool):
            # JSON true is not a position: float(True) would put the row first.
            raise TypeError("bool position")
        value = float(raw)
    except (TypeError, ValueError, OverflowError):
        # A hand-edited pos can be a 401-digit integer, which float() refuses to convert.
        return float(fallback)
    return value if math.isfinite(value) else float(fallback)


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def ttl_seconds() -> int:
    """Record lifetime in seconds, from ``NEBULA_REVIEW_TTL_HOURS``, capped at one week."""
    try:
        hours = int(os.environ.get(ENV_TTL, MAX_TTL_HOURS))
    except (TypeError, ValueError):
        hours = MAX_TTL_HOURS
    return max(0, min(hours, MAX_TTL_HOURS)) * 3600


def _age(row: dict) -> float:
    """Seconds since the record was written; infinite when its stamp is unusable.

    An unreadable stamp must not read as "just written": that is what would keep a
    hand-edited or restored row on disk forever.
    """
    try:
        stamp = calendar.timegm(time.strptime(str(row.get("ts", "")), "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return float("inf")
    return max(0.0, time.time() - stamp)


def _drop_expired(rows: list[dict], ttl: int | None = None) -> list[dict]:
    """Rows still inside the TTL; an unparsable stamp counts as expired."""
    limit = ttl_seconds() if ttl is None else max(0, int(ttl))
    if not limit:
        return rows
    return [row for row in rows if _age(row) <= limit]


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
    rule already recorded this value in this session, or when a cap is reached.
    """
    try:
        flush_pending()
        if not isinstance(value, str) or not value or len(value) > MAX_SPAN:
            _warn("candidate longer than the span limit")
            return None
        path = queue_path()
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
        with _locked(path):
            rows = _read(path)
            live = _drop_expired(rows)
            if len(live) != len(rows):
                _write(path, live)
                rows = live
            key = (str(rule), digest, str(session)[:64])
            if any((str(row.get("rule", "")), str(row.get("value_sha256", "")),
                    str(row.get("session", ""))) == key for row in rows):
                return None
            if len(rows) >= MAX_RECORDS:
                _warn("queue is at the record cap")
                return None
            record_id = _record_id(str(rule), digest, str(session)[:64])
            row = {
                "id": record_id,
                "pos": len(rows),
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
            if _size(path) + len(encoded) > MAX_BYTES:
                _warn("queue is at the byte cap")
                return None
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, FILE_MODE)
            try:
                _secure(handle, path)
                _write_all(handle, encoded)
            finally:
                os.close(handle)
            return record_id
    except Exception as error:  # the request path must never fail because of the queue
        _warn("write failed ({0})".format(type(error).__name__))
        return None


def defer_record(record_id: str) -> bool:
    """Write one record purge down so a failed rewrite can be retried by id.

    A rollback knows the exact ids it staged, so it defers those and not the whole
    session: the rows the session staged before the snapshot stay where they are.
    """
    try:
        if not record_id:
            return False
        with _locked(queue_path()):
            pending_path = _pending_path()
            rows = [row for row in _read(pending_path) if row.get("session") or row.get("record")]
            if any(row.get("record") == record_id for row in rows):
                return True
            rows.append({"record": record_id})
            if len(rows) > MAX_PENDING:
                _write(pending_path, rows[-MAX_PENDING:])
            else:
                _append_json(pending_path, {"record": record_id})
            return True
    except Exception:
        return False


def defer_purge(session: str) -> bool:
    """Write a session purge down so it survives a failed rewrite and can be retried.

    Called from the guard's close path: the session object is about to be dropped, so
    the nonce is the only thing left that can find those rows again.
    """
    try:
        if not session:
            return False
        with _locked(queue_path()):
            pending_path = _pending_path()
            rows = [row for row in _read(pending_path) if row.get("session")]
            if any(row.get("session") == session for row in rows):
                return True
            rows.append({"session": session})
            if len(rows) > MAX_PENDING:
                _write(pending_path, rows[-MAX_PENDING:])
            else:
                # An append, not a rewrite: the queue's own rewrite is what just failed.
                _append_json(pending_path, {"session": session})
            return True
    except Exception:
        return False


def flush_pending() -> int:
    """Retry the deferred session purges, oldest first; returns how many finished.

    The trigger is ``record``, ``purge``, ``purge_expired`` and the next ``close``.
    ``restore`` is deliberately not one: an undone row whose session purge is still
    pending belongs to a session that is ending, and flushing there would delete it
    again straight away.
    """
    try:
        with _locked(queue_path()):
            pending_path = _pending_path()
            pending = [row for row in _read(pending_path) if row.get("session") or row.get("record")]
            if not pending:
                return 0
            queue = queue_path()
            finished = 0
            remaining = []
            for entry in pending:
                try:
                    if entry.get("record"):
                        _purge_id(queue, entry["record"])
                    else:
                        _purge_rows(queue, entry["session"])
                    finished += 1
                except Exception:
                    remaining.append({"record": entry["record"]} if entry.get("record")
                                     else {"session": entry["session"]})
            if remaining:
                _write(pending_path, remaining)
            else:
                try:
                    pending_path.unlink()
                except OSError:
                    pass
            return finished
    except Exception:
        return 0


def purge(record_id: str) -> int:
    """Drop one record; returns how many were removed, or -1 when the rewrite failed.

    The -1 matters: a caller rolling a request back cannot tell "not there" from
    "could not write" by a 0, and a silent failure leaves a value on disk.
    """
    try:
        flush_pending()
        with _locked(queue_path()):
            path = queue_path()
            rows = _read(path)
            keep = [row for row in rows if row.get("id") != record_id]
            if len(keep) == len(rows):
                return 0
            _write(path, keep)
            return len(rows) - len(keep)
    except Exception:
        return -1


def purge_session(session: str) -> int:
    """Drop every record from one session, called when the host ends that session.

    A rewrite that fails leaves the nonce in the pending list instead of losing it
    with the session object, so the next queue operation finishes the job.
    """
    if not session:
        return 0
    try:
        with _locked(queue_path()):
            removed = _purge_rows(queue_path(), session)
            _forget_pending(_pending_path(), session)
            return removed
    except Exception:
        defer_purge(session)
        return 0


def purge_expired(ttl: int | None = None) -> int:
    """Drop records older than the TTL; returns how many were removed.

    This is what keeps a crash from leaving values on disk forever, and it runs on
    the write path too, so a queue nobody opens still cannot fill with dead rows.
    """
    try:
        flush_pending()
        limit = ttl_seconds() if ttl is None else max(0, int(ttl))
        if not limit:
            return 0
        with _locked(queue_path()):
            path = queue_path()
            rows = _read(path)
            keep = _drop_expired(rows, limit)
            if len(keep) == len(rows):
                return 0
            _write(path, keep)
            return len(rows) - len(keep)
    except Exception:
        return 0


def records(limit: int | None = None) -> list[dict]:
    """Queue rows in the order they were written, for the reader.

    ``pos`` carries the original position, so an undone verdict comes back where it
    was instead of at the end. Rows written before ``pos`` existed fall back to file
    order. A corrupt line is skipped, never raised.
    """
    try:
        rows = [row for row in _read(queue_path()) if row.get("id")]
        # A hand-edited or restored row can carry a non-numeric pos; it must not raise.
        rows = sorted(enumerate(rows), key=lambda pair: (_position(pair[1], pair[0]), pair[0]))
    except Exception:
        return []
    ordered = [row for _, row in rows]
    if limit is not None:
        try:
            ordered = ordered[: max(0, int(limit))]
        except (TypeError, ValueError):
            return []
    return ordered


def restore(row: dict) -> bool:
    """Put a purged record back, for undo; the same caps and dedupe still apply."""
    try:
        if not isinstance(row, dict) or not row.get("id"):
            return False
        if not isinstance(row.get("span"), str):
            return False
        with _locked(queue_path()):
            path = queue_path()
            rows = _read(path)
            if any(existing.get("id") == row.get("id") for existing in rows):
                return True
            if len(rows) >= MAX_RECORDS:
                return False
            line = json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
            encoded = line.encode("utf-8")
            if _size(path) + len(encoded) > MAX_BYTES:
                return False
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, FILE_MODE)
            try:
                _secure(handle, path)
                _write_all(handle, encoded)
            finally:
                os.close(handle)
            return True
    except Exception:
        return False
