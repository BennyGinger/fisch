"""Apply reviewed moves and metadata/table transformations transactionally."""

from __future__ import annotations

from typing import Any
import json
import os
import pandas as pd
import tomlkit
from pathlib import Path, PureWindowsPath
from fisch.environment import constant as cst, naming
from fisch.file_management.naming import retire_legacy_containers
from fisch.environment.paths import experiment_state_path
from fisch.channel_labels.lock import run_write_guard
from fisch.channel_labels.persistence import atomic_table, atomic_bytes
from fisch.workflows.experiments import ExperimentState, discover_saved_states, save_experiment_state
from fisch.file_management.transactions import FileUpdate
from fisch.file_management.run_history import require_run_backup_space, stage_run_snapshot, publish_run_snapshot
from fisch.tasks.analysis.aggregate import save_master_analysis_table
from fisch.tasks.analysis.identity import add_quantification_ids
from fisch.workflows.artifacts.provenance import read_metadata
from scope_io.writers.metadata_update import rewrite_metadata
from fisch.file_management.migration import migrate_payload, accepted_inputs
from scope_io.metadata.models import ImageMetadata
from fisch.file_management.models import PortablePlan


def _check_update_space(plan: PortablePlan) -> None:
    """
    Budget relocation or migration without treating acquisitions as rewrites.
    """
    originals = {state.original_image for state in plan.states}
    sources = {source for source, target in plan.moves if target in originals}
    sources.update(path for path in originals if path.is_file())
    rewritten = {path for path, _, _ in plan.fingerprints if path not in sources}
    rewritten.update(plan.root / name for _, name in cst.MASTER_TABLES)
    require_run_backup_space(plan.root, rewritten)


def _relocated(value: Any, old_base: Path, new_base: Path, plan: PortablePlan) -> Any:
    """
    Rebind a known artifact path while retaining portable relative references.
    """
    if not isinstance(value, str) or not value:
        return value
    windows_absolute = PureWindowsPath(value).is_absolute()
    if '\\' in value:
        value = PureWindowsPath(value).as_posix()
    path = Path(value)
    old = path if path.is_absolute() else (old_base / path).resolve()
    mapped = old
    for source, target in plan.moves:
        try:
            mapped = target / mapped.relative_to(source)
        except ValueError:
            pass
    external_to_run = False
    try:
        old.relative_to(plan.root)
    except ValueError:
        external_to_run = True
    if mapped == old and (path.is_absolute() or windows_absolute) and (external_to_run or windows_absolute or not old.exists()):
        candidates = [new_base / old.name, new_base.parent / old.name]
        candidates += [folder for folder in (new_base, new_base.parent) if folder.name == old.name]
        for candidate in candidates:
            if candidate.exists():
                mapped = candidate
                break
    return Path(os.path.relpath(mapped, new_base)).as_posix()


def _provenance(payload: dict[str, Any], old_base: Path, new_base: Path, plan: PortablePlan) -> dict[str, Any]:
    """
    Return the current provenance.
    """
    metadata = ImageMetadata.from_dict(payload)
    refs = metadata.artifact.derived_from
    if isinstance(refs, list):
        for ref in refs:
            if isinstance(ref, dict) and 'artifact_path' in ref:
                ref['artifact_path'] = _relocated(ref['artifact_path'], old_base, new_base, plan)
    return metadata.dump()


def _refresh_table(path: Path, state: ExperimentState, old_base: Path, plan: PortablePlan) -> None:
    """
    Refresh table.
    """
    frame = pd.read_parquet(path)
    if (old_base != state.workdir or 'experiment_id' not in frame
            or path.name == cst.QUANTI_NAME and 'cell_id' not in frame):
        if path.name == cst.QUANTI_NAME:
            frame = add_quantification_ids(frame, state.portable_experiment_id)
        else:
            frame['experiment_id'] = state.portable_experiment_id
    if old_base != state.workdir:
        frame = frame.drop(columns=[name for name in frame if name.startswith('condition_level_')])
    for column in ('image_path', 'mask_path', 'artifact_path', 'source_path', 'experiment_path'):
        if column in frame:
            frame[column] = frame[column].map(lambda value: _relocated(value, old_base, state.workdir, plan))
    atomic_table(frame,
                 path,
                 metadata_transform=lambda data: _updated_payload(data, path, state, old_base, plan),
                 )


def _updated_payload(data: dict[str, Any],
                     path: Path,
                     state: ExperimentState,
                     old_base: Path,
                     plan: PortablePlan,
                     ) -> dict[str, Any]:
    """
    Apply the same path rebinding and optional adoption to TIFF and Parquet metadata.
    """
    data = _provenance(data, old_base, state.workdir, plan)
    if plan.migrate:
        data = migrate_payload(ImageMetadata.from_dict(data), inputs=accepted_inputs(path, state)).dump()
    return data


