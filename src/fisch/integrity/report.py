"""Run-wide and step-wise inspection results without execution behaviour."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fisch.run_data.api import RunInventory
    from .artifacts import ArtifactRecord, ArtifactReport
    from .completion import RunDecision
    from .inputs import InputReport
    from .inputs.availability import AvailabilityReport
    from .space import SpaceReport
    from .structure import StructureReport


@dataclass(frozen=True)
class UnavailableInspection:
    """
    Explain why a requested inspection could not be performed.
    """
    reason: str
    cause: OSError | ValueError | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class StepArtifactReport:
    """
    Reference the findings for one series/step without rereading its artifacts.
    """
    records: tuple[ArtifactRecord, ...] = ()

    @property
    def conflicts(self) -> tuple[ArtifactRecord, ...]:
        """
        Return this step's invalid or unverifiable artifacts.
        """
        return tuple(record for record in self.records if record.problem)


@dataclass(frozen=True)
class StepIntegrityReport:
    """
    Keep completion distinct from the integrity of a step's saved outputs.
    """
    artifacts: StepArtifactReport | UnavailableInspection | None = None
    completion: RunDecision | UnavailableInspection | None = None


@dataclass(frozen=True)
class RunIntegrityReport:
    """
    Collect named domain reports and step results indexed by series and step.
    """
    structure: StructureReport | UnavailableInspection | None = None
    inputs: InputReport | UnavailableInspection | None = None
    artifacts: ArtifactReport | UnavailableInspection | None = None
    space: SpaceReport | UnavailableInspection | None = None
    steps: dict[str, dict[str, StepIntegrityReport]] = field(default_factory=dict)
    availability: AvailabilityReport | UnavailableInspection | None = None

    inventory: RunInventory | UnavailableInspection | None = None
