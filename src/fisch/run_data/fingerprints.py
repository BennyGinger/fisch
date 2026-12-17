"""Cheap filesystem identity used for process-local inspection caching."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FileFingerprint:
    """
    Describe a stored file revision without reading its contents.
    """

    size: int
    mtime_ns: int
    ctime_ns: int
    inode: int
    device: int


def fingerprint(path: Path) -> FileFingerprint | None:
    """
    Return a file's current identity, or None when it no longer exists.
    """
    try:
        value = path.stat()
    except FileNotFoundError:
        return None
    return FileFingerprint(value.st_size, value.st_mtime_ns, value.st_ctime_ns, value.st_ino, value.st_dev)
