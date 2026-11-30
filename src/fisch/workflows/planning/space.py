"""Estimate the pending configured pipeline before any processing begins."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from fisch.environment import constant as cst
from fisch.integrity.space import processing_bytes
from fisch.workflows.definitions import DEFINITIONS
from fisch.workflows.experiments import ExperimentState
from fisch.workflows.artifacts.checkpoints import checkpoint_complete
from fisch.integrity.completion import decide_run
from fisch.file_management.guards import require_free_space


def _pending_outputs(state: ExperimentState, config: Mapping[str, Any]) -> int:
    """
    Count enabled unfinished or overwritten outputs within the reviewed scope.
    """
    count = 0
    for step in cst.WORKFLOW_ORDER:
        entry = config.get(step, {})
        if not entry.get('enabled'):
            continue
        if state.execution_scope is not None and step not in state.execution_scope.get(state.workdir, ()):
            continue
        profile = DEFINITIONS[step].profile
        overwrite = entry.get('params', {}).get('overwrite', False)
        if checkpoint_complete(state, profile, overwrite):
            continue
        if not decide_run(state, profile, overwrite).is_complete:
            count += 1
    return count


def require_pipeline_space(root: Path,
                           states: Sequence[ExperimentState],
                           config: Mapping[str, Any],
                           *,
                           additional_bytes: int = 0,
                           ) -> None:
    """
    Reject a run that cannot fit its estimated pending pipeline outputs.
    """
    require_processing_space(root, ((state, _pending_outputs(state, config)) for state in states),
                             additional_bytes=additional_bytes)


def require_processing_space(root: Path,
                             workloads: Iterable[tuple[ExperimentState, int]],
                             *, additional_bytes: int = 0,
                             ) -> None:
    """
    Reject processing when its existing output and backup budget cannot fit.
    """
    required = processing_bytes(workloads, additional_bytes=additional_bytes)
    require_free_space(root, required, action='run the requested processing')
