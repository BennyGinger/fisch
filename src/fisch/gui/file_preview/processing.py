"""Translate reviewed numerical rebuild scopes into file previews."""

from collections.abc import Mapping
from dataclasses import replace
from typing import Any
from pathlib import Path

from fisch.environment import constant as cst
from fisch.tasks.api import mask_requirement
from fisch.gui.file_preview.models import PreviewFile, PreviewGroup, file_stage, file_title
from fisch.tasks.analysis.extraction.compartment_export import compartment_export_paths
from fisch.run_data.api import is_branch, ExperimentState, discover_saved_states
from fisch.workflows.planning.api import configured_profile
from fisch.steps.api import StepProfile
from fisch.steps.api import DEFINITIONS
from fisch.settings.loader import run_config
from fisch.rebuild.api import RebuildPlan, execution_config, full_rebuild_scope
from fisch.file_management.api import PortablePlan
from fisch.gui.file_preview.portable import portable_groups


def _existing_files(state: ExperimentState) -> dict[Path, PreviewFile]:
    """
    Include actual saved artifacts and manual drawings as preserved inputs.
    """
    producers = {spec.profile.output_artifact: name for name, spec in DEFINITIONS.items()}
    files: dict[Path, PreviewFile] = {}
    for kind in state.artifacts:
        path = state.artifact(kind)
        if path is not None and path.is_file():
            step = producers.get(kind)
            files[path] = PreviewFile(path, file_title(path, step), stage=file_stage(path, step), branch=is_branch(path))
    for name in cst.MANAGED_NAMES:
        path = state.workdir / name
        if path.is_file() and path not in files:
            files[path] = PreviewFile(path, file_title(path), stage=file_stage(path))
    for template in (cst.REFERENCE_TEMPLATE, cst.ROI_TEMPLATE):
        for path in state.workdir.glob(template.format(label='*')):
            files[path] = PreviewFile(path, file_title(path), branch=True)
    return files


def _planned_inputs(state: ExperimentState, profile: StepProfile, known: dict[str, Path]) -> list[Path]:
    """
    Resolve saved or future paths without requiring planned outputs to exist yet.
    """
    inputs = next(([known[kind]] for kind in (profile.input_artifact, *profile.input_alternatives) if kind in known), [])
    for kind in profile.additional_artifacts:
        selected = (cst.ARTI_TRACK_EDITED if profile.step_name == cst.StepName.EXTRACT
                    and cst.ARTI_TRACK_EDITED in mask_requirement(profile).preferred_artifacts and kind in (cst.ARTI_TRACK, cst.ARTI_TRACK_REPAIRED)
                    and cst.ARTI_TRACK_EDITED in known else kind)
        if selected in known:
            inputs.append(known[selected])
    if profile.step_name in (cst.StepName.EXTRACT, cst.StepName.DISTANCE_PROFILE):
        inputs.extend(state.workdir.glob(cst.REFERENCE_TEMPLATE.format(label='*')))
        if profile.step_name == cst.StepName.DISTANCE_PROFILE:
            inputs.extend(state.workdir.glob(cst.ROI_TEMPLATE.format(label='*')))
    return inputs


def _add_compartments(files: dict[Path, PreviewFile],
                      known: dict[str, Path],
                      edges: set[tuple[Path, Path]],
                      profile: StepProfile,
                      ) -> set[Path]:
    """
    Add enabled compartment exports as children of the active planned full mask.
    """
    kinds = profile.additional_artifacts
    if cst.ARTI_TRACK_EDITED in mask_requirement(profile).preferred_artifacts and cst.ARTI_TRACK_EDITED in known:
        kinds = (cst.ARTI_TRACK_EDITED,)
    source = next((known[kind] for kind in kinds if kind in known), None)
    if source is None:
        return set()
    tracked = cst.ARTI_SEG not in kinds
    files[source] = replace(files[source], title='Tracked (full)' if tracked else 'Segmented (full)')
    outputs = set(compartment_export_paths(source))
    for output in outputs:
        existing = files.get(output)
        files[output] = PreviewFile(output, file_title(output), 'rebuild' if existing is not None else 'create',
                                    'Compartment mask export is enabled in the reviewed settings.',
                                    source=existing.source if existing is not None else None,
                                    stage=file_stage(output, cst.StepName.EXTRACT))
        edges.add((source, output))
    return outputs


