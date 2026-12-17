"""Build reconstruction plans from integrity findings."""

from __future__ import annotations
from collections.abc import Mapping, Sequence
from typing import Any
from fisch.run_data.api import ExperimentState, discover_saved_states, read_metadata, geometry
from fisch.input_selection import active_states
from fisch.file_management.api import scoped_states
import json
from pathlib import Path
from fisch.environment import constant as cst
from fisch.workflows.planning.space import require_processing_space
from fisch.run_data.layout import experiment_state_path
from fisch.settings.loader import run_config, run_settings_path
from fisch.workflows.planning.api import configured_profile
from fisch.integrity.artifacts import inspect_run
from .decisions import include_master_analysis, apply_decision
from fisch.integrity.artifacts import ArtifactReport
from copy import deepcopy
from fisch.steps.api import DEFINITIONS
from fisch.file_management import api as files
from .models import RebuildPlan
from fisch.integrity.api import inspect_run as inspect_integrity
from fisch.integrity.report import RunIntegrityReport, UnavailableInspection
from fisch.integrity.inputs.availability import AvailabilityReport


def _processing_plan(root: Path,
                      action: str,
                      scope: dict[Path, tuple[str, ...]],
                      explanation: str,
                      full_rebuild_series: tuple[Path, ...] = (),
                      *,
                      states: Sequence[ExperimentState] | None = None,
                      master_tables: tuple[Path, ...] = (),
                      legacy_series: tuple[Path, ...] = (),
                      ) -> RebuildPlan:
    """
    Capture the exact files and series/steps needed for a processing preview.
    """
    files = set()
    settings = run_settings_path(root)
    if settings.is_file():
        files.add(settings)
    files.update(path for path in master_tables if path.is_file())
    skipped: set[str] = set()
    rebuildable = _rebuildable_steps()
    states = list(discover_saved_states(root) if states is None else states)
    for state in states:
        if state.workdir not in scope and not master_tables:
            continue
        if state.workdir in scope:
            skipped.update(str(step) for step in state.completed_steps if step not in rebuildable)
        files.add(experiment_state_path(state.workdir))
        if state.original_image.is_file():
            files.add(state.original_image)
        files.update(path for path in state.workdir.glob('proc_*') if path.is_file())
    fingerprints = tuple((path, path.stat().st_size, path.stat().st_mtime_ns) for path in sorted(files))
    plan = RebuildPlan(Path(root), action, scope, fingerprints, explanation, full_rebuild_series, tuple(sorted(skipped)), master_tables, legacy_series)
    check_processing_space(plan, states=states)
    return plan


def check_processing_space(plan: RebuildPlan, *, states: Sequence[ExperimentState] | None = None) -> None:
    """
    Budget each scheduled output as one raw FIScH array or preserved final array.
    """
    states = list(discover_saved_states(plan.root) if states is None else states)
    replaced = replacement_states(states, plan.scope)
    backup_bytes = files.rebuild_backup_size(replaced)
    require_processing_space(plan.root, ((state, len(plan.scope.get(state.workdir, ()))) for state in states),
                             additional_bytes=backup_bytes)


def plan_full_rebuild(root: Path) -> RebuildPlan | None:
    """
    Rebuild every existing or enabled workflow result from its original acquisition.
    """
    config = run_config(root)
    states = active_states(discover_saved_states(root))
    if not states:
        return None
    for state in states:
        if not state.original_image.is_file():
            raise ValueError(f'Full rebuilding requires the original acquisition: {state.original_image}. No results have been changed.')
    scope = full_rebuild_scope(states, config)
    return _processing_plan(root,
                            'rebuild',
                            scope,
                            'Rebuild all experiment results from the original acquisitions with current processing settings.',
                            )


def full_rebuild_scope(states: Sequence[ExperimentState],
                       config: Mapping[str, Any],
                       *,
                       available: set[Path] | None = None,
                       ) -> dict[Path, tuple[str, ...]]:
    """
    Share full-rebuild scope calculation with pre-migration reconstruction previews.
    """
    states = active_states(states)
    if not states:
        return {}
    selected = {step for state in states for step in _full_rebuild_steps(state, config, available)}
    enabled = {str(step): {'enabled': step in selected} for step in cst.WORKFLOW_ORDER}
    steps = _full_rebuild_steps(states[0], enabled, available)
    return {state.workdir: steps for state in states}


