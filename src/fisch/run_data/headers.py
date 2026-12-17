"""Cache immutable TIFF inspection facts by the current file revision."""

from copy import deepcopy
from functools import lru_cache
from .fingerprints import FileFingerprint, fingerprint
from pathlib import Path

from scope_io import ScopeIO
from scope_io.metadata.models import ImageMetadata


def inspect_header(path: Path) -> tuple[ImageMetadata, tuple[str, ...], str]:
    """
    Read header facts once per file revision without decoding image planes.
    """
    revision = fingerprint(path)
    if revision is None:
        raise FileNotFoundError(path)
    metadata, labels, axes = _header(path.resolve(), revision)
    return deepcopy(metadata), labels, axes


@lru_cache(maxsize=2048)
def _header(path: Path, revision: FileFingerprint) -> tuple[ImageMetadata, tuple[str, ...], str]:
    """
    Cache only metadata, labels and axes, bounded independently of pixel volume.
    """
    reader = ScopeIO.from_path(path)
    return reader.reader.metadata, tuple(reader.channel_labels), reader.axes
