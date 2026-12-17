"""Inspect run structure and metadata compatibility before processing or migration."""

from __future__ import annotations

import json
from pathlib import Path
from collections.abc import Sequence
from fisch.run_data.api import RunInventory, ExperimentState, discover_saved_states, compatible, read_metadata
from fisch.input_selection import active_states

from fisch.environment import constant as cst
from fisch.run_data.layout import is_internal_path
from .models import RunCompatibility
from fisch.legacy.api import legacy_paths, is_legacy_name, is_history


def inspect_run_compatibility(root: Path, *, states: Sequence[ExperimentState] | None = None, inventory: RunInventory | None = None) -> RunCompatibility:
    """
    Inventory format and layout problems that make the whole run read-only.
    """
    root = root.expanduser().resolve()
    states = tuple(discover_saved_states(root) if states is None else states)
    paths = inventory.files if inventory is not None else None
    old_states = tuple(path for path in (paths if paths is not None else root.rglob('experiment_state.json'))
                       if path.name == 'experiment_state.json' and not is_internal_path(path, root))
    files = tuple(sorted(path for path in paths if path.name in cst.MANAGED_NAMES and not is_internal_path(path, root))) if paths is not None else tuple(sorted({path for name in cst.MANAGED_NAMES for path in root.rglob(name)
                          if not is_internal_path(path, root) and path.is_file()}))
    problems = [f'Old experiment layout: {path.parent.relative_to(root)}' for path in old_states]
    legacy = (tuple(path for path in sorted((*inventory.files, *inventory.directories))
                    if not is_history(path, root) and is_legacy_name(path.name)
                    and (path in inventory.files or any(child.parent == path for child in (*inventory.files, *inventory.directories))))
              if inventory is not None else legacy_paths(root))
    problems.extend(f'Legacy naming requires migration: {path.relative_to(root)}' for path in legacy)
    outdated_folders = {path.parent for path in old_states}
    if (root / '.pipeline/upgrade_pending.json').is_file():
        problems.append('An experiment upgrade needs to finish rebuilding. Resume it through Manage files.')
        pending = root / '.pipeline/upgrade_pending.json'
        try:
            outdated_folders.update(root / path for path in json.loads(pending.read_text()).get('required_steps',
                                                                                                {},
                                                                                                ))
        except (OSError, ValueError):
            outdated_folders.update(state.workdir for state in states)
    excluded = {state.workdir for state in states if state.excluded}
    for state in active_states(states):
        local_original = state.workdir.parent / state.original_image.name
        if state.workdir.parent != state.original_image.parent and not local_original.is_file():
            problems.append(f'Acquisition grouping needs updating: {state.workdir}')
            outdated_folders.add(state.workdir)
    for path in files:
        try:
            if not compatible(read_metadata(path)):
                problems.append(f'Older/incompatible artifact: {path.relative_to(root)}')
                outdated_folders.add(path.parent)
        except Exception as error:
            if path.parent in excluded:
                continue
            problems.append(f'Cannot verify {path.relative_to(root)}: {error}')
            outdated_folders.add(path.parent)
    owners = {state.workdir for state in states} | {path.parent for path in old_states}
    for folder in sorted({path.parent for path in files if path.parent not in owners}):
        problems.append(f'Processed files have no active experiment state: {folder.relative_to(root)}. Manage files must resolve their acquisition before processing.')
        outdated_folders.add(folder)
    return RunCompatibility(root, states, old_states, files, tuple(problems), tuple(sorted(outdated_folders)))
