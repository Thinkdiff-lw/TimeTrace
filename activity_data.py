"""Shared time boundaries and read-only allocation of legacy activity segments.

Old rows contain only a total, not the times of individual active samples.
Their active milliseconds are allocated proportionally across hour boundaries;
the database is never rewritten and the original total is preserved.
"""
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import time


import settings
from functools import lru_cache

def offset():
    return settings.get("day_start",0)

@lru_cache(maxsize=2048)
def boundary(label,minutes,zone):
    point=datetime.fromisoformat(label)+timedelta(minutes=minutes)
    while True:
        candidates=[point.replace(fold=f).timestamp() for f in (0,1)]
        valid=[t for t in candidates if datetime.fromtimestamp(t)==point]
        if valid:
            return int(min(valid)*1000)
        point+=timedelta(minutes=1)

def day_label(ts=None, *, minutes=None):
    local=datetime.now() if ts is None else datetime.fromtimestamp(ts/1000)
    d=local.date()
    n=offset() if minutes is None else minutes
    if n and (ts if ts is not None else local.timestamp()*1000)<boundary(d.isoformat(),n,time.tzname):
        d-=timedelta(days=1)
    return d.isoformat()

def day_bounds_ms(date_str,minutes=None):
    d=datetime.strptime(date_str,"%Y-%m-%d").date()
    n=offset() if minutes is None else minutes
    return tuple(boundary((d+timedelta(days=i)).isoformat(),n,time.tzname) for i in (0,1))


def next_hour_ms(ts):
    local = datetime.fromtimestamp(ts / 1000)
    boundary = local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    return max(ts + 1, int(boundary.timestamp() * 1000))


def hour_slices(start, end, active_ms, lower=None, upper=None, *, minutes=None):
    """Yield (start, end, active_ms), using cumulative integer allocation."""
    active_ms = max(0, int(active_ms))
    if not active_ms:
        return
    if end <= start:  # Legacy instantaneous samples retain their original total.
        if (lower is None or start >= lower) and (upper is None or start < upper):
            yield start, start, active_ms
        return
    left = max(start, lower) if lower is not None else start
    stop = min(end, upper) if upper is not None else end
    while left < stop:
        right = min(stop, next_hour_ms(left))
        n=offset() if minutes is None else minutes
        if n%60:
            local=datetime.fromtimestamp(left/1000)
            if local.hour==n//60:
                cut=boundary(local.date().isoformat(),n,time.tzname)
                if left<cut<right:
                    right=cut
        amount = (active_ms * (right - start) // (end - start)
                  - active_ms * (left - start) // (end - start))
        if amount:
            yield left, right, amount
        left = right


def read_activity(db_path, lower=None, upper=None, connection=None):
    """Read overlapping rows and split/clip them to the requested interval."""
    if connection is None and not Path(db_path).exists():
        return []
    conn = connection or sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
    import ledger
    try:
        if not conn.in_transaction:
            conn.execute("BEGIN")
            own = True
        else:
            own = False
        out = []
        for row in ledger.sources(conn, lower, upper):
            for left, right, amount in hour_slices(row['start'], row['end'], row['active_ms'], lower, upper):
                out.append(dict(row,start=left,end=right,active_ms=amount))
        return sorted(out,key=lambda r:(r['start'],r['id']))
    finally:
        if connection is None:
            conn.close()
        elif own:
            conn.rollback()
