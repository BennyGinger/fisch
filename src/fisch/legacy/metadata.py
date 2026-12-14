"""Historical workflow and table metadata interpretation, without publication."""

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from fisch.environment import naming as current
from .settings import translate_registration_params
from .naming import LEGACY_PARQUET_ARTIFACT, LEGACY_PARQUET_MEMBERSHIP


def same_producer(first: str, second: str) -> bool:
    """
    Treat the historical I/O distribution name as the same producer after renaming.
    """
    aliases = {'fits-io': 'scope-io', 'fits': 'fisch'}
    first = first.lower().replace('_', '-')
    second = second.lower().replace('_', '-')
    return aliases.get(first, first) == aliases.get(second, second)


def translate_channel_metadata(data: Mapping[str, Any], *, key: str | None = None) -> dict[str, Any]:
    """
    Recover a historical channel index from its numeric map key, preserving its label.
    """
    translated = deepcopy(dict(data))
    channel = translated.get('channel')
    if (not isinstance(channel, int) or channel < 0) and key is not None:
        try:
            index = int(key)
        except (TypeError, ValueError):
            index = -1
        if index >= 0:
            if isinstance(channel, str) and channel:
                translated.setdefault('channel_label', channel)
            translated['channel'] = index
    return translated


def recorded_step_parameters(step: str, entry: Mapping[str, Any]) -> dict[str, Any]:
    """
    Interpret old parameters while preserving contradictory registration aliases.
    """
    payload = {key: deepcopy(value) for key, value in entry.items() if key not in ('channel', 'timestamp', 'channel_label')}
    if step in ('register_time', 'register_channel') and 'backend' in payload:
        payload = translate_registration_params(payload, preserve_conflicts=True)
    if step == 'track':
        payload.pop('postprocess', None)
    return payload


def historical_repair_settings(steps: Mapping[str, Any]) -> dict[str, Any] | None:
    """
    Expose the formerly nested repair parameters without altering recorded tracking.
    """
    historical = steps.get('track', {})
    entries = [historical['params']] if historical.get('params') else list(historical.get('channels', {}).values())
    values = [{key: deepcopy(value) for key, value in entry.get('postprocess', {}).items() if key != 'enabled'} for entry in entries]
    if not values or any(not entry for entry in values):
        return None
    return {'channels': {str(index): entry for index, entry in enumerate(values)}}


def parquet_field(fields: Mapping[bytes, bytes], key: bytes) -> bytes | None:
    """
    Prefer a current table field while accepting its supported historical spelling.
    """
    aliases = {current.PARQUET_ARTIFACT: LEGACY_PARQUET_ARTIFACT,
               current.PARQUET_MEMBERSHIP: LEGACY_PARQUET_MEMBERSHIP}
    return fields.get(key, fields.get(aliases.get(key, key)))


def translate_parquet_fields(fields: Mapping[bytes, bytes]) -> dict[bytes, bytes]:
    """
    Return current table field names without changing existing current values.
    """
    translated = dict(fields)
    for old, new in ((LEGACY_PARQUET_ARTIFACT, current.PARQUET_ARTIFACT),
                     (LEGACY_PARQUET_MEMBERSHIP, current.PARQUET_MEMBERSHIP)):
        if old in translated:
            translated.setdefault(new, translated.pop(old))
    return translated
