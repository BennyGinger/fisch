"""Enforce compatibility and storage findings at write boundaries."""

from fisch.legacy import api as legacy
from pathlib import Path
from fisch.integrity.structure import inspect_run_compatibility
from fisch.integrity.space import inspect_space
from fisch.run_data.api import compatible, read_metadata


def require_current_run(root: Path, *, allow_pending_rebuild: bool = False) -> None:
    """
    Reject processing or compacting until run compatibility problems are resolved.
    """
    status = inspect_run_compatibility(root)
    problems = status.problems
    if allow_pending_rebuild:
        problems = tuple(problem for problem in problems if not problem.startswith('An experiment upgrade needs'))
    if problems:
        raise ValueError('This entire run is outdated/read-only. Use Manage files to migrate it before processing or compacting.\n' + status.describe())


def require_current_source(source: Path) -> None:
    """
    Reject editor/tuner writes when any active data in the containing run is legacy.
    """
    from fisch.run_data.api import is_run_root, resolve_run_root
    from fisch.environment import naming
    from fisch.run_data.layout import acquisition_root, experiment_state_path
    try:
        root = resolve_run_root(source.parent)
    except ValueError:
        if not legacy.is_legacy_name(source.name) and compatible(read_metadata(source)):
            return
        raise
    if root == source.parent and not is_run_root(root):
        if experiment_state_path(root).is_file():
            root = acquisition_root(root)
        elif not legacy.is_legacy_name(source.name) and compatible(read_metadata(source)):
            return
    require_current_run(root)


def require_free_space(root: Path, required: int, *, action: str) -> None:
    """
    Enforce a read-only storage report at the operation boundary.
    """
    report = inspect_space(root, required, action=action)
    if not report.sufficient:
        raise ValueError(report.describe())


def require_writable(path: Path) -> None:
    """
    Reject writes to older results until the run is explicitly migrated.
    """
    if path.exists() and not compatible(read_metadata(path)):
        raise ValueError("These results were created by an earlier FIScH version and are read-only. "
                         "Use Manage files to migrate the run before editing or compacting.")
