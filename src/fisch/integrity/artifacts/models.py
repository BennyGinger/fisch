"""Read-only inspection reports shared by checks, runtime and user interfaces."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fisch.workflows.experiments import ExperimentState
from scope_io.metadata.models import ImageMetadata


@dataclass(frozen=True)
class ArtifactRecord:
    """
    One artifact's workflow assignment, metadata and detected problem.
    """
    path: Path
    step: str | None
    metadata: ImageMetadata | None
    problem: str = ""
    legacy: bool = False


@dataclass(frozen=True)
class ArtifactReport:
    """
    Artifact findings and the consequences requiring an explicit response.
    """
    records: tuple[ArtifactRecord, ...]
    overwritten: tuple[str, ...]
    affected: tuple[str, ...]
    states: tuple[ExperimentState, ...]
    disabled_steps: tuple[str, ...] = ()
    outdated_masters: tuple[Path, ...] = ()

    @property
    def conflicts(self) -> tuple[ArtifactRecord, ...]:
        """
        Return records with a detected input or compatibility problem.
        """
        return tuple(record for record in self.records if record.problem)

    @property
    def legacy(self) -> bool:
        """
        Return whether any recorded artifact requires migration or rebuilding.
        """
        return any(record.legacy for record in self.records)

    @property
    def blocking_conflicts(self) -> tuple[ArtifactRecord, ...]:
        """
        Preserve stale bypassed results without requiring a processing decision.
        """
        from fisch.environment.constant import StepName
        from fisch.workflows.artifacts import is_branch

        analyses_bypassed = {StepName.EXTRACT, StepName.DISTANCE_PROFILE} <= set(self.disabled_steps)
        return tuple(record for record in self.conflicts if record.legacy or (
            record.step not in self.disabled_steps and not (analyses_bypassed and is_branch(record.path))))

    @property
    def warnings(self) -> tuple[str, ...]:
        """
        Summarize preserved bypassed results that are stale or affected by an overwrite.
        """
        from fisch.integrity.artifacts.impact import overwrite_dependents
        from fisch.integrity.artifacts.tables import master_analysis_steps

        affected = (*self.conflicts, *overwrite_dependents(self.records, self.overwritten))
        steps = {record.step for record in affected if record.step in self.disabled_steps and record.step is not None}
        steps.update(step for step in master_analysis_steps(tuple(path for path in self.outdated_masters if path.is_file()))
                     if step in self.disabled_steps)
        return tuple(f"Bypassed step '{step}': existing results are preserved and may be outdated. "
                     "They will be checked before reuse when this step is included again." for step in sorted(steps))

    @property
    def needs_decision(self) -> bool:
        """
        Return whether conflicts or overwrites affecting saved downstream files need review.
        """
        from fisch.integrity.artifacts.impact import overwrite_affects_existing
        from fisch.integrity.artifacts.tables import master_analysis_steps

        existing_masters = tuple(path for path in self.outdated_masters if path.is_file())
        included_masters = any(step not in self.disabled_steps and step not in self.overwritten
                               for step in master_analysis_steps(existing_masters))
        return bool(included_masters or self.blocking_conflicts
                    or overwrite_affects_existing(self.records, self.overwritten, self.disabled_steps))

    @property
    def analysis_only_rebuild(self) -> bool:
        """
        Identify master rebuilds that can reuse valid individual measurements.
        """
        from fisch.integrity.artifacts.tables import master_analysis_steps

        producers = master_analysis_steps(self.outdated_masters)
        stale_measurements = any(record.problem and record.step in producers for record in self.records)
        return bool(self.outdated_masters and not self.blocking_conflicts and not stale_measurements)

    def describe(self) -> str:
        """
        Format conflicts, overwrite requests and rebuild outputs for review.
        """
        lines: list[str] = []
        if self.outdated_masters:
            lines.append('Combined analysis no longer matches the active experiments or their results:')
            lines.extend(f'  {path}' for path in self.outdated_masters)
        for record in self.records:
            if record.problem:
                lines.append(f"{record.path}\n  {record.problem}")
        if self.overwritten:
            lines.append("\nRequested overwrite: " + ", ".join(self.overwritten))
        if self.affected:
            lines.append("\nAffected downstream steps (including currently disabled steps): " + ", ".join(self.affected))
            for record in self.records:
                if record.step in self.affected:
                    lines.append(f"  {record.path}")
        return "\n".join(lines)
