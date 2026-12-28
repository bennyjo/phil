#!/usr/bin/env python3
"""One lock for the append-and-rewrite JSONL files, and one atomic rewrite for two.

PROTECTED CORE - the trading agent must not edit files under core/.

Why this exists (operator, 2026-12-16): core/resolve.py read both files, spent
minutes fetching markets, then wrote its early copy back, so forecast
786223073290, recorded in between, was dropped. Every writer of the two files
(core/resolve.py, core/forecast.py record, core/ledger.py place) now does its
network calls first, without the lock, then takes the lock, reads the file
again, decides on those rows, and writes.

core/funnel.py takes the same lock for strategy/funnel.jsonl (operator,
2026-12-28); it has its own rewrite, which keeps untouched lines byte for byte.

The lock is flock() on the file's directory itself, so no lock file exists to
commit or to go stale, and the kernel drops the lock when its holder dies. Hold
it only for a read and a write, never across a network call. Readers need no
lock: a rewrite replaces the file in one step.
"""
import contextlib
import fcntl
import json
import os


@contextlib.contextmanager
def locked(path):
    """Hold the exclusive lock on the directory that holds path. Not reentrant."""
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def replace_rows(path, rows):
    """Rewrite path atomically; call it only inside locked(path). The lock makes
    one fixed temporary name safe: a killed rewrite leaves at most that one
    gitignored file, and the next rewrite overwrites it."""
    tmp = path.with_name(f".{path.name}.tmp")
    with tmp.open("w") as fh:
        fh.write("".join(json.dumps(r) + "\n" for r in rows))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
