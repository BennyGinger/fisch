"""Shared run-directory guard for pipeline writes and channel-label changes."""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from filelock import BaseFileLock, FileLock, Timeout

from fisch.run_data.layout import ensure_metadata_directory, pipeline_dir


@contextmanager
def run_write_guard(run_dir: Path, *, reentrant: bool = False) -> Iterator[None]:
    """
    Allow one FIScH writer at a time for a run directory.

    The GUI and CLI pipeline entry points hold this file lock for the entire
    run. Channel-label inspection and saving use the same lock, so a separate
    process cannot rename metadata while the pipeline is producing artifacts.
    Internal actions can explicitly reuse the owning thread's context with
    reentrant=True; ordinary inspection still refuses an active writer.
    The lock lives in ``<run_dir>/.pipeline/run_write.lock`` and is released when
    the context exits, including after an error. A busy run raises immediately.
    """
    lock_path = pipeline_dir(run_dir) / "run_write.lock"
    ensure_metadata_directory(lock_path.parent)
    lock = _writer_lock(lock_path.resolve())
    try:
        if lock.is_locked and not reentrant:
            raise Timeout(str(lock_path))
        with lock:
            yield
    except Timeout as error:
        raise RuntimeError(f"A FIScH pipeline or channel-label update is already active in {run_dir}.") from error


@lru_cache(maxsize=32)
def _writer_lock(path: Path) -> BaseFileLock:
    """
    Reuse a thread-local FileLock context for nested operations by the same writer.
    """
    return FileLock(str(path), timeout=0)
