"""Shared disk-space estimates for pipeline and file-management operations."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
import shutil

from fisch.environment import constant as cst
from fisch.workflows.experiments import ExperimentState


def file_bytes(paths: Iterable[Path]) -> int:
    """
    Sum existing distinct files without following copied symbolic links.
    """
    return sum(path.lstat().st_size for path in set(paths) if path.is_file() or path.is_symlink())


def processing_bytes(workloads: Iterable[tuple[ExperimentState, int]], *, additional_bytes: int = 0) -> int:
    """
    Estimate pending outputs as raw/final array size multiplied by output count.
    """
    required = additional_bytes
    for state, count in workloads:
        if count == 0:
            continue
        candidates = (state.artifact(cst.ARTI_IMG_RAW), state.artifact(cst.ARTI_IMG), state.original_image)
        source = next((path for path in candidates if path is not None and path.is_file()), None)
        if source is not None:
            required += source.stat().st_size * count
    return required


@dataclass(frozen=True)
class SpaceReport:
    """
    Describe a storage budget and available space without blocking execution.
    """
    required_bytes: int
    available_bytes: int
    action: str

    @property
    def sufficient(self) -> bool:
        """
        Return whether the proposed operation fits its budget including margin.
        """
        return self.available_bytes >= self.required_bytes

    def describe(self) -> str:
        """
        Explain the current storage constraint using the established message.
        """
        return (f'Not enough disk space to {self.action}. Estimated space needed: '
                f'{self.required_bytes / 1024**3:.2f} GiB ({self.required_bytes:,} bytes); '
                f'available: {self.available_bytes / 1024**3:.2f} GiB ({self.available_bytes:,} bytes). '
                'Free space or move the run to a larger disk, then try again. '
                'No experiment files have been changed by this action.')


def inspect_space(root: Path, required: int, *, action: str) -> SpaceReport:
    """
    Compare free storage with an operation budget and the existing safety margin.
    """
    if required:
        required += max(16 * 1024**2, required // 100)
    return SpaceReport(required, shutil.disk_usage(root).free, action)
