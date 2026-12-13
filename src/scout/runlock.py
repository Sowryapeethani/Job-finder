"""A lock file so two runs never overlap (decision 0015).

The lock holds the process id (PID) and start time of the running job. A new run is refused
only if that process is still alive AND the lock is younger than `max_age`. A lock left by a
crashed run (dead process) or a stuck one (too old) is taken over with a warning.
"""

import json
import logging
import os
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

MAX_AGE = timedelta(minutes=30)


class RunInProgress(Exception):
    """Another run holds the lock. `str(error)` is shown to the user."""


def pid_alive(pid: int) -> bool:
    """Is a process with this id running? (Works on Windows and Linux.)"""
    if sys.platform == "win32":
        # os.kill(pid, 0) must NOT be used on Windows: it would terminate the process.
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)  # signal 0 = "just check it exists"
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by someone else
    return True


def _read_lock(path: Path, retries: int = 10) -> tuple[int, datetime] | None:
    """The (pid, start time) in the lock file, or None if it is unreadable. A lock that was
    created a moment ago may still be empty (its owner is mid-write), so retry briefly before
    deciding it is broken."""
    for attempt in range(retries):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return int(data["pid"]), datetime.fromisoformat(data["started"])
        except (OSError, ValueError, KeyError, TypeError):
            if attempt < retries - 1:
                time.sleep(0.05)
    return None


def _create_exclusive(path: Path, now: datetime) -> None:
    """Create the lock file only if it does not exist yet. The check and the creation happen in
    one step inside the operating system, so two runs can never both succeed."""
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(json.dumps({"pid": os.getpid(), "started": now.isoformat()}))


def acquire(path: Path, now: datetime, max_age: timedelta = MAX_AGE,
            pid_alive: Callable[[int], bool] = pid_alive) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        _create_exclusive(path, now)
        return
    except FileExistsError:
        pass
    existing = _read_lock(path)
    if existing is not None:
        pid, started = existing
        if pid_alive(pid) and now - started < max_age:
            raise RunInProgress(
                f"Another run is in progress (started {started:%H:%M}). Try again later."
            )
        log.warning("Taking over a stale lock from %s", started.isoformat())
    else:
        log.warning("Taking over a stale lock (unreadable lock file)")
    path.unlink(missing_ok=True)
    try:
        _create_exclusive(path, now)
    except FileExistsError:  # someone else took it over at the same moment
        raise RunInProgress("Another run is in progress. Try again later.") from None


def release(path: Path) -> None:
    """Remove the lock, but only if it is still ours (a takeover may have replaced it)."""
    path = Path(path)
    existing = _read_lock(path)
    if existing is not None and existing[0] != os.getpid():
        return
    path.unlink(missing_ok=True)


@contextmanager
def held(path: Path, now: datetime) -> Iterator[None]:
    """`with held(path, now): ...` takes the lock and always releases it, even on errors."""
    acquire(path, now)
    try:
        yield
    finally:
        release(path)
