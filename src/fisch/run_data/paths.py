"""Locate saved current and compacted image representations."""

from __future__ import annotations
from fisch.legacy import api as legacy
from pathlib import Path
from fisch.run_data.layout import is_internal_path
from fisch.environment import constant as cst
from fisch.run_data.artifacts import read_metadata


def image_for(path: str | Path) -> Path | None:
    """
    Locate the current image beside a saved artifact or experiment directory.
    """
    source = Path(path).expanduser().resolve()
    if source.is_file() and source.name in cst.IMAGE_NAMES:
        return source
    directory = source if source.is_dir() else source.parent
    if source.is_file() and source.suffix.lower() in (".tif", ".tiff"):
        try:
            refs = read_metadata(source).artifact.derived_from
            if isinstance(refs, list):
                for ref in refs:
                    candidate = (directory / ref["artifact_path"]).resolve()
                    if candidate.is_file() and candidate.name in cst.IMAGE_NAMES:
                        return candidate
        except (OSError, ValueError, KeyError):
            pass
    for name in (name for current in (*reversed(cst.IMAGE_STAGE_NAMES), cst.ARRAY_NAME) for name in legacy.read_names(current)):
        candidate = directory / name
        if candidate.is_file():
            return candidate
    return None


def first_image(directory: Path) -> Path | None:
    """
    Find the first saved image while excluding internal metadata and history.
    """
    direct = image_for(directory)
    if direct is not None:
        return direct
    folders = sorted({p.parent for name in cst.IMAGE_NAMES for p in directory.rglob(name)
                      if not is_internal_path(p, directory)})
    return image_for(folders[0]) if folders else None
