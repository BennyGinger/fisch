"""Run-relative ignore rules for unconverted input files and folders."""

from collections.abc import Iterable
import os
from pathlib import Path
import tempfile

from fisch.environment.hidden import hide_on_windows
from fisch.run_data.layout import RUN_METADATA_DIR_NAME, ensure_metadata_directory


def _ignore_file(root: Path) -> Path:
    """
    Locate the ignore list without creating or changing run metadata.
    """
    return root.expanduser().resolve() / RUN_METADATA_DIR_NAME / 'ignore.txt'


def _normalize_path(root: Path, path: Path) -> Path:
    """
    Resolve one selection inside the run without allowing escaping paths.
    """
    candidate = (root / path).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f'Ignored paths must be inside the run directory: {path}')
    if any(character in str(candidate) for character in ('\n', '\r')):
        raise ValueError('Ignored paths cannot contain line breaks.')
    return candidate


def load_ignored_paths(root: Path) -> tuple[Path, ...]:
    """
    Read literal file/folder paths, returning absolute paths without filesystem writes.
    """
    root = root.expanduser().resolve()
    target = _ignore_file(root)
    if not target.is_file():
        return ()
    paths = {_normalize_path(root, Path(line.strip()))
             for line in target.read_text(encoding='utf-8-sig').splitlines() if line.strip()}
    return tuple(sorted(paths))


def is_ignored(path: Path, ignored_paths: Iterable[Path]) -> bool:
    """
    Match an input or its ancestors against rules loaded once by the caller.
    """
    return any(path == ignored or ignored in path.parents for ignored in ignored_paths)


def ensure_ignore_file(root: Path) -> Path:
    """
    Initialize an empty ignore list during explicit run creation, save or start.
    """
    target = _ignore_file(root)
    ensure_metadata_directory(target.parent)
    try:
        target.open('x', encoding='utf-8').close()
    except FileExistsError:
        pass
    hide_on_windows(target)
    return target


def _write_paths(root: Path, paths: Iterable[Path]) -> None:
    """
    Atomically replace the ignore list while retaining portable relative paths.
    """
    target = _ignore_file(root)
    ensure_metadata_directory(target.parent)
    descriptor, temporary = tempfile.mkstemp(dir=target.parent, prefix='.ignore-', suffix='.tmp', text=True)
    temp = Path(temporary)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            for path in sorted(set(paths)):
                value = path.relative_to(root).as_posix()
                stream.write(value + ('/' if path.is_dir() else '') + '\n')
        # Windows does not allow replacing an existing hidden destination.
        if os.name == 'nt' and target.exists():
            import ctypes
            import stat
            attributes = target.stat().st_file_attributes
            getattr(ctypes, 'windll').kernel32.SetFileAttributesW(str(target), attributes & ~stat.FILE_ATTRIBUTE_HIDDEN)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
        hide_on_windows(target)


def set_ignored(root: Path, paths: Iterable[Path], ignored: bool) -> None:
    """
    Ignore or restore literal selections under the shared run writer guard.
    """
    from fisch.channel_labels.lock import run_write_guard

    root = root.expanduser().resolve()
    selected = {_normalize_path(root, path) for path in paths}
    if not selected:
        return
    with run_write_guard(root):
        current = set(load_ignored_paths(root))
        if ignored:
            current.update(selected)
        else:
            for path in selected:
                ancestor = next((rule for rule in current if rule != path and rule in path.parents), None)
                if ancestor is not None and not any(ancestor == item or item in ancestor.parents for item in selected):
                    raise ValueError(f'Re-include the ignored parent folder first: {ancestor.relative_to(root)}')
            current = {rule for rule in current if not is_ignored(rule, selected)}
        _write_paths(root, current)
