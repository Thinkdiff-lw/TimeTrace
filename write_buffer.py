"""One recorder per database. Publish absolute positions, never additive writes."""
from pathlib import Path
import sqlite3
import threading
import time
from contextlib import closing

_lock = threading.RLock()
_pending = {}
_status = {}
_events = {}


def busy(exc):
    code = getattr(exc, "sqlite_errorcode", 0) & 255
    return code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or (
        not code and any(k in str(exc).lower() for k in ('busy', 'locked')))


def commit_insert(db):
    """A busy COMMIT leaves the transaction open. Never replay its INSERTs."""
    try:
        db.commit()
        return
    except sqlite3.OperationalError as exc:
        if not busy(exc) or not db.in_transaction:
            db.rollback()
            raise
    timeout = db.execute("PRAGMA busy_timeout").fetchone()[0]
    db.execute("PRAGMA busy_timeout=200")
    try:
        for attempt in range(8):
            try:
                db.commit()
                return
            except sqlite3.OperationalError as exc:
                if not busy(exc) or not db.in_transaction or attempt == 7:
                    raise
                time.sleep(.05)
    except Exception:
        db.rollback()
        raise
    finally:
        db.execute(f"PRAGMA busy_timeout={timeout}")


def save_event(db, event=None, end=None, *, defer=False):
    """Only the recorder writes events. Coalesce endpoints until the writer is free."""
    path = path_of(db)
    if event:
        key, rowid, start = event
        _events[path] = (end, rowid, start, *key)
    if path not in _events:
        return True
    if defer:
        timeout = db.execute("PRAGMA busy_timeout").fetchone()[0]
        db.execute("PRAGMA busy_timeout=150")
    try:
        return _commit_event(db, path, defer)
    finally:
        if defer:
            db.execute(f"PRAGMA busy_timeout={timeout}")


def _commit_event(db, path, defer):
    deadline = time.monotonic() + 4
    while True:
        try:
            with db:
                db.execute("UPDATE tt_events SET end=max(end,?) WHERE rowid=? AND start=? AND state=? AND browser=?",
                           _events[path])
            _events.pop(path)
            return True
        except sqlite3.OperationalError as exc:
            if not busy(exc):
                raise
            if defer:
                return False
            if time.monotonic() >= deadline:
                raise
            time.sleep(.1)


def path_of(db):
    return db.execute("PRAGMA database_list").fetchone()[2]


def position(db):
    # Copy one immutable position without waiting for a writer holding a DB lock.
    return _pending.get(path_of(db))


def stage(db, source, start, end, active, previous):
    path = path_of(db)
    old = _pending.get(path)
    if old and old[0] != source:
        flush(db)
    confirmed = old[4] if old and old[0] == source else previous
    _pending[path] = (source, start, end, active, confirmed)
    return end - confirmed


def flush(db, retry=True):
    path = path_of(db)
    with _lock:
        item = _pending.get(path)
        if not item:
            return
        source, start, end, active, _ = item
        status = _status.get(path)
        deadline = time.monotonic() + 4
        while True:
            try:
                with db:
                    db.execute("UPDATE activity SET end_ts=?,active_ms=? WHERE id=? AND start_ts=? AND end_ts<=?",
                               (end,active,source,start,end))
                if _pending.get(path) == item:
                    _pending.pop(path,None)
                if status is not None:
                    status.update(write_error='',confirmed_end=end)
                return
            except sqlite3.OperationalError as exc:
                if status is not None:
                    status.update(write_error='写入失败，等待重试',health='error',error='写入失败，等待重试')
                if not retry or not busy(exc) or time.monotonic() >= deadline:
                    raise
                time.sleep(.1)


def suspend_flush():
    for path in list(_pending):
        try:
            with closing(sqlite3.connect(Path(path).as_uri()+'?mode=rw',uri=True,timeout=.4)) as db:
                flush(db,retry=False)
        except sqlite3.Error:
            # Recorder retains the pending absolute position for the next cycle.
            pass


def attach(db,status):
    path=path_of(db)
    _status[path]=status
    flush(db)
    save_event(db)
    if status is not None:
        status["write_error"] = ""


def detach(db):
    try:
        flush(db, retry=False)
    finally:
        _status.pop(path_of(db),None)
        db.close()
