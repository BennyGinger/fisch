"""Cache immutable TIFF inspection facts by the current file revision."""

from functools import lru_cache
from pathlib import Path

from scope_io import ScopeIO
from scope_io.metadata.models import ImageMetadata


def inspect_header(path: Path) -> tuple[ImageMetadata, tuple[str, ...], str]:
    """
    Read header facts once per file revision without decoding image planes.
    """
    stat = path.stat()
    return _header(path.resolve(), stat.st_mtime_ns, stat.st_size, stat.st_ctime_ns, stat.st_ino)


@lru_cache(maxsize=2048)
def _header(path: Path, modified: int, size: int, changed: int, inode: int) -> tuple[ImageMetadata, tuple[str, ...], str]:
    """
    Cache only metadata, labels and axes, bounded independently of pixel volume.
    """
    reader = ScopeIO.from_path(path)
    return reader.reader.metadata, tuple(reader.channel_labels), reader.axes
