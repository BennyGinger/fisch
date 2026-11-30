"""Focused inspection report types."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from fisch.workflows.experiments import ExperimentState


@dataclass(frozen=True)
class RunCompatibility:
    """
    Describe format and layout problems independently of execution completion.
    """
    root: Path
    states: tuple[ExperimentState, ...]
    old_states: tuple[Path, ...]
    files: tuple[Path, ...]
    problems: tuple[str, ...]
    outdated_folders: tuple[Path, ...] = ()

    @property
    def outdated(self) -> bool:
        """
        Return whether active format or layout problems make the run read-only.
        """
        return bool(self.problems)

    def describe(self) -> str:
        """
        Format the compatibility problems for display.
        """
        return '\n'.join(self.problems)
