"""Pure tracking-settings translation and historical output classification."""

from collections.abc import Mapping
from typing import Any, Literal

TrackingRole = Literal['raw', 'repaired', 'unknown']




def tracking_output_role(custom: Mapping[str, Any]) -> TrackingRole:
    """
    Classify the recorded computation without inventing timestamps or dependencies.
    """
    marker = custom.get('tracking_output_role')
    if marker in ('raw', 'repaired'):
        return marker
    steps = custom.get('steps', {})
    if not isinstance(steps, Mapping):
        return 'unknown'
    track = steps.get('track', {})
    if not isinstance(track, Mapping):
        return 'unknown'
    channels = track.get('channels', {})
    values = list(channels.values()) if isinstance(channels, Mapping) and channels else [track.get('params', {})]
    flags: set[bool] = set()
    for value in values:
        if not isinstance(value, Mapping) or not isinstance(value.get('postprocess'), Mapping):
            return 'unknown'
        flag = value['postprocess'].get('enabled')
        if not isinstance(flag, bool):
            return 'unknown'
        flags.add(flag)
    return 'repaired' if flags == {True} else 'raw' if flags == {False} else 'unknown'
