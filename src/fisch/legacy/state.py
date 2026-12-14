"""Translate historical experiment-state field names before ordinary validation."""

from collections.abc import Mapping
from copy import deepcopy
from typing import Any


def translate_state(data: Mapping[str, Any]) -> dict[str, Any]:
    """
    Return a copy using compacted terminology and preserve missing-field semantics.
    """
    translated = deepcopy(dict(data))
    for old, new in (('archived', 'compacted'), ('archive_conflicts_accepted', 'compaction_conflicts_accepted')):
        if old in translated:
            translated.setdefault(new, translated.pop(old))
    artifacts = translated.get('artifacts')
    if isinstance(artifacts, dict):
        translated['artifacts'] = {{'image_archived': 'image_compacted', 'mask_archived': 'mask_compacted'}.get(kind, kind): value
                                   for kind, value in artifacts.items()}
    return translated