def _mark_superseded(files: dict[Path, PreviewFile], known: dict[str, Path], outputs: set[Path]) -> None:
    """
    Mirror full-rebuild cleanup while retaining originals in the reviewed backup.
    """
    kept = {path for kind, path in known.items() if kind not in (cst.ARTI_IMG_COMPACTED, cst.ARTI_MASK_COMPACTED)} | outputs
    for path in list(files):
        if path.name in cst.MANAGED_NAMES and path not in kept:
            files[path] = replace(files[path], action='remove', detail='Superseded after successful rebuilding. The original is retained in the rebuild backup.')


def _processing_group(state: ExperimentState,
                      steps: tuple[str, ...],
                      config: Mapping[str, Any],
                      full_rebuild: bool,
                      existing_files: dict[Path, PreviewFile] | None = None,
                      ) -> PreviewGroup:
    """
    Resolve planned inputs from the same profiles and enabled chain used during execution.
    """
    files = dict(existing_files) if existing_files is not None else _existing_files(state)
    known = {str(kind): path for kind in state.artifacts
             if (path := state.artifact(kind)) is not None and path in files}
    edges: set[tuple[Path, Path]] = set()
    outputs: set[Path] = set()
    geometry_source: Path | None = None
    for step in steps:
        profile = configured_profile(DEFINITIONS[step].profile, config)
        output = state.workdir / profile.output_name
        inputs = _planned_inputs(state, profile, known)
        existing = files.get(output)
        files[output] = PreviewFile(output, file_title(output, step), 'rebuild' if existing is not None else 'create',
                                    'Recreated from the reviewed processing inputs. Existing results are backed up first.',
                                    source=existing.source if existing is not None else None,
                                    stage=file_stage(output, step))
        edges.update((source, output) for source in inputs if source != output)
        outputs.add(output)
        known[profile.output_artifact] = output
        if profile.output_artifact in cst.IMAGE_STAGE_ARTIFACTS:
            known[cst.ARTI_IMG] = output
        if step in (cst.StepName.CONVERT, cst.StepName.REGISTER_CHANNEL, cst.StepName.REGISTER_TIME):
            geometry_source = output
    registration = any(step in steps for step in (cst.StepName.REGISTER_CHANNEL, cst.StepName.REGISTER_TIME))
    drawings = [path for path in files if is_branch(path)]
    for path in drawings:
        files[path] = replace(files[path], action='review' if registration else 'keep',
                               detail='Drawing pixels are preserved. Review alignment after registration changes.' if registration else
                                      'Drawing pixels are preserved; intensity changes do not change geometry.')
    geometry_edges = tuple((geometry_source, path) for path in drawings) if geometry_source is not None else ()
    params = config.get(cst.StepName.EXTRACT, {}).get('params', {})
    if cst.StepName.EXTRACT in steps and params.get('compartments') and params.get('save_compartment_masks'):
        outputs.update(_add_compartments(files, known, edges, configured_profile(DEFINITIONS[cst.StepName.EXTRACT].profile, config)))
    if full_rebuild:
        _mark_superseded(files, known, outputs)
    return PreviewGroup(state.workdir, tuple(files.values()), tuple(sorted(edges)), geometry_edges, planned_edges=True)


def processing_groups(plan: RebuildPlan) -> tuple[PreviewGroup, ...]:
    """
    Build previews for the exact experiments and steps in an accepted processing scope.
    """
    states = {state.workdir: state for state in discover_saved_states(plan.root)}
    config = execution_config(run_config(plan.root), plan)
    groups = tuple(_processing_group(states[folder], steps, config, plan.fully_rebuilds(folder)) for folder, steps in plan.scope.items())
    if plan.master_tables:
        masters = tuple(PreviewFile(path, path.stem.replace('_', ' ').capitalize(),
                                     'regenerate' if path.is_file() else 'create',
                                     'Combine verified individual measurements after the listed numerical work.') for path in plan.master_tables)
        groups = (*groups, PreviewGroup(plan.root, masters))
    return groups


def migration_rebuild_groups(plan: PortablePlan) -> tuple[PreviewGroup, ...]:
    """
    Project full reconstruction onto migrated destinations without moving or rebuilding files.
    """
    migrated = {group.directory: {item.path: item for item in group.files} for group in portable_groups(plan)}
    available = {path for files in migrated.values() for path in files}
    config = run_config(plan.root)
    scope = full_rebuild_scope(plan.states, config, available=available)
    selected = {step for steps in scope.values() for step in steps}
    enabled = {**config, **{str(step): {**config.get(step, {}), 'enabled': step in selected} for step in cst.WORKFLOW_ORDER}}
    return tuple(_processing_group(state, scope[state.workdir], enabled, True, migrated[state.workdir]) for state in plan.states)
