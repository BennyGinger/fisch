"""Plan complete current-name adoption without changing retained backup contents."""

from __future__ import annotations

from pathlib import Path

from fisch.environment import naming


def plan_name_moves(root: Path) -> tuple[tuple[Path, Path], ...]:
    """
    Rename files before their metadata parents, merging partial containers safely.
    """
    paths = naming.legacy_paths(root)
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
            add(path, path.with_name(naming.canonical_name(path.name)))

    def merge_directory(source: Path, target: Path) -> None:
        """
        Keep existing current containers while moving only missing legacy entries.
        """
        if not target.exists() and source != root / naming.LEGACY_RUN_METADATA:
            add(source, target)
            return
        for child in sorted(source.iterdir()):
            if child.name == 'run_write.lock':
                continue
            new_name = naming.canonical_name(child.name)
            moved_child = source / new_name if child.is_file() and child in paths else child
            destination = target / new_name
            if child.is_dir() and destination.is_dir():
                merge_directory(child, destination)
            else:
                add(moved_child, destination)

    directories = sorted((path for path in paths if path.is_dir()), key=lambda path: len(path.parts), reverse=True)
    for directory in directories:
        merge_directory(directory, directory.with_name(naming.canonical_name(directory.name)))
    return tuple(moves)
