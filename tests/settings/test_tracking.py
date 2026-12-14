"""Tracking and repair settings have independent responsibilities."""

import pytest
from pydantic import ValidationError

from fisch.settings.models import RepairTrackSettings, TrackSettings


def test_tracking_has_no_repair_parameters() -> None:
    """
    Keep tracking provenance independent from later repair settings.
    """
    settings = TrackSettings(channel_to_track=['GFP'])
    assert 'postprocess' not in type(settings).model_fields
    assert settings.to_payload_dict() == {'channel_to_track': ['GFP'], 'backend': 'trackastra'}


def test_independent_repair_settings_are_validated_and_recorded() -> None:
    """
    Validate the original numerical controls in their own settings model.
    """
    settings = RepairTrackSettings(shape_similarity=0.8, minimum_appearances=3,
                                    extrapolate_start=False, extrapolate_end=True)
    assert settings.workers == 5
    assert settings.model_dump() == {'shape_similarity': 0.8, 'minimum_appearances': 3,
                                      'extrapolate_start': False, 'extrapolate_end': True}
    with pytest.raises(ValidationError):
        RepairTrackSettings(shape_similarity=1.1)
