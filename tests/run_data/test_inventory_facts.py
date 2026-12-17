"""Physical snapshots detect file changes without inspecting scientific data."""

from pathlib import Path
import pytest

from fisch.run_data.api import build_inventory, fingerprint, reconcile_inventory
from fisch.input_selection.discovery import collect_supported_files


def test_fingerprint_missing_and_replacement(tmp_path: Path) -> None:
    """
    Distinguish a same-size replacement and preserve missing-file semantics.
    """
    path = tmp_path / 'image.tif'
    assert fingerprint(path) is None
    path.write_bytes(b'old')
    previous = fingerprint(path)
    replacement = tmp_path / 'replacement'
    replacement.write_bytes(b'new')
    replacement.replace(path)
    assert fingerprint(path) != previous


def test_reconcile_branch_preserves_other_facts(tmp_path: Path) -> None:
    """
    Find modifications, additions and deletions only within the requested branch.
    """
    branch = tmp_path / 'sample'
    branch.mkdir()
    modified = branch / 'image.tif'
    deleted = branch / 'old.tif'
    other = tmp_path / 'other.tif'
    for path in (modified, deleted, other):
        path.write_bytes(b'old')
    previous = build_inventory(tmp_path)
    modified.write_bytes(b'changed')
    deleted.unlink()
    added = branch / 'new.tif'
    added.write_bytes(b'new')
    other.write_bytes(b'outside')
    current, changes = reconcile_inventory(previous, [branch])
    assert changes.added == {added}
    assert changes.modified == {modified}
    assert changes.deleted == {deleted}
    assert current.files[other] == previous.files[other]
    assert previous.total_bytes == 9
    assert current.total_bytes == 13


def test_full_reconcile_detects_rename_with_unchanged_count(tmp_path: Path) -> None:
    """
    Reconcile names rather than assuming equal file counts imply equal inventories.
    """
    old = tmp_path / 'old.tif'
    new = tmp_path / 'new.tif'
    old.write_bytes(b'pixels')
    previous = build_inventory(tmp_path)
    old.rename(new)
    current, changes = reconcile_inventory(previous)
    assert len(current.files) == len(previous.files)
    assert changes.paths == {old, new}
    _, unchanged = reconcile_inventory(current)
    assert not unchanged.paths


def test_supplied_inventory_preserves_selection_policy(tmp_path: Path) -> None:
    """
    Share inventory without admitting results or hidden state files as raw inputs.
    """
    for name in ('raw.tif', 'proc_array.tif', '.acquisition/raw.tif'):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'not decoded')
    inventory = build_inventory(tmp_path)
    assert collect_supported_files(tmp_path, inventory=inventory) == collect_supported_files(tmp_path) == [tmp_path / 'raw.tif']


def test_header_cache_is_revision_keyed_and_returns_independent_metadata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Reuse unchanged header reads without allowing callers to mutate cached history.
    """
    from types import SimpleNamespace
    from typing import Any
    from scope_io.metadata.models import ImageMetadata
    from fisch.run_data import headers

    path = tmp_path / 'cached.tif'
    path.write_bytes(b'old')
    calls: list[Path] = []

    def reader(source: Path) -> Any:
        """
        Supply header facts without reading or decoding pixels.
        """
        calls.append(source)
        metadata = ImageMetadata().with_custom_metadata({'history': {'original': True}})
        return SimpleNamespace(reader=SimpleNamespace(metadata=metadata), channel_labels=['GFP'], axes='YX')

    monkeypatch.setattr(headers.ScopeIO, 'from_path', reader)
    first = headers.inspect_header(path)[0]
    first.custom_metadata['history']['original'] = False
    assert headers.inspect_header(path)[0].custom_metadata['history']['original'] is True
    assert len(calls) == 1
    path.write_bytes(b'new revision')
    headers.inspect_header(path)
    assert len(calls) == 2


def test_state_discovery_inventory_matches_recursive_discovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Preserve current, legacy, excluded and invalid-state handling without recursive globs.
    """
    from dataclasses import replace
    import json
    from fisch.run_data.api import (ExperimentState, discover_saved_states, save_experiment_state,
                                    serialize_experiment_state)

    for name in ('current', 'historical'):
        group = tmp_path / name
        group.mkdir()
        raw = group / 'input.tif'
        raw.write_bytes(b'original')
        workdir = group / 'input_s1'
        workdir.mkdir()
        state = replace(ExperimentState.init(workdir, raw, run_dir=tmp_path), excluded=name == 'current')
        save_experiment_state(state)
        if name == 'historical':
            (group / '.acquisition').rename(group / '.fits_experiment')
    invalid = tmp_path / 'invalid/.acquisition/experiment_state/broken/experiment_state.json'
    invalid.parent.mkdir(parents=True)
    invalid.write_text('{invalid')
    ignored = tmp_path / '.pipeline/backup/stamp/.acquisition/experiment_state/backup/experiment_state.json'
    ignored.parent.mkdir(parents=True)
    ignored.write_text(json.dumps({**serialize_experiment_state(state), 'series_path': 'backup'}))
    nested = tmp_path / 'extra/.acquisition/experiment_state/deep/wrong/experiment_state.json'
    nested.parent.mkdir(parents=True)
    nested.write_text(json.dumps({**serialize_experiment_state(state), 'series_path': 'wrong'}))
    expected = discover_saved_states(tmp_path)
    assert len(expected) == 2 and any(item.excluded for item in expected)
    inventory = build_inventory(tmp_path)

    def no_glob(self: Path, pattern: str) -> object:
        """
        Fail if supplied physical facts trigger another recursive discovery.
        """
        pytest.fail('Inventory-backed state discovery must not glob the run.')

    monkeypatch.setattr(Path, 'glob', no_glob)
    assert discover_saved_states(tmp_path, inventory=inventory) == expected
