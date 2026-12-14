"""Coordinate reviewed rebuilds through file operations and normal workflow execution."""

from __future__ import annotations
from collections.abc import Callable, Mapping, Sequence
from typing import Any
from fisch.run_data.api import ExperimentState, discover_saved_states, compatible, read_metadata
from dataclasses import replace
import json
import tomlkit
from pathlib import Path
from fisch.environment import constant as cst
from fisch.channel_labels.lock import run_write_guard
from fisch.integrity.structure import inspect_run_compatibility
from fisch.tasks.analysis.aggregate import save_master_analysis_table
from fisch.settings.loader import run_config
from fisch.workflows.definitions.inputs import configured_profile
from fisch.integrity.artifacts import inspect_run
from .decisions import include_master_analysis
from fisch.integrity.artifacts import outdated_master_tables
from copy import deepcopy
from fisch.workflows.definitions.registry import REGISTRY
from fisch.tasks.analysis.extraction.compartment_export import compartment_export_paths
from fisch.tasks.analysis.extraction.manager import resolve_extraction_labels
from fisch.file_management import api as files
from fisch.file_management.api import PortablePlan, mark_upgrade_pending
from .models import RebuildPlan
from .planning import check_processing_space, execution_config, replacement_states


def rebuild_analysis_tables(root: Path, paths: Sequence[Path] | None = None, *, config: Mapping[str, Any] | None = None) -> None:
    """
    Regenerate outdated masters from verified active results under the writer lock.
    """
    with run_write_guard(root):
        states = discover_saved_states(root)
        outdated = outdated_master_tables(root, states)
        paths = outdated if paths is None else tuple(path for path in paths if path in outdated)
        if not paths:
            return
        config = run_config(root) if config is None else config
        report = inspect_run(root, config, pre_run=False)
        # This action explicitly requests combined analysis, including its prerequisites.
        config = include_master_analysis(config, report.outdated_masters, report.records)
        report = inspect_run(root, config, pre_run=False)
        if report.blocking_conflicts:
            raise ValueError('Rebuild the outdated experiment results before combined analysis.\n' + report.describe())
        with files.protect_files(root, paths):
            for kind, name in cst.MASTER_TABLES:
                if root / name in paths:
                    save_master_analysis_table(states, root, artifact_kind=kind, output_name=name)


def execute_plan(plan: RebuildPlan, run: Callable[[RebuildPlan], None]) -> None:
    """
    Call the normal GUI/CLI pipeline only after the processing preview is accepted.
    """
    with run_write_guard(plan.root):
        for path, size, modified in plan.fingerprints:
            if not path.is_file() or (path.stat().st_size, path.stat().st_mtime_ns) != (size, modified):
                raise ValueError(f'{path} changed after preview. Review the processing action again.')
        check_processing_space(plan)
        replaced = replacement_states(discover_saved_states(plan.root), plan.scope)
        if replaced:
            files.retain_rebuild_backups(plan.root, replaced)
    from fisch.file_management.tracking_legacy import relocate_legacy_tracking
    relocate_legacy_tracking(plan.root, [state for state in discover_saved_states(plan.root)
                                         if cst.StepName.TRACK in plan.scope.get(state.workdir, ())])
    if plan.scope:
        run(plan)
    with run_write_guard(plan.root):
        states = {state.workdir: state for state in discover_saved_states(plan.root)}
        _verify_processing_outputs(plan, states)
        full_scope = {folder: steps for folder, steps in plan.scope.items() if plan.fully_rebuilds(folder)}
        if full_scope:
            _finish_full_rebuild(replace(plan, scope=full_scope), states)
        _verify_processing_dependencies(plan)
        if plan.action == 'rebuild':
            mark_upgrade_pending(plan.root, False)
    if plan.master_tables:
        config = execution_config(run_config(plan.root), plan) if plan.scope else None
        rebuild_analysis_tables(plan.root, plan.master_tables, config=config)


