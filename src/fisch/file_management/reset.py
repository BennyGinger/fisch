"""Execute validated raw moves and irreversible generated-file removal."""

from __future__ import annotations

import shutil
from fisch.file_management.models import ResetPlan


def _apply_reset(plan: ResetPlan) -> None:
    """
    Move validated originals before removing outputs, metadata, and empty folders.
    """
    for source, target in plan.moves:
        source.rename(target)
    for path in plan.files:
        path.unlink()
    for directory in plan.metadata:
        if directory == plan.root / '.pipeline':
            for child in directory.iterdir():
                if child.name != 'run_write.lock':
                    if child.is_dir() and not child.is_symlink():
                        shutil.rmtree(child)
                    else:
                        child.unlink()
        else:
            shutil.rmtree(directory)
    for folder in plan.folders:
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


def apply_reset(plan: ResetPlan) -> None:
    """
    Execute validated raw moves and removals while preserving failure guidance.

    The workflow holds the writer guard across planning and this operation.
    """
    try:
        _apply_reset(plan)
    except OSError as error:
        raise RuntimeError('Reset did not finish. Some FIScH files may already have been removed; '
                           'these removals cannot be undone. Original acquisitions are preserved '
                           f'in their existing or restored locations under {plan.root}.\n\n{error}') from error
