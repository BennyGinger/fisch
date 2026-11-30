"""Focused inspection report types."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class RawInputReport:
    """
    Describe raw channel/frame counts, acquisition folders, blocking problems and warnings.
    """
    channel_counts: dict[Path, int]
    acquisition_directories: dict[Path, Path]
    problems: tuple[str, ...]
    warnings: tuple[str, ...] = ()
    frame_counts: dict[Path, tuple[int, ...]] = field(default_factory=dict)
    channel_colors: dict[Path, list[str | None] | None] = field(default_factory=dict)

    @property
    def expected_channel_colors(self) -> list[str | None] | None:
        """
        Return colors that agree across inputs; conflicting or missing colors remain unknown.
        """
        counts = set(self.channel_counts.values())
        if len(counts) != 1 or not self.channel_colors:
            return None
        count = next(iter(counts))
        palettes = [self.channel_colors.get(path) for path in self.channel_counts]
        colors: list[str | None] = []
        for index in range(count):
            values = {palette[index] if palette is not None and len(palette) == count else None
                      for palette in palettes}
            colors.append(next(iter(values)) if len(values) == 1 else None)
        return colors

    def describe(self) -> str:
        """
        Format input problems with affected paths and corrective guidance.
        """
        return "\n\n".join(self.problems)
