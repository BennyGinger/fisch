"""Progress identifiers shared by interactive workflow paths."""

from fisch.environment.constant import ARTI_IMG
from fisch.run_data.api import ExperimentState


def input_progress_id(state: ExperimentState) -> str:
    """
    Identify raw inputs without collapsing materialized series branches.
    """
    if ARTI_IMG in state.artifacts:
        return state.experiment_id
    try:
        return state.original_image.as_posix()
    except KeyError:
        return state.experiment_id
