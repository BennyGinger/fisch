"""Durable storage and discovery of experiment states."""

from __future__ import annotations

from fisch.legacy import api as legacy
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING
from fisch.run_data.model import ExperimentState
from fisch.run_data.layout import (ACQUISITION_METADATA_DIR_NAME,
                                   STATE_DIR_NAME,
                                   STATE_FILENAME,
                                   INTERNAL_DIR_NAMES,
                                   experiment_state_path,
                                   ensure_metadata_directory,
                                   )
from fisch.run_data.serialization import deserialize_experiment_state, serialize_experiment_state
from fisch.environment import naming
from fisch.legacy.api import effective_tracking_state


if TYPE_CHECKING:
    from .inventory import RunInventory


logger = logging.getLogger(__name__)


def save_experiment_state(state: ExperimentState) -> ExperimentState:
    """
    Atomically save an experiment state in its work directory.
    """
    root = state.original_image.parent
    target_path = experiment_state_path(state.workdir, acquisition=root, for_write=True)
    ensure_metadata_directory(target_path.parent)
    data = serialize_experiment_state(state)
    data["series_path"] = Path(os.path.relpath(state.workdir, root)).as_posix()
    payload = json.dumps(data, indent=2)
    descriptor, temp_path_string = tempfile.mkstemp(dir=target_path.parent,
                                                    prefix=f".{target_path.name}.",
                                                    suffix=".tmp",
                                                    text=True,
                                                    )
    temp_path = Path(temp_path_string)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, target_path)
    except Exception:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return state


def load_experiment_state(workdir: Path, *, run_dir: Path | None = None) -> ExperimentState:
    """
    Load an experiment state using the supplied work directory as authoritative.
    """
    json_path = experiment_state_path(workdir)
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    return effective_tracking_state(ExperimentState(workdir=workdir, run_dir=run_dir, **deserialize_experiment_state(raw)))


def discover_saved_states(run_dir: Path, *, inventory: RunInventory | None = None) -> list[ExperimentState]:
    """
    Load valid experiment-state files found recursively under a run directory.
    """
    states: list[ExperimentState] = []
    metadata_names = (ACQUISITION_METADATA_DIR_NAME, legacy.LEGACY_ACQUISITION_METADATA)
    if inventory is None:
        paths = {path for directory in metadata_names
                 for path in run_dir.glob(f'**/{directory}/{STATE_DIR_NAME}/*/{STATE_FILENAME}')}
    else:
        resolved = run_dir.resolve()
        paths = {run_dir / path.relative_to(resolved) for path in inventory.files
                 if path.is_relative_to(resolved) and len(path.relative_to(resolved).parts) >= 4
                 and path.name == STATE_FILENAME and path.parents[1].name == STATE_DIR_NAME
                 and path.parents[2].name in metadata_names}
    for json_path in sorted(paths):
        try:
            root = json_path.parents[3]
            if any(part in INTERNAL_DIR_NAMES for part in root.relative_to(run_dir).parts):
                continue
            raw = json.loads(json_path.read_text(encoding='utf-8'))
            relative = Path(raw['series_path'])
            workdir = (root / relative).resolve()
            relative_workdir = workdir.relative_to(root.resolve())
            if any(part in INTERNAL_DIR_NAMES for part in relative_workdir.parts):
                continue
            states.append(effective_tracking_state(ExperimentState(workdir=workdir,
                                          run_dir=run_dir,
                                          **deserialize_experiment_state(raw),
                                          )))
        except Exception as exc:
            logger.warning("Failed to load experiment state at %s: %s", json_path, exc)
    return states
