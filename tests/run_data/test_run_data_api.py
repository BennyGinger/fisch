"""Exercise the data boundary independently of workflow initialization."""

from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys

import pytest

from fisch.run_data import api as data
from fisch.run_data.layout import experiment_state_path


def test_data_api_import_does_not_initialize_operation_domains() -> None:
    """
    Allow state and artifact access without initializing consumers or runners.
    """
    script = """
import json
import sys
import fisch.run_data.api
prefixes = ('fisch.workflows', 'fisch.tasks', 'fisch.gui', 'fisch.integrity',
            'fisch.input_selection', 'fisch.file_management', 'fisch.rebuild')
print(json.dumps(sorted(name for name in sys.modules
                        if any(name == prefix or name.startswith(prefix + '.')
                               for prefix in prefixes))))
"""
    result = subprocess.run([sys.executable, '-c', script],
                            capture_output=True,
                            text=True,
                            check=True,
                            )
    assert json.loads(result.stdout) == []


@pytest.mark.parametrize('first', ['fisch.file_management.api', 'fisch.tasks', 'fisch.integrity.api'])
def test_operation_import_order_does_not_require_preloaded_consumers(first: str) -> None:
    """
    Keep consumer initialization independent of pytest's previously loaded modules.
    """
    script = 'import importlib, sys; importlib.import_module(sys.argv[1]); import fisch.pipeline'
    subprocess.run([sys.executable, '-c', script, first],
                   capture_output=True,
                   text=True,
                   check=True,
                   )


def test_empty_inventory_and_root_lookup_are_read_only(tmp_path: Path) -> None:
    """
    Discover an unused directory without creating run metadata or caches.
    """
    assert data.discover_saved_states(tmp_path) == []
    assert data.resolve_run_root(tmp_path) == tmp_path
    assert data.first_image(tmp_path) is None
    assert list(tmp_path.iterdir()) == []


def test_historical_state_load_preserves_bytes_and_excluded_inventory(tmp_path: Path) -> None:
    """
    Translate saved state in memory while preserving runtime and portable contracts.
    """
    acquisition = tmp_path / 'acquisition'
    folder = acquisition / 'series_1'
    folder.mkdir(parents=True)
    original = acquisition / 'source.nd2'
    original.write_bytes(b'original acquisition')
    state = replace(data.ExperimentState.init(folder, original, run_dir=tmp_path),
                    compacted=True,
                    excluded=True,
                    migration_checkpoint='convert',
                    execution_scope={folder: ('convert',)},
                    acquisition_directory=acquisition,
                    )
    data.save_experiment_state(state)
    path = experiment_state_path(folder)
    payload = json.loads(path.read_text(encoding='utf-8'))
    assert 'execution_scope' not in payload and 'acquisition_directory' not in payload
    assert payload['artifacts']['raw_image'] == '../source.nd2'
    payload['archived'] = payload.pop('compacted')
    payload['archive_conflicts_accepted'] = payload.pop('compaction_conflicts_accepted')
    path.write_text(json.dumps(payload), encoding='utf-8')
    before = path.read_bytes()
    inventory = {item.relative_to(tmp_path) for item in tmp_path.rglob('*')}

    loaded = data.load_experiment_state(folder, run_dir=tmp_path)
    expected = replace(state, execution_scope=None, acquisition_directory=None)
    assert loaded == expected
    assert loaded.execution_scope is None and loaded.acquisition_directory is None
    assert data.discover_saved_states(tmp_path) == [expected]
    assert path.read_bytes() == before
    assert {item.relative_to(tmp_path) for item in tmp_path.rglob('*')} == inventory
    assert original.read_bytes() == b'original acquisition'
