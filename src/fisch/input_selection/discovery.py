"""Discovery of supported raw experiment inputs."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING
from scope_io import SUPPORTED_EXTENSIONS
from fisch.environment.constant import EXCLUDED_PREFIXES
from fisch.run_data.layout import INTERNAL_DIR_NAMES
from .ignore import is_ignored, load_ignored_paths

if TYPE_CHECKING:
    from fisch.run_data.api import ExperimentState, RunInventory


logger = logging.getLogger(__name__)


def filter_ignored(root: Path, paths: Iterable[Path], *, states: Sequence[ExperimentState] | None = None) -> list[Path]:
    """
    Omit ignored fresh inputs while preserving every converted experiment's origin.
    """
    from fisch.run_data.api import discover_saved_states

    rules = load_ignored_paths(root)
    if not rules:
        return list(paths)
    known = discover_saved_states(root) if states is None else states
    converted = {state.original_image.resolve() for state in known if 'convert' in state.completed_steps}
    return [path for path in paths if path.resolve() in converted or not is_ignored(path.resolve(), rules)]


def collect_supported_files(directory: Path, *, include_ignored: bool = False,
                            states: Sequence[ExperimentState] | None = None,
                            inventory: RunInventory | None = None,
                            ) -> list[Path]:
    """
    Discover supported inputs, filtering ignored fresh files before metadata inspection.
    """
    prefixes = tuple(EXCLUDED_PREFIXES)
    extensions = {extension.lower() for extension in SUPPORTED_EXTENSIONS}
    supported_files: set[Path] = set()
    candidates = directory.rglob("*") if inventory is None else (path for path in inventory.files if path.is_relative_to(directory))
    for path in candidates:
        if any(part in INTERNAL_DIR_NAMES for part in path.relative_to(directory).parts):
            continue
        if inventory is None and not path.is_file():
            continue
        if path.name.startswith(prefixes):
            continue
        if path.suffix.lower() in extensions:
            supported_files.add(path)
            logger.debug("Found supported file: %s", path)
    files = sorted(supported_files)
    return files if include_ignored else filter_ignored(directory, files, states=states)