def _rebuildable_steps() -> tuple[cst.StepName, ...]:
    """
    Limit automatic reconstruction to available numerical steps, preserving workflow order.
    """
    return tuple(step for step in cst.WORKFLOW_ORDER if step in DEFINITIONS and not DEFINITIONS[step].is_interactive)


def _full_rebuild_steps(state: ExperimentState,
                        config: Mapping[str, Any],
                        available: set[Path] | None = None,
                        ) -> tuple[str, ...]:
    """
    Include previous results, enabled work and the producers needed to rebuild them.
    """
    unavailable = {str(step) for step in state.completed_steps if step not in DEFINITIONS}
    unavailable.update(str(step) for step in cst.WORKFLOW_ORDER
                       if step not in DEFINITIONS and config.get(step, {}).get('enabled'))
    if unavailable:
        raise ValueError('Cannot complete rebuilding: processing steps are unavailable in this version: '
                         + ', '.join(sorted(unavailable))
                         + '. Rebuilding must stop before these steps. Existing results have not been changed.')
    steps: set[str] = {cst.StepName.CONVERT}
    for step in _rebuildable_steps():
        profile = DEFINITIONS[step].profile
        output = state.artifact(profile.output_artifact)
        existing = output is not None and (output in available if available is not None else output.is_file())
        if step in state.completed_steps or config.get(step, {}).get('enabled') or existing:
            steps.add(step)
    if cst.StepName.EXTRACT in steps and not steps.intersection({cst.StepName.SEGMENT, cst.StepName.TRACK, cst.StepName.REPAIR_TRACK}):
        steps.add(cst.StepName.SEGMENT)
    producers = {DEFINITIONS[name].profile.output_artifact: name for name in _rebuildable_steps()}
    while True:
        enabled = {str(step): {'enabled': step in steps} for step in cst.WORKFLOW_ORDER}
        required = set(steps)
        for step in steps:
            profile = configured_profile(DEFINITIONS[step].profile, enabled)
            required.update(producers[kind] for kind in (profile.input_artifact, *profile.additional_artifacts)
                            if kind in producers)
        if required == steps:
            return tuple(str(step) for step in cst.WORKFLOW_ORDER if step in steps)
        steps = required


def plan_downstream_update(root: Path) -> RebuildPlan | None:
    """
    Plan only processing affected by missing inputs or changed revisions.
    """
    config = run_config(root)
    report = inspect_run(root, config, pre_run=False)
    scope = _downstream_scope(report, config)
    return _processing_plan(root, 'downstream', scope, report.describe()) if scope else None


def _downstream_scope(report: ArtifactReport, config: Mapping[str, Any]) -> dict[Path, tuple[str, ...]]:
    """
    Resolve only stale outputs through the existing artifact-decision planner.
    """
    scope = {}
    for state in report.states:
        records = tuple(record for record in report.records if record.path.parent == state.workdir)
        if not any(record.problem and record.step is not None for record in records):
            continue
        local = ArtifactReport(records, (), (), (state,))
        baseline = json.loads(json.dumps(config))
        for step in cst.WORKFLOW_ORDER:
            baseline.setdefault(step, {'enabled': False, 'params': {}}).setdefault('params', {})['overwrite'] = False
        resolved = apply_decision(baseline, local, 'rebuild')
        steps = tuple(str(step) for step in cst.WORKFLOW_ORDER
                      if step in _rebuildable_steps() and resolved.get(step, {}).get('enabled')
                      and resolved[step].get('params', {}).get('overwrite'))
        if steps:
            scope[state.workdir] = steps
    return scope


def full_rebuild_folders(states: Sequence[ExperimentState]) -> tuple[Path, ...]:
    """
    Find compacted or migrated checkpoints that require complete reconstruction.
    """
    return tuple(state.workdir for state in active_states(states) if state.compacted or state.migration_checkpoint is not None)


