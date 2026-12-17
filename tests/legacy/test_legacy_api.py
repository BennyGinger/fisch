"""Read-only historical interpretation through the public legacy domain API."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest
import tomlkit

from fisch.environment import naming
from fisch.legacy import api as legacy
from fisch.settings.models import RegisterTimeSettings
from fisch.run_data.api import deserialize_experiment_state
from fisch.run_data.api import ChannelStepMeta


def test_settings_translation_preserves_original_comments_and_current_sections() -> None:
    """
    Copy nested historical settings and retain comments and explicit new values.
    """
    text = '''# protocol history
[register_time.params]
backend = "scikit" # keep note
[track]
enabled = true
[track.params.postprocess]
enabled = true
shape_similarity = 0.8
[repair_track]
enabled = false
[repair_track.params]
shape_similarity = 0.7 # deliberate override
'''
    original = tomlkit.parse(text)
    current = legacy.translate_settings(original)
    assert tomlkit.dumps(original) == text
    assert current['register_time']['params']['algorithm'] == 'scikit'
    assert 'backend' not in current['register_time']['params']
    assert current['repair_track']['enabled'] is False
    assert current['repair_track']['params']['shape_similarity'] == 0.7
    assert '# protocol history' in tomlkit.dumps(current)
    assert '# keep note' in tomlkit.dumps(current)
    assert '# deliberate override' in tomlkit.dumps(current)
    assert legacy.translate_settings(current) == current


@pytest.mark.parametrize('name', ['presentation.tif', 'some_fits_image.tif', 'experiment.nd2', 'Masks_CP'])
def test_unknown_names_remain_unchanged(name: str) -> None:
    """
    Recognise only supported managed aliases without guessing unknown layouts.
    """
    assert not legacy.is_legacy_name(name)
    assert legacy.canonical_name(name) == name


def test_naming_discovery_preserves_files_and_ignores_retained_history(tmp_path: Path) -> None:
    """
    Locate active historical files while excluding backup copies and preserving bytes.
    """
    active = tmp_path / 'sample/fits_mask.tif'
    backup = tmp_path / '.pipeline/backup/stamp/fits_track.tif'
    for path in (active, backup):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'preserved')
    before = {path: path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}
    assert legacy.legacy_paths(tmp_path) == (active,)
    assert legacy.canonical_name(active.name) == 'proc_masks_seg.tif'
    assert before == {path: path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}


def test_historical_state_translation_precedes_current_validation() -> None:
    """
    Translate archived fields in a copy and retain explicit current flags.
    """
    source = {'archived': True, 'compacted': False, 'archive_conflicts_accepted': True,
              'artifacts': {'raw_image': 'raw.tif', 'image_archived': 'proc_array.tif'}}
    before = deepcopy(source)
    current = legacy.translate_state(source)
    state = deserialize_experiment_state(source)
    assert source == before
    assert current['compacted'] is False and 'archived' not in current
    assert state['artifacts']['image_compacted'] == Path('proc_array.tif')
    assert state['compaction_conflicts_accepted'] is True


def test_old_channel_and_producer_metadata_keep_historical_identity() -> None:
    """
    Recover a channel index without replacing the label, timestamp or producer.
    """
    source = {'channel': 'GFP', 'timestamp': 'original', 'diameter': 40}
    before = deepcopy(source)
    channel = ChannelStepMeta.from_dict(source, key='2')
    assert source == before
    assert channel.channel == 2 and channel.params['channel_label'] == 'GFP'
    assert channel.timestamp == 'original'
    assert legacy.same_producer('FITS_IO', 'scope-io')
    assert legacy.same_producer('fits', 'fisch')
    assert not legacy.same_producer('unrelated', 'fisch')


def test_parameter_interpretation_preserves_conflicting_evidence() -> None:
    """
    Keep contradictory historical registration fields visible to integrity checks.
    """
    source = {'backend': 'scikit', 'algorithm': 'cv2', 'timestamp': 'original'}
    interpreted = legacy.recorded_step_parameters('register_time', source)
    assert interpreted == {'backend': 'scikit', 'algorithm': 'cv2'}
    assert source['timestamp'] == 'original'
    assert RegisterTimeSettings.model_validate({'backend': 'pystackreg'}).algorithm == 'pystackreg'


def test_repair_interpretation_preserves_original_computation_record() -> None:
    """
    Extract nested repair settings without changing tracking history.
    """
    steps = {'track': {'timestamp': 'original', 'params': {'postprocess': {'enabled': True, 'shape_similarity': 0.8}}}}
    before = deepcopy(steps)
    result = legacy.historical_repair_settings(steps)
    assert result == {'channels': {'0': {'shape_similarity': 0.8}}}
    assert steps == before
    assert legacy.historical_repair_settings({}) is None


def test_table_aliases_prefer_current_values_without_touching_source() -> None:
    """
    Share read and write translations while retaining authoritative current fields.
    """
    fields = {legacy.LEGACY_PARQUET_ARTIFACT: b'old', naming.PARQUET_ARTIFACT: b'current',
              legacy.LEGACY_PARQUET_MEMBERSHIP: b'membership', b'unrelated': b'preserved'}
    before = dict(fields)
    assert legacy.parquet_field(fields, naming.PARQUET_ARTIFACT) == b'current'
    current = legacy.translate_parquet_fields(fields)
    assert current == {naming.PARQUET_ARTIFACT: b'current', naming.PARQUET_MEMBERSHIP: b'membership', b'unrelated': b'preserved'}
    assert fields == before


def test_legacy_api_import_does_not_load_numerical_runners() -> None:
    """
    Keep recognition available before loading the pipeline or its task registry.
    """
    program = "import sys,json; import fisch.legacy.api; print(json.dumps([name for name in sys.modules if name.startswith('fisch.tasks.') or name == 'fisch.workflows.runtime.steps.registry']))"
    result = subprocess.run([sys.executable, '-c', program], check=True, capture_output=True, text=True)
    assert json.loads(result.stdout) == []
