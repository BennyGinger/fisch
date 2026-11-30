"""Publish rebuilt state/settings and retire explicitly superseded files."""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator, Iterable, Mapping, Sequence

from fisch.workflows.experiments import ExperimentState, save_experiment_state
from dataclasses import replace
import json
import tomlkit
from pathlib import Path
from fisch.environment import constant as cst
from fisch.channel_labels.lock import run_write_guard
from fisch.file_management.transactions import FileUpdate
from fisch.integrity.space import file_bytes
from fisch.file_management.guards import require_free_space
from fisch.environment.paths import experiment_state_path
from fisch.channel_labels.persistence import atomic_bytes
from fisch.settings.loader import run_settings_path
from fisch.workflows.artifacts.branch_masks import refresh_branch
from fisch.tasks.reference_mask.artifact import load_reference_artifact
from fisch.tasks.roi_mask.artifact import load_roi_artifact
from scope_io import ScopeIO


def _save_rebuilt_workflow(root: Path, steps: Sequence[str], transaction: FileUpdate) -> None:
    """
    Keep saved enabled steps consistent with the workflow that was fully rebuilt.
    """
    path = run_settings_path(root)
    if not path.is_file():
        return
    document = tomlkit.parse(path.read_text(encoding='utf-8'))
    for step in steps:
        if step not in document:
            document[step] = tomlkit.table()
        document[step]['enabled'] = True
    transaction.protect(path)
    atomic_bytes(path, tomlkit.dumps(document).encode('utf-8'))


def mark_upgrade_pending(root: Path, pending: bool, states: Sequence[ExperimentState] = ()) -> None:
    """
    Record or clear the required steps for an interrupted explicit full rebuild.
    """
    marker = root / '.pipeline' / 'upgrade_pending.json'
    if pending:
        data = json.loads(marker.read_text()) if marker.is_file() else {'status': 'Rebuild required before processing', 'required_steps': {}}
        for state in states:
            key = state.workdir.relative_to(root).as_posix()
            previous = data['required_steps'].get(key, [])
            data['required_steps'][key] = list(dict.fromkeys([*previous, *state.completed_steps]))
        marker.parent.mkdir(parents=True, exist_ok=True)
        atomic_bytes(marker, json.dumps(data).encode())
    else:
        marker.unlink(missing_ok=True)


def accept_reviewed_geometry(root: Path, reviews: Sequence[tuple[Path, Path]]) -> None:
    """
    Apply only an explicit user's acceptance of existing drawing alignment.
    """
    with run_write_guard(root):
        require_free_space(root, 2 * file_bytes(path for path, _ in reviews), action='update REF/ROI alignment metadata')
        with FileUpdate(root) as transaction:
            for path, image in reviews:
                reader = ScopeIO.from_path(image)
                loader = load_roi_artifact if path.match(cst.ROI_TEMPLATE.format(label='*')) else load_reference_artifact
                loader(path,
                       source_path=image,
                       source_axes=reader.axes,
                       source_shape=reader.reader.shape,
                       source_channels=tuple(reader.channel_labels),
                       )
                transaction.protect(path)
                refresh_branch(path, image, accept_geometry=True)


@contextmanager
def finalize_rebuild(root: Path,
                     states: Sequence[ExperimentState],
                     kept_paths: Mapping[Path, set[Path | None]],
                     steps: Sequence[str],
                     ) -> Iterator[None]:
    """
    Publish rebuilt states and retire superseded files, rolling back if validation fails.
    """
    with FileUpdate(root) as transaction:
        for index, state in enumerate(states):
            folder = state.workdir
            artifacts: dict[cst.ArtifactType, Path] = {kind: path for kind, path in state.artifacts.items()
                                                      if kind not in (cst.ARTI_IMG_COMPACTED, cst.ARTI_MASK_COMPACTED)}
            rebuilt = replace(state, artifacts=artifacts, compacted=False, migration_checkpoint=None)
            transaction.protect(experiment_state_path(folder))
            save_experiment_state(rebuilt)
            for name in cst.MANAGED_NAMES:
                path = folder / name
                if path.is_file() and path not in kept_paths[folder]:
                    transaction.move(path, transaction.backup / 'superseded' / str(index) / name)
        _save_rebuilt_workflow(root, steps, transaction)
        yield


@contextmanager
def protect_files(root: Path, paths: Iterable[Path]) -> Iterator[None]:
    """
    Roll back a coordinated publication if the calling operation fails.
    """
    with FileUpdate(root) as transaction:
        for path in paths:
            transaction.protect(path)
        yield


def publish_settings(path: Path, contents: str) -> None:
    """
    Publish the workflow's explicitly prepared settings document atomically.
    """
    atomic_bytes(path, contents.encode('utf-8'))
