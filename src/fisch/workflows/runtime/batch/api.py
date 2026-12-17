"""Orchestrate workflows that complete each step for the full batch."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from fisch.environment.constant import WORKFLOW_ORDER
from fisch.workflows.runtime.progress import RunProgress
from fisch.run_data.api import ExperimentState
from fisch.input_selection import active_states
from fisch.workflows.planning.scope import scope_compacted_processing
from fisch.workflows.runtime.resources import ScientificWorkers
from fisch.settings.loader import resolve_step_params
from fisch.workflows.runtime.steps.registry import REGISTRY
from fisch.workflows.runtime.batch.execution import execute_batch_step
from fisch.workflows.runtime.progress.reporting import WorkflowReporter
from fisch.workflows.runtime.steps.api import require_automatic_specs
from fisch.workflows.runtime.scheduler.planning import resolve_runtime_steps


def run_batch_workflow(effective_cfg: Mapping[str, Any],
                       exp_states: list[ExperimentState],
                       *,
                       run_progress: RunProgress | None = None,
                       terminal_progress: bool = True,
                       ) -> list[ExperimentState]:
    """
    Run every enabled workflow step across the entire experiment batch.
    """
    exp_states = scope_compacted_processing(active_states(exp_states))
    steps = resolve_runtime_steps(effective_cfg, registry=REGISTRY, workflow_order=WORKFLOW_ORDER)
    resolved_steps = [(step.spec, step.settings) for step in steps]
    enabled_steps = [step.spec.profile.step_name for step in steps]
    require_automatic_specs(spec for spec, _ in resolved_steps)
    reporter = (WorkflowReporter(run_progress, enabled_steps, exp_states)
                if run_progress is not None
                else None)

    with ScientificWorkers() as scientific_workers:
        for spec, settings in resolved_steps:
            exp_states = execute_batch_step(spec=spec,
                                            settings=settings,
                                            exp_states=exp_states,
                                            reporter=reporter,
                                            terminal_progress=terminal_progress,
                                            scientific_workers=scientific_workers,
                                            )

    return exp_states
