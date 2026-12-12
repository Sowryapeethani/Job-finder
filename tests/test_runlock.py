import os
from datetime import UTC, datetime, timedelta

import pytest

from scout.runlock import RunInProgress, acquire, held, pid_alive, release

NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


def test_acquire_creates_and_release_removes(tmp_path):
    p = tmp_path / "run.lock"
    acquire(p, NOW)
    assert p.exists()
    release(p)
    assert not p.exists()


def test_live_recent_lock_refuses(tmp_path):
    p = tmp_path / "run.lock"
    acquire(p, NOW, pid_alive=lambda pid: True)
    with pytest.raises(RunInProgress, match="Another run is in progress"):
        acquire(p, NOW + timedelta(minutes=5), pid_alive=lambda pid: True)


def test_dead_pid_lock_taken_over(tmp_path, caplog):
    p = tmp_path / "run.lock"
    acquire(p, NOW, pid_alive=lambda pid: True)
    acquire(p, NOW + timedelta(minutes=1), pid_alive=lambda pid: False)
    assert "stale lock" in caplog.text


def test_old_lock_treated_as_stuck(tmp_path):
    p = tmp_path / "run.lock"
    acquire(p, NOW, pid_alive=lambda pid: True)
    acquire(p, NOW + timedelta(minutes=31), pid_alive=lambda pid: True)  # no exception


def test_unreadable_lock_taken_over(tmp_path):
    p = tmp_path / "run.lock"
    p.write_text("not json")
    acquire(p, NOW)
    assert p.exists()


def test_held_releases_on_error(tmp_path):
    p = tmp_path / "run.lock"
    with pytest.raises(ValueError), held(p, NOW):
        raise ValueError
    assert not p.exists()


def test_real_pid_alive():
    assert pid_alive(os.getpid()) is True
    assert pid_alive(4_000_000) is False


# ---- review fixes -------------------------------------------------------------------------

def test_release_does_not_delete_someone_elses_lock(tmp_path):
    p = tmp_path / "run.lock"
    p.write_text('{"pid": 999999, "started": "2026-12-12T09:00:00+00:00"}')
    release(p)
    assert p.exists()


def test_simultaneous_acquire_only_one_wins(tmp_path):
    import threading

    p = tmp_path / "run.lock"
    barrier = threading.Barrier(8)
    results = []

    def worker():
        barrier.wait()
        try:
            acquire(p, NOW, pid_alive=lambda pid: True)
            results.append("won")
        except RunInProgress:
            results.append("refused")

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("won") == 1 and results.count("refused") == 7
