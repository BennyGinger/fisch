"""Interpret historical tracking roles without changing recorded computations."""

from dataclasses import replace

from fisch.run_data.api import inspect_header, ExperimentState

from fisch.environment import constant as cst
from fisch.legacy.tracking import tracking_output_role


def effective_tracking_state(state: ExperimentState) -> ExperimentState:
    """
    Expose a verified old repaired final under its actual role, preserving history.
    """
    path = state.artifact(cst.ARTI_TRACK)
    if path is None or not path.is_file():
        return state
    artifacts = dict(state.artifacts)
    completed = state.completed_steps
    if path.name in (cst.MASK_TRACK_EDITED, cst.MASK_TRACK_EDITED_FILTERED):
        artifacts[cst.ARTI_TRACK_EDITED] = artifacts.pop(cst.ARTI_TRACK)
        raw = next((state.workdir / name for name in cst.RAW_TRACKING_NAMES if (state.workdir / name).is_file()), None)
        if raw is not None:
            artifacts[cst.ARTI_TRACK] = raw.relative_to(state.workdir)
        return effective_tracking_state(replace(state, artifacts=artifacts))
    try:
        role = tracking_output_role(inspect_header(path)[0].custom_metadata)
    except (OSError, ValueError):
        return state
    if role != 'repaired':
        return state
    artifacts[cst.ARTI_TRACK_REPAIRED] = artifacts.pop(cst.ARTI_TRACK)
    if cst.StepName.REPAIR_TRACK not in completed:
        completed = (*completed, cst.StepName.REPAIR_TRACK)
    return replace(state, artifacts=artifacts, completed_steps=completed)


def legacy_final_without_raw(state: ExperimentState) -> bool:
    """
    Identify a preserved repaired final whose genuine raw intermediate is absent.
    """
    raw = state.artifact(cst.ARTI_TRACK)
    final = state.artifact(cst.ARTI_TRACK_REPAIRED)
    if (raw is not None and raw.is_file()) or final is None or not final.is_file():
        return False
    try:
        custom = inspect_header(final)[0].custom_metadata
        return tracking_output_role(custom) == 'repaired' and 'repair_track' not in custom.get('steps', {})
    except (OSError, ValueError):
        return False
