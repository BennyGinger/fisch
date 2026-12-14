"""Bind temporary processing permissions without changing portable experiment state."""

from collections.abc import Sequence
from dataclasses import replace

from fisch.environment.constant import StepName
from fisch.run_data.api import ExperimentState

ANALYSIS_STEPS = (StepName.EXTRACT, StepName.DISTANCE_PROFILE)


def scope_compacted_processing(states: Sequence[ExperimentState]) -> list[ExperimentState]:
    """
    Preserve compacted experiments while processing editable peers in a mixed run.
    """
    mixed = any(not state.compacted and not state.excluded for state in states)
    if not mixed:
        return list(states)
    scoped: list[ExperimentState] = []
    for state in states:
        if not state.compacted:
            scoped.append(state)
            continue
        allowed = ((state.execution_scope.get(state.workdir) or ())
                   if state.execution_scope is not None else ANALYSIS_STEPS)
        scope = {**(state.execution_scope or {}), state.workdir: tuple(step for step in allowed if step in ANALYSIS_STEPS)}
        scoped.append(replace(state, execution_scope=scope))
    return scoped