def _verify_processing_outputs(plan: RebuildPlan, states: Mapping[Path, ExperimentState]) -> None:
    """
    Require every reviewed output to exist with current provenance after processing.
    """
    for folder, steps in plan.scope.items():
        state = states.get(folder)
        if state is not None and state.excluded:
            continue
        for step in steps:
            profile = REGISTRY[step].profile
            expected = folder / profile.output_name
            path = expected if expected.is_file() else state.artifact(profile.output_artifact) if state is not None else None
            if path is None or not path.is_file() or not compatible(read_metadata(path)):
                raise ValueError(f'Processing did not finish: {folder}, {step}. Completed files and backups are preserved; review Manage files to continue.')
            if plan.fully_rebuilds(folder) and read_metadata(path).custom_metadata.get('migration'):
                raise ValueError(f'Full rebuilding did not replace the migrated result: {path}. Your backup is preserved.')


def _verify_processing_dependencies(plan: RebuildPlan) -> None:
    """
    Apply the ordinary artifact checker to outputs produced by the reviewed work.
    """
    config = execution_config(run_config(plan.root), plan)
    report = inspect_run(plan.root, config, pre_run=False)
    unresolved = [record for record in report.conflicts
                  if record.path.parent in plan.scope and record.step in plan.scope[record.path.parent]]
    if unresolved:
        raise ValueError('Some rebuilt inputs still need attention:\n' + '\n'.join(
            f'{record.path}: {record.problem}' for record in unresolved))


def _finish_full_rebuild(plan: RebuildPlan, states: Mapping[Path, ExperimentState]) -> None:
    """
    Select retained outputs, then validate dependency findings before committing cleanup.
    """
    kept_paths: dict[Path, set[Path | None]] = {}
    for folder in plan.scope:
        state = states[folder]
        artifacts: dict[cst.ArtifactType, Path] = {kind: path for kind, path in state.artifacts.items()
                     if kind not in (cst.ARTI_IMG_COMPACTED, cst.ARTI_MASK_COMPACTED)}
        rebuilt = replace(state, artifacts=artifacts, compacted=False, migration_checkpoint=None)
        kept = {rebuilt.artifact(kind) for kind in artifacts}
        params = run_config(plan.root).get(cst.StepName.EXTRACT, {}).get('params', {})
        if params.get('compartments') and params.get('save_compartment_masks'):
            config = execution_config(run_config(plan.root), plan)
            profile = configured_profile(REGISTRY[cst.StepName.EXTRACT].profile, config)
            _, source = resolve_extraction_labels(rebuilt, profile)
            kept.update(compartment_export_paths(source))
        kept.update(folder / REGISTRY[step].profile.output_name for step in plan.scope[folder])
        kept_paths[folder] = kept
    selected = [states[folder] for folder in plan.scope]
    steps = {step for values in plan.scope.values() for step in values}
    with files.finalize_rebuild(plan.root, selected, kept_paths, tuple(steps)):
        _verify_processing_dependencies(plan)


