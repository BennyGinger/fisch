"""Plan migration layout, file moves and reference updates without writing."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
import json
import os
from pathlib import Path
from fisch.environment import constant as cst, naming
from fisch.workflows.planning.naming import plan_name_moves
from fisch.environment.paths import (ACQUISITION_METADATA_DIR_NAME,
                                     STATE_FILENAME,
                                     experiment_state_path,
                                     is_internal_path,
                                     )
from fisch.workflows.experiments import ExperimentState
from fisch.workflows.experiments.serialization import deserialize_experiment_state
from fisch.workflows.definitions.inputs import IMAGE_OUTPUTS
from fisch.integrity.structure import inspect_run_compatibility, inspect_locations
from fisch.workflows.artifacts.provenance import compatible, read_metadata
from fisch.file_management.api import PortablePlan, check_update_space, prepare_migration_state


def all_states(root: Path) -> list[ExperimentState]:
    """
    Load current and earlier-layout states for an explicit relocation plan.
    """
    status = inspect_run_compatibility(root)
    result = list(status.states)
    for path in status.old_states:
        raw = json.loads(path.read_text(encoding='utf-8'))
        result.append(ExperimentState(workdir=path.parent, run_dir=root, **deserialize_experiment_state(raw)))
    return result


def scoped_states(states: Sequence[ExperimentState], selected: Path | None) -> list[ExperimentState]:
    """
    Select states under a series, acquisition or run folder.
    """
    if selected is None:
        return list(states)
    selected = Path(selected).resolve()
    if selected.is_file():
        selected = selected.parent
    return [state for state in states if state.workdir == selected or selected in state.workdir.parents]


def plan_portable_update(root: Path,
                         *,
                         selected: Path | None = None,
                         upgrade: bool = False,
                         migrate: bool = False,
                         ) -> PortablePlan:
    """
    Plan reviewed grouping, metadata relocation and known-path updates.
    """
    root = Path(root).expanduser().resolve()
    status = inspect_run_compatibility(root)
    if status.outdated and not upgrade:
        raise ValueError('This run contains outdated experiments. Upgrade the run before refreshing paths/tags.')
    states = all_states(root)
    unassociated = [path for path in status.files if path.parent not in {state.workdir for state in states}]
    if unassociated:
        raise ValueError('Cannot associate processed files with an experiment state; no files changed:\n' + '\n'.join(map(str,
                                                                                                                          unassociated,
                                                                                                                          )))
    if upgrade and status.outdated:
        selected = None  # A mixed run must be upgraded as one coherent run.
    states = scoped_states(states, selected)
    name_moves = plan_name_moves(root) if migrate else ()
    if not states and not name_moves and (selected is not None or upgrade or migrate or not inspect_locations(root, ()).needs_update):
        raise ValueError('No experiment states were found for this selection. Unknown/orphan outputs require their matching state and original acquisition.')
    moves: list[tuple[Path, Path]] = []
    new_states: list[ExperimentState] = []
    series_moves: list[tuple[Path, Path]] = []
    watched: set[Path] = set()
    raw_targets: dict[Path, Path] = {}
    settings = root / '.pipeline/settings.toml'
    if settings.is_file():
        watched.add(settings)
    watched.update(root / name for _, name in cst.MASTER_TABLES if (root / name).is_file())
    rebuild = False
    rebuild_parents = set()
    for path in status.files:
        try:
            incompatible = not compatible(read_metadata(path))
        except (OSError, ValueError):
            incompatible = True
        if incompatible:
            rebuild = True
            rebuild_parents.add(path.parent)
    for state in states:
        if migrate and state.workdir in status.outdated_folders:
            state = prepare_migration_state(state)
        source = _resolve_original(root, state)
        group, target_source = _plan_source_move(root, source, raw_targets, moves)
        new_workdir = group / state.workdir.name
        if state.workdir != new_workdir:
            if new_workdir.exists():
                raise ValueError(f'Series destination already exists: {new_workdir}')
            moves.append((state.workdir, new_workdir))
        series_moves.append((state.workdir, new_workdir))
        artifacts = _plan_artifact_paths(state, new_workdir, target_source, watched)
        if state.migration_checkpoint is not None and not state.compacted:
            artifacts = _plan_checkpoint_name(state, new_workdir, artifacts, moves)
        _plan_metadata_moves(state, new_workdir, group, source, moves, watched)
        new_states.append(replace(state, workdir=new_workdir, artifacts=artifacts, run_dir=root))
    if migrate:
        watched.update(source for source, _ in name_moves if source.is_file())
        moves = [*name_moves, *((naming.canonical_path(source), naming.canonical_path(target))
                               for source, target in moves)]
        moves = [(source, target) for source, target in moves if source != target]
        new_states = [replace(state, artifacts={kind: naming.canonical_path(path)
                                               for kind, path in state.artifacts.items()}) for state in new_states]
    fingerprints = tuple((path, path.stat().st_size, path.stat().st_mtime_ns) for path in sorted(watched))
    numerical = tuple(new for old, new in series_moves if old in rebuild_parents)
    plan = PortablePlan(root,
                        tuple(moves),
                        tuple(new_states),
                        fingerprints,
                        rebuild and not migrate,
                        tuple(series_moves),
                        numerical,
                        migrate,
                        inspect_locations(root) if not migrate and not moves and not rebuild else None,
                        )
    check_update_space(plan)
    return plan


def _plan_checkpoint_name(state: ExperimentState,
                          workdir: Path,
                          artifacts: dict[cst.ArtifactType, Path],
                          moves: list[tuple[Path, Path]],
                          ) -> dict[cst.ArtifactType, Path]:
    """
    Give a migrated final array its real stage name without recomputing its pixels.
    """
    stage = cst.StepName(state.migration_checkpoint)
    names: dict[cst.ArtifactType, str] = dict(zip(cst.IMAGE_STAGE_ARTIFACTS, cst.IMAGE_STAGE_NAMES, strict=True))
    old = state.artifact(cst.ARTI_IMG)
    if old is None or naming.canonical_name(old.name) != cst.ARRAY_NAME:
        return artifacts
    target = workdir / names[IMAGE_OUTPUTS[stage]]
    if (state.workdir / target.name).exists():
        raise ValueError(f'Cannot rename the migrated final array: {target.name} already exists.')
    moves.append((workdir / old.name, target))
    return {kind: Path(target.name) if path == Path(old.name) else path for kind, path in artifacts.items()}


def _resolve_original(root: Path, state: ExperimentState) -> Path:
    """
    Resolve the current original acquisition, rejecting ambiguous associations.
    """
    source = state.original_image
    try:
        source.relative_to(root)
        in_run = True
    except ValueError:
        in_run = False
    if not in_run or not source.is_file():
        local = state.workdir.parent / source.name
        matches = [path for path in root.rglob(source.name) if path.is_file() and not is_internal_path(path, root)]
        if local.is_file():
            matches = [local]
        if len(matches) != 1:
            raise ValueError(f'Cannot uniquely locate original acquisition {source.name}. No files changed.')
        source = matches[0]
    return source


def _plan_source_move(root: Path,
                      source: Path,
                      raw_targets: dict[Path, Path],
                      moves: list[tuple[Path, Path]],
                      ) -> tuple[Path, Path]:
    """
    Plan acquisition grouping once for all series sharing an original file.
    """
    grouped = naming.metadata_directory(source.parent, acquisition=True).is_dir()
    group = source.parent if grouped or source.parent.name == source.stem else source.parent / source.stem
    group.resolve().relative_to(root)
    target_source = group / source.name
    if not grouped and source != target_source and group.exists():
        raise ValueError(f'Acquisition destination already exists: {group}. Resolve the collision before upgrading.')
    if source not in raw_targets:
        raw_targets[source] = target_source
        if source != target_source:
            moves.append((source, target_source))
    return group, target_source


def _plan_artifact_paths(state: ExperimentState,
                         new_workdir: Path,
                         target_source: Path,
                         watched: set[Path],
                         ) -> dict[cst.ArtifactType, Path]:
    """
    Rebind saved artifact paths and watch existing outputs for preview changes.
    """
    artifacts = {}
    for kind, path in state.artifacts.items():
        original = state.artifact(kind)
        if kind == cst.ARTI_RAW:
            target = target_source
        else:
            if original is None:
                continue
            try:
                relative = original.relative_to(state.workdir)
            except ValueError:
                relative = Path(original.name)
                if not (state.workdir / relative).is_file():
                    raise ValueError(f'Artifact cannot be safely rebound: {original}')
            if not (state.workdir / relative).is_file() and (state.workdir / original.name).is_file():
                relative = Path(original.name)
            target = new_workdir / relative
            actual = state.workdir / relative
            if actual.is_file():
                watched.add(actual)

        artifacts[kind] = Path(os.path.relpath(target, new_workdir))
    return artifacts


def _plan_metadata_moves(state: ExperimentState,
                         new_workdir: Path,
                         group: Path,
                         source: Path,
                         moves: list[tuple[Path, Path]],
                         watched: set[Path],
                         ) -> None:
    """
    Plan state, tuning, cache and retained-history relocation after the series move.
    """
    old_json = state.workdir / STATE_FILENAME
    state_json = experiment_state_path(state.workdir)
    actual_json = old_json if old_json.is_file() else state_json
    watched.add(actual_json)
    watched.add(source)
    watched.update(path for path in state.workdir.glob('proc_*') if path.is_file())
    # State and old metadata moves happen after the series directory move.
    metadata = group / ACQUISITION_METADATA_DIR_NAME
    new_json = experiment_state_path(new_workdir, acquisition=group)
    if old_json.is_file():
        moves.append((new_workdir / old_json.name, new_json))
    old_metadata = naming.metadata_directory(state.workdir)
    if old_metadata.is_dir():
        for child in old_metadata.iterdir():
            category = {'viewer_cache': 'cache', 'legacy': 'backup', 'backup': 'backup'}.get(child.name, 'tuning')
            destination = metadata / category / new_workdir.name
            if category == 'tuning':
                destination /= child.name
            moves.append((new_workdir / old_metadata.name / child.name, destination))
