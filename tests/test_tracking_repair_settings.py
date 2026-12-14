"""Independent tracking-repair contracts and lossless legacy settings loading."""

from copy import deepcopy
from pathlib import Path

import pytest

from fisch.environment import constant as cst
from fisch.legacy.api import translate_settings, tracking_output_role
from fisch.settings.loader import load_settings
from fisch.settings.models import RepairTrackSettings, TrackSettings
from fisch.workflows.definitions import DEFINITIONS


@pytest.mark.parametrize('track_enabled,repair_enabled,expected', [(True, True, True), (False, True, False), (True, False, False)])
def test_old_settings_translate_without_changing_original_history(track_enabled: bool, repair_enabled: bool, expected: bool) -> None:
    """
    Translate the old configuration separately from historical artifact metadata.
    """
    old = {'track': {'enabled': track_enabled, 'params': {'overwrite': True,
           'channel_to_track': ['GFP'], 'postprocess': {'enabled': repair_enabled, 'shape_similarity': 0.8}}}}
    document = translate_settings(old)
    assert document['repair_track']['enabled'] is expected
    assert document['repair_track']['params']['shape_similarity'] == 0.8
    assert document['repair_track']['params']['overwrite']
    assert 'postprocess' not in document['track']['params']
    assert old['track']['params']['postprocess']['enabled'] is repair_enabled


def test_explicit_repair_section_wins() -> None:
    """
    Preserve explicit new settings while discarding obsolete configuration fields.
    """
    document = {'track': {'enabled': True, 'params': {'postprocess': {'enabled': True}}},
                'repair_track': {'enabled': False, 'params': {'shape_similarity': 0.7}}}
    document = translate_settings(document)
    assert document['repair_track'] == {'enabled': False, 'params': {'shape_similarity': 0.7}}
    assert translate_settings(document) == document


def test_load_old_toml_is_read_only(tmp_path: Path) -> None:
    """
    Accept old TOML without rewriting the file on load.
    """
    path = tmp_path / 'old.toml'
    text = '[track]\nenabled=true\n[track.params]\nchannel_to_track=["GFP"]\n[track.params.postprocess]\nenabled=true\nshape_similarity=0.8\n'
    path.write_text(text)
    config = load_settings(path)
    assert config['repair_track']['enabled']
    assert path.read_text() == text
    assert 'postprocess' not in TrackSettings.model_fields
    assert RepairTrackSettings.model_validate(config['repair_track']['params']).shape_similarity == 0.8


def test_repair_has_its_own_input_output_and_settings() -> None:
    """
    Prevent repair from consuming segmentation or sharing tracking's overwrite.
    """
    profile = DEFINITIONS[cst.StepName.REPAIR_TRACK].profile
    assert profile.input_artifact == cst.ARTI_TRACK
    assert not profile.input_alternatives
    assert profile.output_artifact == cst.ARTI_TRACK_REPAIRED
    assert profile.output_name == 'proc_track_repaired.tif'
    assert DEFINITIONS[cst.StepName.REPAIR_TRACK].settings_model is RepairTrackSettings
    assert 'postprocess' not in TrackSettings(channel_to_track=['GFP']).to_payload_dict()


@pytest.mark.parametrize('enabled,role', [(True, 'repaired'), (False, 'raw')])
def test_classification_uses_historical_parameters(enabled: bool, role: str) -> None:
    """
    Interpret stored history without rewriting any timestamp or execution record.
    """
    history = {'steps': {'track': {'timestamp': 'original', 'channels': {'0': {'postprocess': {'enabled': enabled}}}}}}
    original = deepcopy(history)
    assert tracking_output_role(history) == role
    assert history == original
    assert tracking_output_role({}) == 'unknown'
    assert tracking_output_role({'tracking_output_role': 'raw'}) == 'raw'