def finish_upgrade(plan: PortablePlan, rebuild: Callable[[], None]) -> None:
    """
    Keep a failed/cancelled numerical upgrade visibly read-only and resumable.
    """
    pending = plan.root / '.pipeline' / 'upgrade_pending.json'
    if not plan.rebuild and not pending.exists():
        return
    scope = {state.workdir: state.completed_steps for state in plan.states
             if state.workdir in plan.rebuild_series}
    check_processing_space(RebuildPlan(plan.root, 'rebuild', scope, ()))
    mark_upgrade_pending(plan.root,
                         True,
                         [state for state in plan.states if state.workdir in plan.rebuild_series],
                         )
    required = json.loads(pending.read_text()).get("required_steps", {})
    rebuild()
    current = {state.workdir: state for state in discover_saved_states(plan.root)}
    for expected in plan.states:
        if expected.workdir.relative_to(plan.root).as_posix() not in required:
            continue
        state = current.get(expected.workdir)
        if state is None:
            raise ValueError(f'Upgrade incomplete: {expected.workdir}')
        for step in required.get(expected.workdir.relative_to(plan.root).as_posix(), expected.completed_steps):
            if step not in REGISTRY:
                continue
            path = state.artifact(REGISTRY[step].profile.output_artifact)
            if path is None or not path.is_file() or not compatible(read_metadata(path)):
                raise ValueError(f'Upgrade incomplete: {expected.workdir.name}, {step}. Completed work/history are retained; resume through Manage files.')
    status = inspect_run_compatibility(plan.root)
    remaining = [problem for problem in status.problems if not problem.startswith('An experiment upgrade')]
    if remaining:
        raise ValueError('Upgrade incomplete:\n' + '\n'.join(remaining))
    with run_write_guard(plan.root):
        with files.protect_files(plan.root, [plan.root / name for _, name in cst.MASTER_TABLES]):
            for kind, name in cst.MASTER_TABLES:
                save_master_analysis_table(list(current.values()),
                                           plan.root,
                                           artifact_kind=kind,
                                           output_name=name,
                                           )
    mark_upgrade_pending(plan.root, False)


def upgrade_execution_config(root: Path,
                             config: Mapping[str, Any],
                             settings_path: Path,
                             ) -> tuple[dict[str, Any], list[ExperimentState]]:
    """
    Select incompatible/pending series; a run-wide lock does not rebuild healthy data.
    """
    root = Path(root)
    marker = root / '.pipeline/upgrade_pending.json'
    required = json.loads(marker.read_text()).get('required_steps', {}) if marker.is_file() else {}
    target_paths = {root / path for path in required}
    force = False
    for path in inspect_run_compatibility(root).files:
        try:
            incompatible = not compatible(read_metadata(path))
        except (OSError, ValueError):
            incompatible = True
        if incompatible:
            target_paths.add(path.parent)
            force = True
    states = [state for state in discover_saved_states(root) if state.workdir in target_paths]
    if not states:
        raise ValueError('No matching experiments are available to resume this upgrade.')
    steps = {step for state in states for step in state.completed_steps}
    steps.update(step for values in required.values() for step in values)
    steps.add(cst.StepName.CONVERT)
    resolved = deepcopy(dict(config))
    document = tomlkit.parse(settings_path.read_text(encoding='utf-8'))
    for step in steps:
        if step not in cst.WORKFLOW_ORDER:
            continue
        resolved.setdefault(step, {})['enabled'] = True
        if force:
            resolved[step].setdefault('params', {})['overwrite'] = True
        if step not in document:
            document[step] = tomlkit.table()
        document[step]['enabled'] = True
    check_processing_space(RebuildPlan(root, 'rebuild',
                                          {state.workdir: tuple(steps) for state in states}, ()))
    files.publish_settings(settings_path, tomlkit.dumps(document))
    return resolved, states



def prepare_run(root: Path, states: Sequence[ExperimentState], config: Mapping[str, Any]) -> list[ExperimentState]:
    """
    Prepare legacy roles only where the accepted run will generate raw tracking.
    """
    from fisch.integrity.inputs.availability import can_reuse_legacy_final
    from fisch.legacy.api import effective_tracking_state, legacy_final_without_raw
    from fisch.file_management.tracking_legacy import relocate_legacy_tracking
    selected = [state for state in states if not state.excluded and legacy_final_without_raw(state) and not state.compacted
                and config.get(cst.StepName.TRACK, {}).get('enabled')
                and not can_reuse_legacy_final(state, config)
                and (state.execution_scope is None or cst.StepName.TRACK in state.execution_scope.get(state.workdir, ()))]
    if not selected:
        return list(states)
    relocate_legacy_tracking(root, selected)
    changed = {state.workdir for state in selected}
    saved = {state.workdir: state for state in discover_saved_states(root)}
    return [replace(saved[state.workdir], execution_scope=state.execution_scope,
                     acquisition_directory=state.acquisition_directory) if state.workdir in changed
            else effective_tracking_state(state) for state in states]