def plan_rebuild(root: Path, *, inspection: RunIntegrityReport | None = None,
                          config: Mapping[str, Any] | None = None,
                          ) -> RebuildPlan | None:
    """
    Combine consistency repairs and reconstruction availability from one report.
    """
    config = run_config(root) if config is None else config
    inspection = inspect_rebuild(root, config) if inspection is None else inspection
    report = artifact_findings(inspection)
    availability = inspection.availability
    if not isinstance(availability, AvailabilityReport):
        reason = availability.reason if isinstance(availability, UnavailableInspection) else 'Availability was not inspected.'
        raise ValueError(reason)
    if report.outdated_masters:
        config = include_master_analysis(config, report.outdated_masters, report.records)
    scope = _downstream_scope(report, config)
    missing = _intermediate_scope(report, availability, config)
    for folder, steps in missing.items():
        scope[folder] = _ordered_steps((*scope.get(folder, ()), *steps))
    # A master-only refresh can reuse compacted measurements. Explicit full
    # reconstruction remains available through the existing full-rebuild API.
    full = () if report.analysis_only_rebuild else full_rebuild_folders(report.states)
    targets = [state for state in report.states if state.workdir in full]
    for state in targets:
        if not state.original_image.is_file():
            raise ValueError(f'Full rebuilding requires the original acquisition: {state.original_image}. No results have been changed.')
    scope.update(full_rebuild_scope(targets, config))
    stale = {record.path for record in report.conflicts}
    for state in report.states:
        if state.workdir in scope and state.workdir not in full:
            scope[state.workdir] = _required_inputs(state, scope[state.workdir], config, stale)
    selected = {step for steps in scope.values() for step in steps}
    masters = tuple(dict.fromkeys((*report.outdated_masters,
                    *(root / name for (_, name), step in zip(cst.MASTER_TABLES, (cst.StepName.EXTRACT, cst.StepName.DISTANCE_PROFILE))
                      if step in selected))))
    if not scope and not masters:
        return None
    legacy = tuple(finding.workdir for finding in availability.missing_intermediates
                   if finding.legacy_role_update and cst.StepName.TRACK in scope.get(finding.workdir, ()))
    return _processing_plan(root, 'required', scope,
                            'Restore the reviewed artifact consistency and reconstruction inputs. '
                            'Valid repaired finals and measurements are preserved unless their own inputs are outdated.\n\n'
                            + report.describe(), full, states=report.states, master_tables=masters, legacy_series=legacy)


def inspect_rebuild(root: Path, config: Mapping[str, Any], *,
                    states: Sequence[ExperimentState] | None = None,
                    ) -> RunIntegrityReport:
    """
    Obtain rebuild inputs from the existing read-only integrity domains once.
    """
    return inspect_integrity(root, config, checks=('artifacts', 'completion', 'availability'),
                              pre_run=False, states=states)


def artifact_findings(inspection: RunIntegrityReport) -> ArtifactReport:
    """
    Require a performed artifact inspection without converting failure into success.
    """
    report = inspection.artifacts
    if isinstance(report, UnavailableInspection):
        if report.cause is not None:
            raise report.cause
        raise ValueError(report.reason)
    if report is None:
        raise ValueError('Artifact inspection was not performed.')
    return report


def _ordered_steps(steps: Sequence[str]) -> tuple[str, ...]:
    """
    Deduplicate requested numerical producers in the configured workflow order.
    """
    selected = set(steps)
    return tuple(str(step) for step in cst.WORKFLOW_ORDER if step in selected)


def _required_inputs(state: ExperimentState, steps: Sequence[str], config: Mapping[str, Any], stale: set[Path]) -> tuple[str, ...]:
    """
    Expand only unavailable or inconsistent prerequisites of the reviewed outputs.
    """
    needed = set(steps)
    producers = {spec.profile.output_artifact: name for name, spec in DEFINITIONS.items() if not spec.is_interactive}
    pending = list(steps)
    while pending:
        step = pending.pop()
        enabled = deepcopy(dict(config))
        for name in needed:
            enabled.setdefault(name, {})['enabled'] = True
        profile = configured_profile(DEFINITIONS[step].profile, enabled)
        for kind in (profile.input_artifact, *profile.additional_artifacts):
            path = state.artifact(kind)
            if path is not None and path.is_file() and path not in stale:
                continue
            producer = producers.get(kind)
            if producer is None:
                raise ValueError(f'{state.workdir}: cannot rebuild {step}; required {kind} input is missing.')
            if producer not in needed:
                needed.add(producer)
                pending.append(producer)
    return _ordered_steps(tuple(needed))


