"""Translate supported historical settings without modifying caller documents."""

from collections.abc import Mapping, MutableMapping
from copy import deepcopy
from typing import Any, TypeVar


SettingsDocument = TypeVar("SettingsDocument", bound=MutableMapping[str, Any])


def _normalize_registration_algorithms(document: MutableMapping[str, Any]) -> bool:
    """
    Rename legacy registration backend keys while preserving their TOML values.
    """
    changed = False
    for name in ("register_time", "register_channel"):
        step = document.get(name)
        if not isinstance(step, MutableMapping):
            continue
        params = step.get("params")
        if isinstance(params, MutableMapping) and "backend" in params:
            step['params'] = translate_registration_params(params)
            changed = True
    return changed


def translate_settings(document: SettingsDocument) -> SettingsDocument:
    """
    Return a current-schema copy, retaining TOML comments and original values.
    """
    translated = deepcopy(document)
    _normalize_registration_algorithms(translated)
    _translate_tracking_settings(translated)
    return translated


def _translate_tracking_settings(document: MutableMapping[str, Any]) -> bool:
    """
    Translate old postprocess settings in memory before validating current models.
    """
    track = document.get('track')
    if not isinstance(track, Mapping):
        return False
    params = track.get('params')
    if not isinstance(params, MutableMapping) or 'postprocess' not in params:
        return False
    old = params.pop('postprocess')
    if isinstance(old, Mapping) and 'repair_track' not in document:
        values = {key: deepcopy(value) for key, value in old.items() if key != 'enabled'}
        values['overwrite'] = bool(params.get('overwrite', False))
        document['repair_track'] = {'enabled': bool(track.get('enabled', False) and old.get('enabled', False)),
                                    'params': values}
    return True



def translate_registration_params(params: SettingsDocument, *, preserve_conflicts: bool = False) -> SettingsDocument:
    """
    Translate the old backend key, retaining conflicting recorded evidence on request.
    """
    translated = deepcopy(params)
    if 'backend' in translated:
        previous = translated['backend']
        translated.setdefault('algorithm', previous)
        if not preserve_conflicts or translated['algorithm'] == previous:
            translated.pop('backend')
    return translated
