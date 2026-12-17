"""Inspect recorded artifact inputs and propagate conflicts in workflow order."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from fisch.environment import constant as cst
from fisch.run_data.api import geometry, is_branch, read_metadata, ExperimentState
from fisch.integrity.artifacts.models import ArtifactRecord
from fisch.integrity.artifacts.settings import settings_problem
from fisch.integrity.artifacts.impact import overwrite_steps
from fisch.workflows.planning.api import configured_profile
from fisch.tasks.api import resolve_inputs
from fisch.steps.api import DEFINITIONS
from scope_io.metadata.models import ImageMetadata


def _propagate_conflicts(records: list[ArtifactRecord],
                         states_by_directory: Mapping[Path, ExperimentState],
                         config: Mapping[str, Any],
                         *,
                         pre_run: bool,
                         affected_folders: set[Path] | None = None,
                         ) -> list[ArtifactRecord]:
    """
    Propagate upstream conflicts until no additional artifacts become stale.
    """
    problems = {record.path.resolve(): record.problem for record in records if record.problem}
    overwritten = set(overwrite_steps(config)) if pre_run else set()
    for _ in range(len(records) + 1):
        changed = False
        updated: list[ArtifactRecord] = []
        for record in records:
            if affected_folders is not None and record.path.parent not in affected_folders:
                updated.append(record)
                continue
            state = states_by_directory.get(record.path.parent)
            if record.step in overwritten and _can_replace_result(record, state, config):
                updated.append(record)
                continue
            if is_branch(record.path):
                reason = _branch_problem(record, state, config)
                if reason:
                    problems[record.path.resolve()] = reason
                    changed = changed or not record.problem
                updated.append(replace(record, problem=reason))
                continue
            reason = record.problem
            if not reason:
                included = record.step is None or config.get(record.step, {}).get("enabled", False)
                reason = (_workflow_order_problem(record)
                          or (settings_problem(record, config) if included else "")
                          or _reference_problem(record, state, problems, pre_run=pre_run)
                          or (_configured_input_problem(record, state, config) if included else ""))
            if reason and not record.problem:
                changed = True
                problems[record.path.resolve()] = reason
                record = replace(record, problem=reason)
            updated.append(record)
        records = updated
        if not changed:
            break
    return records


def _can_replace_result(record: ArtifactRecord,
                        state: ExperimentState | None,
                        config: Mapping[str, Any],
                        ) -> bool:
    """
    Allow an intentional rerun to replace old settings or lineage when its inputs exist.
    """
    if record.problem or record.legacy or record.step is None or state is None:
        return False
    if state.compacted and record.step not in (cst.StepName.EXTRACT, cst.StepName.DISTANCE_PROFILE):
        return False
    try:
        resolve_inputs(state, configured_profile(DEFINITIONS[record.step].profile, config))
    except ValueError:
        return False
    return True


def _branch_problem(record: ArtifactRecord, state: ExperimentState | None, config: Mapping[str, Any]) -> str:
    """
    Check drawing geometry independently of image-intensity revisions.
    """
    image = (state.artifact(configured_profile(DEFINITIONS[cst.StepName.DISTANCE_PROFILE].profile, config).input_artifact)
             if state is not None else None)
    if state is not None and state.compacted:
        image = state.artifact(cst.ARTI_IMG)
    if image is not None and record.metadata is not None:
        try:
            if geometry(record.metadata) != geometry(read_metadata(image)):
                return "Registration geometry changed; review this REF/ROI drawing."
        except Exception as error:
            return str(error)
    return record.problem


def _reference_problem(record: ArtifactRecord,
                       state: ExperimentState | None,
                       problems: Mapping[Path, str],
                       *,
                       pre_run: bool,
                       ) -> str:
    """
    Find the first missing, stale or unreadable recorded input revision.
    """
    if record.metadata is None:
        return ""
    for ref in _recorded_inputs(record.metadata):
        if ref.get("external"):
            continue
        parent = (record.path.parent / ref["artifact_path"]).resolve()
        if state is not None and state.compacted and parent.parent == state.workdir and not parent.is_file():
            continue
        # Historical references identify revisions, not whichever new computation
        # now occupies the old raw-tracking filename.
        if parent.name in cst.RAW_TRACKING_NAMES:
            relocated = parent.with_name(cst.MASK_TRACK_REPAIRED)
            if relocated.is_file() and read_metadata(relocated).artifact.created_at == ref.get('created_at'):
                parent = relocated
        if parent in problems:
            return f"Upstream input is outdated: {parent.name}"
        if not parent.is_file():
            return f"Required input is missing: {parent.name}"
        try:
            stamp = read_metadata(parent).artifact.created_at
            if not stamp or stamp != ref.get("created_at"):
                return f"Input revision differs: {parent.name}"
        except Exception as error:
            return f"Cannot verify input {parent.name}: {error}"
    return ""


def _recorded_inputs(metadata: ImageMetadata) -> list[dict[str, Any]]:
    """
    Return structured input references; older string or absent forms have none.
    """
    refs = metadata.artifact.derived_from
    return refs if isinstance(refs, list) else []


def _workflow_order_problem(record: ArtifactRecord) -> str:
    """
    Compare portable executed ancestry to current order, even after compaction.
    """
    if record.metadata is None:
        return ""
    saved = record.metadata.custom_metadata.get("workflow_order")
    if saved is None:
        # Earlier artifacts are checked through their actual input references.
        return ""
    if (not isinstance(saved, list) or any(not isinstance(step, str) for step in saved)
            or len(saved) != len(set(saved)) or any(step not in cst.WORKFLOW_ORDER for step in saved)):
        return "Cannot verify recorded workflow order; rebuild this result."
    expected = [str(step) for step in cst.WORKFLOW_ORDER if step in saved]
    if saved != expected:
        return (f"Workflow order changed: recorded {' -> '.join(saved)}; "
                f"current {' -> '.join(expected)}. Rebuild this result.")
    return ""


def _configured_input_problem(record: ArtifactRecord,
                              state: ExperimentState | None,
                              config: Mapping[str, Any],
                              ) -> str:
    """
    Compare saved inputs with the enabled chain without inventing old lineage.
    """
    if (record.metadata is None or state is None or record.step is None
            or record.step in (cst.StepName.CONVERT, cst.StepName.EDIT_TRACK) or state.compacted):
        return ""
    if (record.step == cst.StepName.REPAIR_TRACK
            and "repair_track" not in record.metadata.custom_metadata.get("steps", {})):
        return ""
    try:
        profile = configured_profile(DEFINITIONS[record.step].profile, config)
        expected = resolve_inputs(state, profile)
        recorded = {(record.path.parent / ref["artifact_path"]).resolve()
                    for ref in _recorded_inputs(record.metadata)}
        for path in expected.values():
            if path.name == cst.MASK_TRACK_REPAIRED:
                final_metadata = read_metadata(path)
                if ('repair_track' not in final_metadata.custom_metadata.get('steps', {})
                        and any(ref.get('artifact_path') in cst.RAW_TRACKING_NAMES
                                and ref.get('created_at') == final_metadata.artifact.created_at
                                for ref in _recorded_inputs(record.metadata))):
                    continue
            if path.resolve() not in recorded:
                if record.metadata.custom_metadata.get("migration"):
                    return f"Upstream input {path.name} is now available or changed; the preserved migrated result has unverified lineage."
                return f"Configured input changed: {path.name}"
    except ValueError as error:
        if not record.metadata.custom_metadata.get("migration"):
            return str(error)
    return ""
