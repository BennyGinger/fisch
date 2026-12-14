"""Workflow review previews built from read-only integrity findings."""

from dataclasses import dataclass
from pathlib import Path
from fisch.integrity.artifacts import ArtifactReport
from fisch.integrity.inputs.availability import MissingIntermediate


@dataclass(frozen=True)
class PreflightReport(ArtifactReport):
    """
    Extend findings with the hypothetical output list for a reviewed response.
    """
    rebuild_outputs: tuple[tuple[str, Path], ...] = ()
    missing_intermediates: tuple[MissingIntermediate, ...] = ()
    reconstruction_required: bool = False

    @property
    def needs_decision(self) -> bool:
        """
        Review requested reconstruction without treating optional intermediates as stale.
        """
        return self.reconstruction_required or super().needs_decision

    def describe(self) -> str:
        """
        Append the established rebuild preview to the inspection findings.
        """
        text = super().describe()
        if self.reconstruction_required:
            text += '\n\nRequested work needs missing intermediates:\n'
            text += '\n'.join(f'  {finding.workdir}: {finding.reason}' for finding in self.missing_intermediates)
            text += '\nHistorical repaired finals are backed up and relocated before raw tracking is generated.'
        if self.rebuild_outputs:
            text += "\n\nRebuild plan (when rebuilding is chosen):\n"
            text += "\n".join(f"  {step}: {path}" for step, path in self.rebuild_outputs)
        return text


class PreflightRequired(ValueError):
    """
    Require an explicit response before execution can proceed.
    """
    def __init__(self, report: ArtifactReport) -> None:
        """
        Retain the findings and optional workflow preview for the caller.
        """
        self.report = report
        super().__init__("Artifact conflicts require an explicit rebuild/continue decision.\n" + report.describe())
