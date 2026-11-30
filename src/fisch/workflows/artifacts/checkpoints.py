"""Accepted checkpoint semantics shared by execution and inspection."""

from fisch.environment import constant as cst
from fisch.workflows.definitions.models import StepProfile
from fisch.workflows.definitions.inputs import IMAGE_OUTPUTS
from fisch.workflows.experiments import ExperimentState


def checkpoint_complete(state: ExperimentState, profile: StepProfile, overwrite: bool = False) -> bool:
    """
    Earlier stages are represented by the checkpoint unless explicitly overwritten.
    """
    checkpoint = state.migration_checkpoint
    if checkpoint is None or overwrite or profile.step_name not in cst.WORKFLOW_ORDER:
        return False
    if profile.step_name not in IMAGE_OUTPUTS:
        return False
    path = state.artifact(IMAGE_OUTPUTS[cst.StepName(checkpoint)])
    return bool(path is not None and path.is_file() and
                cst.WORKFLOW_ORDER.index(profile.step_name) <= cst.WORKFLOW_ORDER.index(checkpoint))

