"""Runner-free descriptions of processing steps and their input requirements."""

from __future__ import annotations

from dataclasses import dataclass
from fisch.environment.constant import ArtifactType, ArtifactName, StepName


@dataclass(frozen=True, slots=True)
class ArtifactRequirement:
    """
    Describe a selected input, preferred saved variants and required acceptance.
    """
    artifact: ArtifactType
    preferred_artifacts: tuple[ArtifactType, ...] = ()
    required_step: StepName | None = None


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
    mask_requirement: ArtifactRequirement | None = None
