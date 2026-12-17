"""Coordinate format/layout and location inspection within one domain."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from fisch.run_data.api import ExperimentState, RunInventory
from .compatibility import inspect_run_compatibility
from .locations import LocationReport, inspect_locations
from .models import RunCompatibility


@dataclass(frozen=True)
class StructureReport:
    """
    Retain compatibility and location findings with their different remedies.
    """
    compatibility: RunCompatibility
    locations: LocationReport | None = None
    location_error: str | None = None


def inspect_structure(root: Path, *,
                      states: Sequence[ExperimentState] | None = None,
                      compatibility: RunCompatibility | None = None,
                      inventory: RunInventory | None = None,
                      ) -> StructureReport:
    """
    Inspect supported structure before checking saved paths and table identifiers.
    """
    status = compatibility if compatibility is not None else inspect_run_compatibility(root, states=states, inventory=inventory)
    if status.outdated:
        return StructureReport(status, location_error="Location inspection requires a supported run structure.")
    return StructureReport(status, inspect_locations(root, status.states))
