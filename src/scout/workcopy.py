"""Work on a private copy of the database, then swap it in with one atomic step.

Why: the project folder is synced by OneDrive. A sync client that reads a SQLite file while it
is being written (SQLite also uses -journal/-wal side files) can upload or restore a torn,
corrupt copy. Here the run writes to a copy in the system temp folder, which OneDrive does not
watch. The real file is only ever replaced by `os.replace`, which swaps it in a single step, so
the synced file is always a complete database. If the run fails, the original is left as it was.
"""

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def working_copy(real_path: Path) -> Iterator[Path]:
    """Yield the path of a temporary copy of `real_path` (empty if there is none yet).
    The caller must close every connection before the `with` block ends. On a clean exit the
    copy replaces the real file; on an exception it is thrown away."""
    real_path = Path(real_path)
    real_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="job-scout-") as folder:
        work = Path(folder) / real_path.name
        if real_path.exists():
            shutil.copy2(real_path, work)
        yield work
        # Reaching here means no exception. Copy next to the real file first (same drive, so
        # the final swap is atomic), then swap.
        staging = real_path.with_name(real_path.name + ".new")
        shutil.copy2(work, staging)
        os.replace(staging, real_path)
