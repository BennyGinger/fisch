"""Retire empty legacy containers after reviewed name moves."""

from __future__ import annotations

from pathlib import Path

from fisch.environment import naming
from fisch.file_management.transactions import FileUpdate


def retire_legacy_containers(root: Path, transaction: FileUpdate) -> None:
    """
    Retire emptied old metadata containers reversibly after their contents move.
    """
    directories = [path for path in root.rglob('*') if path.is_dir()
                   and path.name in (naming.LEGACY_RUN_METADATA, naming.LEGACY_ACQUISITION_METADATA)
                   and not naming.is_history(path, root)]
    index = 0
    for directory in sorted(directories, key=lambda path: len(path.parts), reverse=True):
        lock = directory / 'run_write.lock'
        if lock.is_file():
            transaction.move(lock, transaction.backup / f'legacy_lock_{index}')
            index += 1
        children = sorted((path for path in directory.rglob('*') if path.is_dir()),
                          key=lambda path: len(path.parts), reverse=True)
        for child in [*children, directory]:
            if child.exists() and not any(child.iterdir()):
                transaction.move(child, transaction.backup / f'legacy_empty_{index}')
                index += 1
