"""Combine source inspection with enabled-step requirements."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fisch.environment.constant import StepName
from fisch.workflows.experiments import (ExperimentState,
                                         collect_supported_files,
                                         discover_saved_states,
                                         active_raw_files)
from .models import RawInputReport
from .raw import inspect_raw_inputs
from .requirements import step_input_problems, workflow_step_problems


@dataclass(frozen=True)
class InputReport:
    """
    Retain raw metadata and the requirements of the requested workflow.
    """
    raw: RawInputReport
    step_problems: dict[StepName, str]

    @property
    def problems(self) -> tuple[str, ...]:
        """
        Return source and enabled-step problems without merging their details.
        """
        return (*self.raw.problems, *self.step_problems.values())


def inspect_inputs(root: Path, config: Mapping[str, Any], *,
                   states: Sequence[ExperimentState] | None = None,
                   ) -> InputReport:
    """
    Inspect active sources once and compare their metadata with enabled steps.
    """
    states = discover_saved_states(root) if states is None else states
    conversion = config.get("convert", {}).get("params", {})
    labels = conversion.get("channel_labels") or ()
    raw = inspect_raw_inputs(root, active_raw_files(collect_supported_files(root), states),
                             channel_labels=[labels] if isinstance(labels, str) else labels,
                             )
    selected = conversion.get("export_channels", "all")
    exported = None if selected == "all" else 1 if isinstance(selected, str) else len(selected)
    problems = {**workflow_step_problems(config), **step_input_problems(raw, exported)}
    return InputReport(raw, {step: problem for step, problem in problems.items() if config.get(step, {}).get("enabled")})
