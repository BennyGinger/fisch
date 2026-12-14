"""Shared resource execution for batch and conveyor workflows."""

from typing import Any

from fisch.workflows.definitions.models import StepSpec
from .pools import ScientificWorkers, cpu_worker_limit


def uses_scientific_workers(spec: StepSpec[Any]) -> bool:
    """
    Route production scientific tasks through shared pools, retaining custom runners.
    """
    return (spec.profile.step_name in ('segment', 'track', 'repair_track')
            and spec.item_runner is not None and spec.item_runner.__module__.startswith('fisch.tasks.'))


__all__ = ['ScientificWorkers', 'cpu_worker_limit', 'uses_scientific_workers']
