"""Plan reserved-name adoption and retire emptied legacy containers."""

from __future__ import annotations

from fisch.legacy import api as legacy
from pathlib import Path
from fisch.file_management.transactions import FileUpdate


def plan_name_moves(root: Path) -> tuple[tuple[Path, Path], ...]:
    """
    Rename files before their metadata parents, merging partial containers safely.
    """
    paths = legacy.legacy_paths(root)
    moves: list[tuple[Path, Path]] = []
    destinations: set[Path] = set()

    def add(source: Path, target: Path) -> None:
        """
        Reject ambiguous target collisions before any active files are changed.
        """
        if target.exists() or target in destinations:
            raise ValueError(f'Migration destination already exists: {target}. No files changed.')
        destinations.add(target)
        moves.append((source, target))

    for path in sorted(paths):
        if path.is_file():
            add(path, path.with_name(legacy.canonical_name(path.name)))

    def merge_directory(source: Path, target: Path) -> None:
        """
        Keep existing current containers while moving only missing legacy entries.
        """
        if not target.exists() and source != root / legacy.LEGACY_RUN_METADATA:
            add(source, target)
            return
        for child in sorted(source.iterdir()):
            if child.name == 'run_write.lock':
                continue
            new_name = legacy.canonical_name(child.name)
            moved_child = source / new_name if child.is_file() and child in paths else child
            destination = target / new_name
            if child.is_dir() and destination.is_dir():
                merge_directory(child, destination)
            else:
                add(moved_child, destination)

    directories = sorted((path for path in paths if path.is_dir()), key=lambda path: len(path.parts), reverse=True)
    for directory in directories:
        merge_directory(directory, directory.with_name(legacy.canonical_name(directory.name)))
    return tuple(moves)


def retire_legacy_containers(root: Path, transaction: FileUpdate) -> None:
    """
    Retire emptied old metadata containers reversibly after their contents move.
    """
    directories = [path for path in root.rglob('*') if path.is_dir()
                   and path.name in (legacy.LEGACY_RUN_METADATA, legacy.LEGACY_ACQUISITION_METADATA)
                   and not legacy.is_history(path, root)]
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
