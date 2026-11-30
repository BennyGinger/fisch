"""Reviewed file-operation contracts shared by planning and execution."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from fisch.environment import constant as cst
from fisch.environment.paths import experiment_state_path
from fisch.integrity.structure import LocationReport
from fisch.workflows.experiments import ExperimentState


@dataclass(frozen=True)
class PortablePlan:
    root: Path
    moves: tuple[tuple[Path, Path], ...]
    states: tuple[ExperimentState, ...]
    fingerprints: tuple[tuple[Path, int, int], ...]
    rebuild: bool = False
    series_moves: tuple[tuple[Path, Path], ...] = ()
    rebuild_series: tuple[Path, ...] = ()
    migrate: bool = False
    locations: LocationReport | None = None

    def describe(self) -> str:
        """
        Describe the exact move, metadata and table operations for review.
        """
        if self.locations is not None:
            return (self.locations.describe() + '\n\nUpdate saved references and regenerate affected master tables. '
                    'Portable experiment tables, pixels and measurements are preserved. '
                    'A complete run backup is retained before applying changes.')
        lines = ['Update the selected experiments using the current run directory.',
                 'Image pixels and measurement values are preserved during relocation/table refresh.']
        lines += [f'MOVE {source}\n  -> {target}' for source, target in self.moves]
        for state in self.states:
            lines.append(f'STATE {experiment_state_path(state.workdir)}')
            for name in (cst.QUANTI_NAME, cst.DISTANCE_PROFILE_NAME):
                lines.append(f'REFRESH portable identifiers and relative paths if present: {state.workdir / name}')
        lines.append('REGENERATE run master tables from existing measurements.')
        lines.append('RETAIN a complete original run folder under .pipeline/backup before applying these changes. '
                     'This uses additional disk space and allows restoring the original layout, files and metadata.')
        if self.rebuild:
            lines.extend(f'REBUILD processing for {path}' for path in self.rebuild_series)
            lines.append('REBUILD incompatible processing results afterward. This may take substantial time and change numerical results. Old outputs are retained.')
        return '\n'.join(lines)


@dataclass(frozen=True)
class CompactionSelection:
    state: ExperimentState
    image: Path
    mask: Path | None


@dataclass(frozen=True)
class CompactionPlan:
    root: Path
    selections: tuple[CompactionSelection, ...]
    remove: tuple[Path, ...]
    fingerprints: tuple[tuple[Path, int, int], ...]
    conflicts_accepted: bool = False
    absent_targets: tuple[Path, ...] = ()
    backup_bytes: int = 0

    def describe(self) -> str:
        """
        Describe exactly which essential files are kept and intermediates removed.
        """
        lines = ["KEEP original acquisitions, REF/ROI masks, measurements, settings and reports."]
        for selection in self.selections:
            lines.append(f"IMAGE: {selection.image} -> {cst.ARRAY_NAME}")
            if selection.mask is not None:
                lines.append(f"MASK: {selection.mask} -> {cst.MASKS_COMPACTED}")
            for name in (cst.ARRAY_NAME, cst.MASKS_COMPACTED):
                target = selection.state.workdir / name
                if target.exists():
                    lines.append(f"REPLACE existing canonical output: {target}")
        lines.append("\nREMOVE these exact superseded artifacts/cache files:")
        lines.extend(str(path) for path in self.remove)
        if self.conflicts_accepted:
            lines.append("\nExisting downstream results will be retained despite provenance conflicts.")
        if self.backup_bytes:
            lines.append(f"\nRetained backups occupy approximately {self.backup_bytes / 1024**2:.1f} MiB. Compaction keeps them. Use Manage files to review/delete retained backups and recover more space.")
        return "\n".join(lines)


@dataclass(frozen=True)
class ResetPlan:
    """
    Describe validated raw moves, generated files, and removable metadata.
    """
    root: Path
    moves: tuple[tuple[Path, Path], ...]
    files: tuple[Path, ...]
    metadata: tuple[Path, ...]
    folders: tuple[Path, ...]
