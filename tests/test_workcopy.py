import sqlite3

import pytest

from scout.workcopy import working_copy


def _write(path, value):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS t (v TEXT)")
    conn.execute("DELETE FROM t")
    conn.execute("INSERT INTO t VALUES (?)", (value,))
    conn.commit()
    conn.close()


def _read(path):
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT v FROM t").fetchone()[0]
    finally:
        conn.close()


def test_changes_appear_only_after_clean_exit(tmp_path):
    real = tmp_path / "jobs.db"
    _write(real, "old")
    with working_copy(real) as work:
        assert work != real and _read(work) == "old"      # starts as a copy of the real file
        _write(work, "new")
        assert _read(real) == "old"                        # the real file is untouched meanwhile
    assert _read(real) == "new"
    assert [p.name for p in tmp_path.iterdir()] == ["jobs.db"]   # no leftovers next to it


def test_error_keeps_the_original(tmp_path):
    real = tmp_path / "jobs.db"
    _write(real, "old")
    with pytest.raises(RuntimeError), working_copy(real) as work:
        _write(work, "half done")
        raise RuntimeError("boom")
    assert _read(real) == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["jobs.db"]


def test_first_run_creates_the_database(tmp_path):
    real = tmp_path / "state" / "jobs.db"
    with working_copy(real) as work:
        _write(work, "first")
    assert _read(real) == "first"
