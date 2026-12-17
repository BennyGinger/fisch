"""Runner bindings and scheduling requirements for workflow execution."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Generic, Literal, TypeVar
from fisch.run_data.api import ExperimentState
from fisch.settings.models import SettingsModel
from fisch.steps.api import StepProfile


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
    workflow_config: Mapping[str, Any] | None = None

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