def _intermediate_scope(report: ArtifactReport, availability: AvailabilityReport,
                         config: Mapping[str, Any],
                         ) -> dict[Path, tuple[str, ...]]:
    """
    Restore missing raw intermediates independently of valid historical finals.
    """
    states = {state.workdir: state for state in report.states}
    stale = {record.path for record in report.conflicts}
    return {finding.workdir: _required_inputs(states[finding.workdir], (finding.producer,), config, stale)
            for finding in availability.missing_intermediates if finding.workdir in states}


def execution_config(config: Mapping[str, Any], plan: RebuildPlan) -> dict[str, Any]:
    """
    Use existing settings; execution_scope narrows each series to reviewed work.
    """
    result = deepcopy(dict(config))
    steps = {step for values in plan.scope.values() for step in values}
    rebuildable = _rebuildable_steps()
    for step in cst.WORKFLOW_ORDER:
        entry = result.setdefault(step, {'enabled': False, 'params': {}})
        if step not in rebuildable:
            entry['enabled'] = False
            continue
        entry.setdefault('params', {})['overwrite'] = step in steps
        if step in steps:
            entry['enabled'] = True
        elif step not in (cst.StepName.CONVERT, cst.StepName.REGISTER_CHANNEL,
                          cst.StepName.REGISTER_TIME, cst.StepName.BG_SUB):
            entry['enabled'] = False
    if result.get(cst.StepName.EXTRACT, {}).get('enabled'):
        for producer in (cst.StepName.REPAIR_TRACK, cst.StepName.TRACK, cst.StepName.SEGMENT):
            if config.get(producer, {}).get('enabled'):
                result[producer]['enabled'] = True
                # Quantification alone may reuse accepted manual masks. A new
                # Tracking result must never revive the old editing interaction.
                if (producer == cst.StepName.TRACK and producer not in steps
                        and cst.StepName.EDIT_TRACK in DEFINITIONS
                        and config.get(cst.StepName.EDIT_TRACK, {}).get('enabled')):
                    entry = result[cst.StepName.EDIT_TRACK]
                    entry['enabled'] = True
                    entry.setdefault('params', {})['overwrite'] = False
                break
    return result


def geometry_reviews(root: Path, selected: Path | None = None) -> tuple[tuple[Path, Path], ...]:
    """
    Find drawings whose registration geometry needs explicit review.
    """
    result = []
    for state in scoped_states(discover_saved_states(root), selected):
        image = state.artifact(cst.ARTI_IMG)
        if image is None or not image.is_file():
            continue
        for template in (cst.REFERENCE_TEMPLATE, cst.ROI_TEMPLATE):
            for path in state.workdir.glob(template.format(label='*')):
                if geometry(read_metadata(path)) != geometry(read_metadata(image)):
                    result.append((path, image))
    return tuple(result)


def replacement_states(states: Sequence[ExperimentState], scope: Mapping[Path, Sequence[str]]) -> list[ExperimentState]:
    """
    Select experiments whose scheduled numerical outputs will replace existing files.
    """
    return [state for state in states if any(
        (path := state.artifact(DEFINITIONS[step].profile.output_artifact)) is not None and path.is_file()
        for step in scope.get(state.workdir, ()))]


def plan_tracking_intermediates(root: Path) -> RebuildPlan | None:
    """
    Preserve the focused compatibility API while sharing the combined planner helpers.
    """
    config = run_config(root)
    inspection = inspect_rebuild(root, config)
    report = artifact_findings(inspection)
    if not isinstance(inspection.availability, AvailabilityReport):
        raise ValueError('Availability inspection is unavailable.')
    scope = _intermediate_scope(report, inspection.availability, config)
    if not scope:
        return None
    legacy = tuple(finding.workdir for finding in inspection.availability.missing_intermediates if finding.legacy_role_update)
    return _processing_plan(root, 'update', scope,
                            'Back up historical repaired finals and restore genuine raw tracking with necessary prerequisites.',
                            states=report.states, legacy_series=legacy)
