"""Publish accepted independent-mask geometry metadata without changing pixels."""

from __future__ import annotations
from fisch.run_data.api import ExperimentState, geometry, utc_now, compatible, produced_metadata, read_metadata
from dataclasses import replace
from pathlib import Path
from fisch.environment import constant as cst
from scope_io.writers.metadata_update import rewrite_metadata


def refresh_branch(path: Path, image: Path, *, accept_geometry: bool = False) -> None:
    """
    Refresh branch.
    """
    old = read_metadata(path)
    source = read_metadata(image)
    changed = geometry(old) != geometry(source)
    if changed and not accept_geometry:
        raise ValueError(f"Registration changed: review {path.name} against the current image before reusing its geometry.")
    if compatible(old) and old.custom_metadata.get("geometry_dependency") == geometry(source):
        return
    # Keep existing revisions; upgrading an older branch's metadata is an explicit
    # exception authorized for retained manual drawings, never a pixel rebuild.
    revision = old if old.artifact.created_at else old.new_revision()
    payload = revision.with_custom_metadata(produced_metadata(dict(old.custom_metadata)))
    payload = payload.with_custom_metadata({"geometry_dependency": geometry(source)})
    if changed:
        payload = payload.with_custom_metadata({'geometry_review': {
            'accepted_at': utc_now(), 'previous_geometry': geometry(old),
            'accepted_geometry': geometry(source)}})
    payload = replace(payload, artifact=replace(payload.artifact, derived_from=[]))
    rewrite_metadata(path, payload)



def refresh_branches(state: ExperimentState) -> None:
    """
    Refresh branches.
    """
    image = state.artifact(cst.ARTI_IMG)
    if image is None or not image.is_file():
        return
    for pattern in (cst.REFERENCE_TEMPLATE, cst.ROI_TEMPLATE):
        for path in state.workdir.glob(pattern.format(label="*")):
            refresh_branch(path, image)
