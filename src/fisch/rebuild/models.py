"""Reviewed reconstruction plans, separate from execution and integrity findings."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RebuildPlan:
    """
    Describe reviewed numerical work, legacy preparation and combined tables.
    """

    root: Path
    action: str
    scope: dict[Path, tuple[str, ...]]
    fingerprints: tuple[tuple[Path, int, int], ...]
    explanation: str = ''
    full_rebuild_series: tuple[Path, ...] = ()
    skipped_steps: tuple[str, ...] = ()
    master_tables: tuple[Path, ...] = ()
    legacy_series: tuple[Path, ...] = ()

    def fully_rebuilds(self, folder: Path) -> bool:
        """
        Identify series whose complete chain and superseded outputs are replaced.
        """
        return self.action == 'rebuild' or folder in self.full_rebuild_series

    def describe(self) -> str:
        """
        Describe the reviewed processing scope and preservation guarantees.
        """
        lines = [self.explanation]
        if self.scope:
            lines.append('Rebuilding can take a long time. Final images, masks and measurements may change; '
                         'small numerical differences are possible even with the same settings. '
                         'Different settings or processing versions can also change results.')
        else:
            lines.append('Only combined tables are refreshed. Individual images, masks and measurements are preserved.')
        if self.skipped_steps:
            lines.append('Unavailable or manual historical steps will be skipped: ' + ', '.join(self.skipped_steps) + '.')
        for series, steps in self.scope.items():
            lines.append(f'{series}\n  ' + ', '.join(steps))
        if self.legacy_series:
            lines.append('Historical repaired masks are backed up and renamed before raw tracking is generated:\n'
                         + '\n'.join(str(folder) for folder in self.legacy_series))
        if self.master_tables:
            lines.append('Recombine individual measurements into:\n' + '\n'.join(str(path) for path in self.master_tables))
        if self.action == 'rebuild' or self.full_rebuild_series:
            lines.append('The complete processing chain is rebuilt from the original acquisition, including final results. '
                         'Existing results and experiment state are backed up before processing starts. '
                         'REF/ROI drawings are kept; review their alignment if registration changes. '
                         'Manual tracking edits are retained in the backup and are not replayed during rebuilding.')
        elif self.scope:
            lines.append('Only the listed numerical outputs will be generated or replaced. Earlier-stage and unrelated results are preserved.')
        return '\n\n'.join(lines)
