"""Physical filesystem snapshots and reconciliation without selection policy."""

from collections.abc import Iterable
from dataclasses import dataclass
import os
from pathlib import Path

from .fingerprints import FileFingerprint, fingerprint


@dataclass(frozen=True)
class RunInventory:
    """
    Retain file facts and directory membership for an open run.
    """

    root: Path
    files: dict[Path, FileFingerprint]
    directories: frozenset[Path]

    @property
    def total_bytes(self) -> int:
        """
        Sum stored file lengths without further filesystem reads.
        """
        return sum(item.size for item in self.files.values())


@dataclass(frozen=True)
class InventoryChanges:
    """
    Describe additions, modifications and deletions between snapshots.
    """

    added: frozenset[Path] = frozenset()
    modified: frozenset[Path] = frozenset()
    deleted: frozenset[Path] = frozenset()

    @property
    def paths(self) -> frozenset[Path]:
        """
        Return all changed file paths.
        """
        return self.added | self.modified | self.deleted


def _scan(root: Path) -> tuple[dict[Path, FileFingerprint], set[Path]]:
    """
    Read one branch without following directory symlinks or applying domain filters.
    """
    files: dict[Path, FileFingerprint] = {}
    directories: set[Path] = set()
    if not root.is_dir():
        value = fingerprint(root)
        if value is not None and root.is_file():
            files[root] = value
        return files, directories

    def failed(error: OSError) -> None:
        """
        Preserve inaccessible-directory errors instead of claiming files disappeared.
        """
        raise error

    for folder, children, names in os.walk(root, onerror=failed):
        directory = Path(folder)
        directories.add(directory)
        directories.update(directory / name for name in children if (directory / name).is_dir())
        for name in names:
            path = directory / name
            value = fingerprint(path)
            if value is not None and path.is_file():
                files[path] = value
    return files, directories


def build_inventory(root: Path) -> RunInventory:
    """
    Build a fresh physical snapshot without reading image pixels or metadata.
    """
    root = root.expanduser().resolve()
    files, directories = _scan(root)
    return RunInventory(root, files, frozenset(directories))


def reconcile_inventory(previous: RunInventory, paths: Iterable[Path] | None = None) -> tuple[RunInventory, InventoryChanges]:
    """
    Reconcile a complete run or selected branches against the previous snapshot.
    """
    if paths is None:
        current = build_inventory(previous.root)
    else:
        files = dict(previous.files)
        directories = set(previous.directories)
        branches: set[Path] = set()
        for path in paths:
            candidate = Path(os.path.abspath(previous.root / path if not path.is_absolute() else path))
            if candidate.is_relative_to(previous.root):
                branches.add(candidate)
        branches = {path for path in branches if not any(parent in branches for parent in path.parents)}
        for path in branches:
            files = {item: value for item, value in files.items() if not item.is_relative_to(path)}
            directories = {item for item in directories if not item.is_relative_to(path)}
            found, folders = _scan(path)
            files.update(found)
            directories.update(folders)
        current = RunInventory(previous.root, files, frozenset(directories))
    old_paths = previous.files.keys()
    new_paths = current.files.keys()
    changes = InventoryChanges(frozenset(new_paths - old_paths),
                               frozenset(path for path in old_paths & new_paths if previous.files[path] != current.files[path]),
                               frozenset(old_paths - new_paths))
    return current, changes