def apply_portable_update(plan: PortablePlan) -> tuple[ExperimentState, ...]:
    """
    Apply reviewed moves and metadata/table updates in a rollback transaction.
    """
    with run_write_guard(plan.root):
        for path, size, modified in plan.fingerprints:
            if not path.is_file() or (path.stat().st_size, path.stat().st_mtime_ns) != (size, modified):
                raise ValueError(f'{path} changed after preview. Review the update again.')
        _check_update_space(plan)
        with FileUpdate(plan.root) as transaction:
            retained = stage_run_snapshot(plan.root, transaction, reason='migration' if plan.migrate else 'update')
            for source, target in plan.moves:
                transaction.move(source, target)
            if plan.migrate:
                retire_legacy_containers(plan.root, transaction)
            _refresh_settings(plan, transaction)
            for state, (old_base, _) in zip(plan.states, plan.series_moves, strict=True):
                _apply_state_update(state, old_base, plan, transaction)
            for index, (_, workdir) in enumerate(plan.series_moves):
                obsolete = workdir / '.pipeline'
                if obsolete.is_dir() and not any(obsolete.iterdir()):
                    transaction.move(obsolete, transaction.backup / f'empty_metadata_{index}')
            # Masters include every current experiment, not only the selection.
            states = discover_saved_states(plan.root)
            for kind, name in cst.MASTER_TABLES:
                if plan.rebuild:
                    continue
                if plan.locations is not None and not any(issue.path == plan.root / name for issue in plan.locations.issues):
                    continue
                transaction.protect(plan.root / name)
                if plan.migrate and all(old == new for old, new in plan.series_moves) and (plan.root / name).is_file():
                    import pyarrow.parquet as pq
                    from fisch.workflows.artifacts.provenance import PARQUET_PROVENANCE_KEY
                    path = plan.root / name
                    frame = pd.read_parquet(path)
                    for column in ('image_path', 'mask_path', 'artifact_path', 'source_path', 'experiment_path'):
                        if column in frame:
                            frame[column] = frame[column].map(lambda value: _relocated(value, plan.root, plan.root, plan))
                    fields = pq.read_schema(path).metadata or {}
                    transform = (lambda data: migrate_payload(ImageMetadata.from_dict(
                        _provenance(data, plan.root, plan.root, plan))).dump()) if (
                            PARQUET_PROVENANCE_KEY in fields or naming.LEGACY_PARQUET_ARTIFACT in fields) else None
                    atomic_table(frame, path, metadata_transform=transform)
                    continue
                master = save_master_analysis_table(states, plan.root, artifact_kind=kind, output_name=name)
                if master is None:
                    (plan.root / name).unlink(missing_ok=True)
            if len([state for state in states if state.workdir in {item.workdir for item in plan.states}]) != len(plan.states):
                raise ValueError('State verification failed after relocation.')
            if plan.migrate:
                pending = plan.root / '.pipeline/upgrade_pending.json'
                compacted = [state for state in plan.states if state.compacted and not state.excluded]
                if compacted:
                    from fisch.file_management.rebuild import mark_upgrade_pending
                    transaction.protect(pending)
                    mark_upgrade_pending(plan.root, True, compacted)
                elif pending.is_file():
                    transaction.protect(pending)
                    pending.unlink()
            if retained is not None:
                publish_run_snapshot(plan.root, retained, transaction)
    return plan.states


def _apply_state_update(state: ExperimentState, old_base: Path, plan: PortablePlan, transaction: FileUpdate) -> None:
    """
    Publish one series state and refresh its image and measurement metadata.
    """
    needs_rebuild = plan.rebuild and state.workdir in plan.rebuild_series
    target = experiment_state_path(state.workdir, acquisition=state.original_image.parent)
    if plan.locations is not None and not any(issue.path == target for issue in plan.locations.issues):
        return
    transaction.parents(target.parent)
    transaction.protect(target)
    save_experiment_state(state)
    if plan.locations is not None:
        return
    # TIFF pixels/revision times stay unchanged. Rewrite private
    # provenance only when actual path references need rebinding.
    paths = [state.workdir / name for name in (*cst.IMAGE_STAGE_NAMES, cst.ARRAY_NAME, *cst.MASK_NAMES, *cst.COMPARTMENT_MASK_NAMES)]
    for template in (cst.REFERENCE_TEMPLATE, cst.ROI_TEMPLATE):
        paths.extend(sorted(state.workdir.glob(template.format(label='*'))))
    for path in paths:
        if not path.is_file() or needs_rebuild:
            continue
        try:
            payload = read_metadata(path)
        except (OSError, ValueError):
            if plan.rebuild:
                continue
            raise
        before = payload.dump()
        after = _updated_payload(json.loads(json.dumps(before)), path, state, old_base, plan)
        if before != after:
            transaction.protect(path)
            rewrite_metadata(path, ImageMetadata.from_dict(after))
    for name in (cst.QUANTI_NAME, cst.DISTANCE_PROFILE_NAME):
        path = state.workdir / name
        if path.is_file() and not needs_rebuild and (plan.migrate or old_base != state.workdir):
            transaction.protect(path)
            _refresh_table(path, state, old_base, plan)


def _refresh_settings(plan: PortablePlan, transaction: FileUpdate) -> None:
    """
    Rebind known run-owned settings paths; preserve comments/external paths.
    """
    path = plan.root / '.pipeline/settings.toml'
    if not path.is_file():
        return
    before = path.read_text(encoding='utf-8')
    document = tomlkit.parse(before)
    previous = Path(str(document.get('run_dir', plan.root))).expanduser()
    document['run_dir'] = str(plan.root)
    locations = [(document, 'optimize')]
    runtime = document.get('runtime', {})
    locations.append((runtime, 'log_dir'))
    for section, field in locations:
        value = section.get(field)
        if not isinstance(value, str) or not value.strip():
            continue
        candidate = Path(value).expanduser()
        if candidate.is_absolute():
            try:
                candidate = plan.root / candidate.relative_to(previous)
            except ValueError:
                continue
        else:
            candidate = plan.root / candidate
        rebound = (plan.root / _relocated(str(candidate), plan.root, plan.root, plan)).resolve()
        if (rebound == plan.root or plan.root in rebound.parents) and rebound.exists():
            section[field] = str(rebound)
    after = tomlkit.dumps(document)
    if after != before:
        transaction.protect(path)
        atomic_bytes(path, after.encode('utf-8'))
