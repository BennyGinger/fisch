"""Inventory managed artifacts and missing prerequisites without changing files."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from fisch.environment import constant as cst
from fisch.legacy.api import tracking_output_role
from fisch.run_data.layout import is_internal_path
from fisch.run_data.api import is_branch, compatible, read_metadata, ExperimentState, RunInventory
from fisch.integrity.completion import checkpoint_complete
from fisch.integrity.artifacts.models import ArtifactRecord, ArtifactReport
from fisch.workflows.planning.api import configured_profile
from fisch.tasks.api import resolve_inputs
from fisch.steps.api import DEFINITIONS


def _collect_records(root: Path,
                     states: Sequence[ExperimentState],
                     states_by_directory: Mapping[Path, ExperimentState],
                     *,
                     pre_run: bool,
                     inventory: RunInventory | None = None,
                     previous: ArtifactReport | None = None,
                     affected_folders: set[Path] | None = None,
                     ) -> list[ArtifactRecord]:
    """
    Collect workflow outputs, then remaining managed files, without duplicates.
    """
    records: list[ArtifactRecord] = []
    seen: set[Path] = set()
    reusable = ({record.path.resolve(): record for record in previous.records
                 if affected_folders is not None and record.path.parent not in affected_folders}
                if previous is not None else {})
    for state in states:
        for path, step, problem in _state_outputs(state, pre_run=pre_run):
            _append_record(records, seen, path, step, problem, reusable=reusable)

    # Standalone files do not imply a new source experiment state.
    if inventory is None:
        paths = {path for name in cst.MANAGED_NAMES for path in root.rglob(name)}
        paths.update(root.rglob(cst.REFERENCE_TEMPLATE.format(label="*")))
        paths.update(root.rglob(cst.ROI_TEMPLATE.format(label="*")))
    else:
        paths = {path for path in inventory.files if path.name in cst.MANAGED_NAMES
                 or fnmatchcase(path.name, cst.REFERENCE_TEMPLATE.format(label='*'))
                 or fnmatchcase(path.name, cst.ROI_TEMPLATE.format(label='*'))}
    for path in sorted(paths):
        if is_internal_path(path, root):
            continue
        state = states_by_directory.get(path.parent)
        if state is not None and state.excluded:
            continue
        if (state is not None and state.artifact(cst.ARTI_IMG_RAW) is not None
                and not is_branch(path) and path.name in cst.LEGACY_RESULT_NAMES):
            # Retained earlier results are not active inputs.
            continue
        _append_record(records, seen, path, reusable=reusable)
    return records


def _state_outputs(state: ExperimentState, *, pre_run: bool) -> Iterator[tuple[Path, str | None, str]]:
    """
    Yield ordered step outputs and any additional canonical compacted outputs.
    """
    for step in cst.WORKFLOW_ORDER:
        if state.compacted and step not in (cst.StepName.EXTRACT, cst.StepName.DISTANCE_PROFILE):
            continue
        profile = DEFINITIONS[step].profile
        path = state.workdir / profile.output_name
        active_output = state.artifact(profile.output_artifact)
        if not path.is_file() and active_output is not None and active_output.is_file():
            path = active_output
        if step == cst.StepName.EDIT_TRACK:
            active = state.artifact(cst.ARTI_TRACK_EDITED) or state.artifact(cst.ARTI_TRACK)
            if active is not None and active.name in (cst.MASK_TRACK_EDITED, cst.MASK_TRACK_EDITED_FILTERED):
                path = active
        yield path, step, ""
    if state.compacted:
        problem = ""
        for kind in (cst.ARTI_IMG, cst.ARTI_TRACK, cst.ARTI_TRACK_REPAIRED, cst.ARTI_TRACK_EDITED, cst.ARTI_SEG):
            path = state.artifact(kind)
            if path is not None:
                yield path, None, problem


def _append_record(records: list[ArtifactRecord],
                   seen: set[Path],
                   path: Path,
                   step: str | None = None,
                   problem: str = "",
                   *, reusable: Mapping[Path, ArtifactRecord] | None = None,
                   ) -> None:
    """
    Read an existing artifact once, retaining its first workflow assignment.
    """
    if not path.is_file():
        return
    resolved = path.resolve()
    if resolved not in seen:
        cached = reusable.get(resolved) if reusable is not None else None
        records.append(cached if cached is not None else _record(path, step, problem))
        seen.add(resolved)


def _missing_input_records(states: Sequence[ExperimentState],
                           config: Mapping[str, Any],
                           *,
                           pre_run: bool,
                           ) -> list[ArtifactRecord]:
    """
    Report unavailable inputs for enabled work, allowing accepted checkpoints.
    """
    records: list[ArtifactRecord] = []
    for state in states:
        if state.compacted and not pre_run:
            continue
        for step in cst.WORKFLOW_ORDER:
            entry = config.get(step, {})
            if not entry.get("enabled"):
                continue
            if state.compacted and step not in (cst.StepName.EXTRACT, cst.StepName.DISTANCE_PROFILE):
                continue
            try:
                profile = configured_profile(DEFINITIONS[step].profile, config)
            except ValueError:
                # Workflow inclusion errors are reported by shared configuration validation.
                continue
            from fisch.integrity.inputs.availability import can_reuse_legacy_final
            if step == cst.StepName.TRACK and can_reuse_legacy_final(state, config):
                continue
            if checkpoint_complete(state, profile, entry.get("params", {}).get("overwrite", False)):
                continue
            output = state.artifact(profile.output_artifact)
            if output is not None and output.is_file():
                continue
            if not state.compacted and output is None and step not in state.completed_steps:
                # Future enabled work has no saved result to mark as outdated.
                continue
            try:
                resolve_inputs(state, profile)
            except ValueError as error:
                records.append(ArtifactRecord(state.workdir / profile.output_name, step, None, str(error)))
    return records


def _record(path: Path, step: str | None, problem: str = "") -> ArtifactRecord:
    """
    Read artifact metadata and turn compatibility/read failures into a record.
    """
    try:
        metadata = read_metadata(path)
        if tracking_output_role(metadata.custom_metadata) == "repaired" and step == cst.StepName.TRACK:
            step = cst.StepName.REPAIR_TRACK
        if step == cst.StepName.TRACK and tracking_output_role(metadata.custom_metadata) == 'unknown':
            problem = 'Cannot verify whether historical tracking includes repair. Review saved history or rebuild Tracking from a retained backup.'
        legacy = not compatible(metadata)
        if is_branch(path):
            return ArtifactRecord(path.resolve(), step, metadata, problem, False)
        if legacy:
            problem = "Earlier FIScH version or missing revision provenance: read-only; rebuilding is required."
        return ArtifactRecord(path.resolve(), step, metadata, problem, legacy)
    except Exception as error:
        return ArtifactRecord(path.resolve(), step, None, f"Cannot read artifact metadata: {error}", True)
