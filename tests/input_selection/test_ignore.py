"""Persistent input selection without touching image pixels or user data."""

from pathlib import Path
import shutil

import pytest

from fisch.input_selection import ensure_ignore_file, is_ignored, load_ignored_paths, set_ignored


def test_reading_does_not_initialize_run(tmp_path: Path) -> None:
    """
    Keep discovery and selection reads free of metadata writes.
    """
    assert load_ignored_paths(tmp_path) == ()
    assert not (tmp_path / '.pipeline').exists()


def test_relative_rules_round_trip_and_restore(tmp_path: Path) -> None:
    """
    Persist selected files and folders relative to the run, then restore them.
    """
    folder = tmp_path / 'Representative Images'
    folder.mkdir()
    image = tmp_path / 'movie.tif'
    image.touch()
    set_ignored(tmp_path, [folder, Path('movie.tif')], True)
    target = tmp_path / '.pipeline/ignore.txt'
    assert set(target.read_text().splitlines()) == {'Representative Images/', 'movie.tif'}
    rules = load_ignored_paths(tmp_path)
    assert is_ignored(folder / 'nested/image.tif', rules)
    assert not is_ignored(tmp_path / 'Representative Images extra/image.tif', rules)
    ensure_ignore_file(tmp_path)
    assert load_ignored_paths(tmp_path) == rules
    set_ignored(tmp_path, [folder], False)
    assert load_ignored_paths(tmp_path) == (image,)
    set_ignored(tmp_path, [image], False)
    assert target.read_text() == ''


def test_restore_child_of_ignored_folder_requires_parent(tmp_path: Path) -> None:
    """
    Avoid silently restoring siblings when literal rules cannot express exceptions.
    """
    set_ignored(tmp_path, [Path('figures')], True)
    with pytest.raises(ValueError, match='parent folder'):
        set_ignored(tmp_path, [Path('figures/image.tif')], False)
    assert load_ignored_paths(tmp_path) == (tmp_path / 'figures',)


def test_outside_run_rules_are_rejected(tmp_path: Path) -> None:
    """
    Reject absolute and relative rules outside the selected run.
    """
    with pytest.raises(ValueError, match='inside the run'):
        set_ignored(tmp_path, [tmp_path.parent / 'elsewhere'], True)
    target = ensure_ignore_file(tmp_path)
    target.write_text('../elsewhere\n')
    with pytest.raises(ValueError, match='inside the run'):
        load_ignored_paths(tmp_path)


def test_initialization_hides_file_on_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Apply the shared Windows hidden-attribute helper to the ignore file too.
    """
    hidden: list[Path] = []
    monkeypatch.setattr('fisch.input_selection.ignore.hide_on_windows', hidden.append)
    target = ensure_ignore_file(tmp_path)
    assert hidden == [target]
    assert target.read_text() == ''


def test_rules_survive_moving_the_whole_run(tmp_path: Path) -> None:
    """
    Resolve stored relative rules against the new run location.
    """
    original = tmp_path / 'original'
    original.mkdir()
    set_ignored(original, [Path('figures')], True)
    moved = tmp_path / 'moved'
    shutil.copytree(original, moved)
    assert load_ignored_paths(moved) == (moved / 'figures',)
