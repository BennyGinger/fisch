from __future__ import annotations
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial
from typing import Any, Generic, Literal, Mapping, TypeVar
from fisch.environment.constant import ArtifactType, ArtifactName, StepName
from fisch.run_data.api import ExperimentState
from fisch.settings.models import SettingsModel


@dataclass(frozen=True, slots=True)
class StepProfile:
    """
    Describe a workflow step and the artifacts it consumes and produces.
    """
    step_name: StepName
    distribution: str
    input_artifact: ArtifactType
    output_artifact: ArtifactType
    output_name: ArtifactName
    input_alternatives: tuple[ArtifactType, ...] = ()
    additional_artifacts: tuple[ArtifactType, ...] = ()
    use_tracking_edits: bool = True
    reuse_tracking_final: bool = False


FischSettings = TypeVar("FischSettings", bound=SettingsModel)
TaskPool = Literal["cpu", "gpu"]
ItemRunner = Callable[[FischSettings, ExperimentState, StepProfile], list[ExperimentState]]
StepKind = Literal["automatic", "interactive"]


@dataclass(frozen=True, slots=True)
class StepSpec(Generic[FischSettings]):
    """
    Bind a step profile to its settings, runner, and execution requirements.
    """
    profile: StepProfile
    settings_model: type[FischSettings]
    item_runner: ItemRunner[FischSettings] | None
    pool: TaskPool
    kind: StepKind = "automatic"
    max_concurrency: int | None = None

    def __post_init__(self) -> None:
        """
        Validate and normalize the initialized fields.
        """
        if self.max_concurrency is not None and self.max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")
        if self.kind == "automatic" and self.item_runner is None:
            raise ValueError("Automatic workflow steps require an item runner.")
        if self.kind == "interactive" and self.item_runner is not None:
            raise ValueError("Interactive workflow steps cannot define an item runner.")

    @property
    def is_interactive(self) -> bool:
        """
        Return whether this step must be completed through a UI interaction.
        """
        return self.kind == "interactive"

    def model_validate(self, params: Mapping[str, Any]) -> FischSettings:
        """
        Validate step parameters using the registered settings model.
        """
        return self.settings_model.model_validate(params)


def item_runner_for(spec: StepSpec[FischSettings]) -> ItemRunner[FischSettings]:
    """
    Return an automatic runner and reject accidental interactive execution.
    """
    runner = spec.item_runner
    if runner is None:
        raise ValueError(f"Step {str(spec.profile.step_name)!r} requires the FIScH GUI.")
    return partial(_run_scoped, runner)


def _run_scoped(runner: ItemRunner[FischSettings],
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
    from fisch.legacy.api import legacy_final_without_raw
    if (getattr(profile, 'reuse_tracking_final', False) and not settings.overwrite and legacy_final_without_raw(state)):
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
