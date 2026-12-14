"""Read independent-mask identities and recorded registration geometry."""

from __future__ import annotations
from typing import Any
from scope_io.metadata.models import ImageMetadata
from pathlib import Path
from fisch.environment import constant as cst
from fisch.legacy.api import (branch_patterns)


def is_branch(path: Path) -> bool:
    """
    Identify REF/ROI masks through their FIScH-owned filename conventions.
    """
    return any(path.match(pattern) for pattern in branch_patterns())


def geometry(metadata: ImageMetadata) -> Any:
    """
    Return registration geometry independently of intensity-only revisions.
    """
    dependency = metadata.custom_metadata.get('geometry_dependency')
    if dependency is not None:
        return dependency
    revisions = metadata.custom_metadata.get("registration_revisions")
    if revisions is not None:
        return revisions
    steps = metadata.custom_metadata.get("steps", {})
    # Earlier branch files carry the original per-step registration metadata.
    # Later intensity-only writes copy it unchanged. A registration rerun gets
    # a fresh revision even if its settings happen to be identical.
    return [{"step": name, "metadata": step}
            for name, step in steps.items()
            if name in (cst.StepName.REGISTER_CHANNEL, cst.StepName.REGISTER_TIME)]
