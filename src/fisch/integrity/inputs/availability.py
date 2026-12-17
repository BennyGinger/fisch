"""Check execution prerequisites separately from saved artifact freshness."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fisch.run_data.api import inspect_header, ExperimentState

from fisch.environment import constant as cst
from fisch.tasks.api import mask_requirement
from fisch.integrity.completion import decide_run
from fisch.legacy.api import legacy_final_without_raw
from fisch.legacy.api import tracking_output_role
from fisch.settings.loader import resolve_step_params
from fisch.settings.models import SettingsModel, TrackSettings, SegmentSettings, ConvertSettings
from fisch.steps.api import DEFINITIONS
from fisch.workflows.planning.api import configured_profile
from fisch.steps.api import StepProfile

ANALYSIS_STEPS = (cst.StepName.EXTRACT, cst.StepName.DISTANCE_PROFILE)


def reusable_output(state: ExperimentState, profile: StepProfile, settings: Any) -> bool:
    """
    Reuse completed channels without requiring deleted upstream intermediates.
    """
    if not decide_run(state, profile, settings.overwrite).is_complete:
        return False
    if profile.step_name not in (cst.StepName.TRACK, cst.StepName.SEGMENT):
        return True
    path = state.artifact(profile.output_artifact)
    if path is None:
        return False
    metadata, labels, _ = inspect_header(path)
    if profile.step_name == cst.StepName.TRACK and tracking_output_role(metadata.custom_metadata) != 'raw':
        return False
    requested = (settings.channel_to_track if profile.step_name == cst.StepName.TRACK
                 else [channel.channel for channel in settings.channels])
    return set(requested) <= set(labels)


def can_reuse_legacy_final(state: ExperimentState,
                          config: Mapping[str, Any],
                          *,
                          track_overwrite: bool | None = None,
                          ) -> bool:
    """
    Preserve verified historical finals when neither raw nor repaired work is requested.
    """
    overwrite = config.get('track', {}).get('params', {}).get('overwrite', False) if track_overwrite is None else track_overwrite
    return (legacy_final_without_raw(state) and bool(config.get('repair_track', {}).get('enabled'))
            and not config.get('repair_track', {}).get('params', {}).get('overwrite', False)
            and not overwrite)


def availability_problems(states: Sequence[ExperimentState], config: Mapping[str, Any]) -> dict[str, str]:
    """
    Require saved or planned inputs for each included task and active experiment.
    """
    problems: dict[str, str] = {}
    for state in states:
        if state.excluded:
            continue
        available: set[str] = set()
        channel_sets: dict[str, set[str]] = {}
        for kind in state.artifacts:
            path = state.artifact(kind)
            if path is not None and path.is_file():
                available.add(kind)
                if kind != cst.ARTI_RAW and path.suffix.lower() in ('.tif', '.tiff'):
                    channel_sets[kind] = set(inspect_header(path)[1])
        for step in cst.WORKFLOW_ORDER:
            entry = config.get(step, {})
            if not entry.get('enabled'):
                continue
            profile = configured_profile(DEFINITIONS[step].profile, config)
            if state.execution_scope is not None and step not in (state.execution_scope.get(state.workdir) or ()):
                continue
            try:
                settings = DEFINITIONS[step].model_validate(resolve_step_params(step, entry))
            except (TypeError, ValueError):
                missing = [kind for kind in (profile.input_artifact, *profile.additional_artifacts) if kind not in available]
                if missing:
                    problems.setdefault(step, f'{state.experiment_id}: {step} requires {", ".join(missing)}; enable its producer or rebuild the missing input.')
                continue  # Settings validation reports malformed drafts separately.
            if isinstance(settings, SegmentSettings) and not settings.channels:
                problems.setdefault(step, f'{state.experiment_id}: Segmentation requires at least one configured target channel.')
                continue
            if reusable_output(state, profile, settings):
                available.add(profile.output_artifact)
                continue
            if step == cst.StepName.TRACK and can_reuse_legacy_final(state, config):
                continue
            if step == cst.StepName.TRACK:
                occupied = state.workdir / profile.output_name
                full_rebuild = state.execution_scope is not None and 'convert' in (state.execution_scope.get(state.workdir) or ())
                if (occupied.is_file() and not full_rebuild
                        and tracking_output_role(inspect_header(occupied)[0].custom_metadata) != 'raw'):
                    problems.setdefault(step, f'{state.experiment_id}: historical tracking occupies the raw output. Use Manage files to back up and update tracking roles before rebuilding.')
                    continue
            if state.compacted and step not in ANALYSIS_STEPS:
                if step in state.completed_steps and not settings.overwrite:
                    continue
                problems.setdefault(step, f'{state.experiment_id}: compacted experiments allow analysis only. Rebuild before {step}.')
                continue
            required = [profile.input_artifact, *profile.additional_artifacts]
            if state.compacted and step in ANALYSIS_STEPS:
                required[0] = cst.ARTI_IMG
            if (profile.step_name == cst.StepName.EXTRACT
                    and cst.ARTI_TRACK_EDITED in mask_requirement(profile).preferred_artifacts
                    and cst.ARTI_TRACK_EDITED in available):
                required = [cst.ARTI_TRACK_EDITED if kind in (cst.ARTI_TRACK, cst.ARTI_TRACK_REPAIRED) else kind for kind in required]
            missing = [kind for kind in required if kind not in available]
            if missing:
                problems.setdefault(step, f'{state.experiment_id}: {step} requires {", ".join(missing)}; enable its producer or rebuild the missing input.')
                continue
            if step == cst.StepName.REPAIR_TRACK and (raw := state.artifact(cst.ARTI_TRACK)) is not None and raw.is_file():
                metadata, _, axes = inspect_header(raw)
                if tracking_output_role(metadata.custom_metadata) != 'raw':
                    problems.setdefault(step, f'{state.experiment_id}: Repair requires verified raw tracking. Rebuild Tracking first.')
                    continue
                if axes not in ('TYX', 'TCYX', 'CTYX'):
                    problems.setdefault(step, f'{state.experiment_id}: Repair requires 2D time-series masks (TYX).')
                    continue
            requested_labels = _requested_labels(settings)
            if step == cst.StepName.CONVERT and requested_labels:
                channel_sets[profile.output_artifact] = requested_labels
            if requested_labels and step != cst.StepName.CONVERT and profile.input_artifact in channel_sets:
                absent = requested_labels - channel_sets[profile.input_artifact]
                if absent:
                    problems.setdefault(step, f'{state.experiment_id}: {step} input lacks channels: {", ".join(sorted(absent))}.')
                    continue
            available.add(profile.output_artifact)
            if requested_labels:
                channel_sets[profile.output_artifact] = requested_labels
            elif profile.input_artifact in channel_sets:
                channel_sets[profile.output_artifact] = channel_sets[profile.input_artifact]
            if profile.output_artifact in cst.IMAGE_STAGE_ARTIFACTS:
                available.add(cst.ARTI_IMG)
    return problems


def require_available_inputs(states: Sequence[ExperimentState], config: Mapping[str, Any]) -> None:
    """
    Stop before execution when an included step cannot obtain its required input.
    """
    problems = availability_problems(states, config)
    if problems:
        raise ValueError('\n'.join(problems.values()))


def _requested_labels(settings: SettingsModel) -> set[str]:
    """
    Return configured target labels for steps that select channels explicitly.
    """
    if isinstance(settings, TrackSettings):
        return set(settings.channel_to_track)
    if isinstance(settings, SegmentSettings):
        return {channel.channel for channel in settings.channels}
    if isinstance(settings, ConvertSettings):
        return set(settings.channel_labels or [])
    return set()


@dataclass(frozen=True)
class MissingIntermediate:
    """
    Describe a missing reconstruction input without invalidating its usable final.
    """
    workdir: Path
    artifact_kind: cst.ArtifactType
    producer: cst.StepName
    reason: str
    legacy_role_update: bool = False


@dataclass(frozen=True)
class AvailabilityReport:
    """
    Keep execution blockers separate from optional reconstruction findings.
    """
    step_problems: dict[str, str]
    missing_intermediates: tuple[MissingIntermediate, ...] = ()
    analysis_only: tuple[Path, ...] = ()


def inspect_availability(states: Sequence[ExperimentState], config: Mapping[str, Any]) -> AvailabilityReport:
    """
    Expose existing availability checks and historical intermediate classification.
    """
    findings: list[MissingIntermediate] = []
    for state in states:
        if state.excluded or state.compacted or not legacy_final_without_raw(state):
            continue
        final = state.artifact(cst.ARTI_TRACK_REPAIRED)
        findings.append(MissingIntermediate(state.workdir, cst.ARTI_TRACK, cst.StepName.TRACK,
                                             'Verified repaired masks remain usable; genuine raw tracking is missing.',
                                             final is not None and final.name in cst.RAW_TRACKING_NAMES))
    return AvailabilityReport(availability_problems(states, config), tuple(findings),
                              tuple(state.workdir for state in states if state.compacted and not state.excluded))
