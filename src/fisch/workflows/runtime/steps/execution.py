"""Adapt automatic runners to the work accepted by workflow planning."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import partial
from typing import Any
from fisch.run_data.api import ExperimentState
from fisch.steps.api import StepProfile
from .models import FischSettings, ItemRunner, StepSpec


def item_runner_for(spec: StepSpec[FischSettings]) -> ItemRunner[FischSettings]:
    """
    Return an automatic runner and reject accidental interactive execution.
    """
    runner = spec.item_runner
    if runner is None:
        raise ValueError(f"Step {str(spec.profile.step_name)!r} requires the FIScH GUI.")
    return partial(_run_scoped, runner, spec.workflow_config)


def _run_scoped(runner: ItemRunner[FischSettings],
                workflow_config: Mapping[str, Any] | None,
                settings: FischSettings,
                state: ExperimentState,
                profile: StepProfile,
                ) -> list[ExperimentState]:
    """
    Run scheduled work, bypassing imported stages only when they are not overwritten.
    """
    if state.execution_scope is not None:
        steps = state.execution_scope.get(state.workdir, ())
        if profile.step_name not in steps:
            return [state]
    # Checkpoint inspection shares StepProfile; import it at execution time.
    from fisch.integrity.completion import checkpoint_complete
    if checkpoint_complete(state, profile, getattr(settings, 'overwrite', False)):
        return [state]
    from fisch.integrity.inputs.availability import reusable_output, ANALYSIS_STEPS
    from fisch.integrity.inputs import can_reuse_legacy_final
    if (profile.step_name == 'track' and workflow_config is not None
            and can_reuse_legacy_final(state, workflow_config, track_overwrite=settings.overwrite)):
        return [state]
    if profile.step_name in ("segment", "track", "repair_track") and reusable_output(state, profile, settings):
        return [state]
    if state.compacted and profile.step_name not in ANALYSIS_STEPS:
        if profile.step_name in state.completed_steps and not settings.overwrite:
            return [state]
        raise ValueError(f'{state.experiment_id}: compacted experiments allow analysis only. Rebuild before processing.')
    return runner(settings, state, profile)


def require_automatic_specs(specs: Iterable[StepSpec[Any]]) -> None:
    """
    Reject interactive steps before starting a headless workflow engine.
    """
    interactive = [str(spec.profile.step_name)
                   for spec in specs if spec.is_interactive]
    if interactive:
        names = ", ".join(repr(name) for name in interactive)
        raise ValueError(f"Interactive step(s) {names} require the FIScH GUI.")
