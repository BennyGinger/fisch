"""Resolve producer dependencies for the enabled processing chain."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any
from fisch.environment import constant as cst
from fisch.steps.api import ArtifactRequirement, StepProfile

IMAGE_OUTPUTS = cst.IMAGE_OUTPUTS


def quantification_mask_kind(config: Mapping[str, Any]) -> cst.ArtifactType:
    """
    Select the latest included mask producer before looking for any saved files.
    """
    if config.get(cst.StepName.REPAIR_TRACK, {}).get("enabled"):
        return cst.ARTI_TRACK_REPAIRED
    if config.get(cst.StepName.TRACK, {}).get("enabled"):
        return cst.ARTI_TRACK
    if config.get(cst.StepName.SEGMENT, {}).get("enabled"):
        return cst.ARTI_SEG
    raise ValueError("Quantification requires Segmentation, Tracking or Repair tracks to be included in the workflow.")


def configured_profile(profile: StepProfile, config: Mapping[str, Any]) -> StepProfile:
    """
    Disabled preprocessing stages are bypassed, even when old files exist.
    """
    cst.validate_workflow_order()
    image = cst.ARTI_IMG_RAW
    for step in cst.WORKFLOW_ORDER:
        if step == profile.step_name:
            break
        if step in IMAGE_OUTPUTS and config.get(step, {}).get("enabled", False):
            image = IMAGE_OUTPUTS[step]
    if profile.step_name == cst.StepName.TRACK:
        return replace(profile, additional_artifacts=(image,))
    if profile.step_name == cst.StepName.EDIT_TRACK:
        return replace(profile, input_artifact=(cst.ARTI_TRACK_REPAIRED if config.get(cst.StepName.REPAIR_TRACK, {}).get("enabled") else cst.ARTI_TRACK),
                       additional_artifacts=(image,))
    if profile.step_name == cst.StepName.EXTRACT:
        mask = quantification_mask_kind(config)
        edited = bool(config.get(cst.StepName.EDIT_TRACK, {}).get("enabled"))
        requirement = ArtifactRequirement(mask,
                                           preferred_artifacts=(cst.ARTI_TRACK_EDITED,) if edited else (),
                                           required_step=cst.StepName.EDIT_TRACK if edited and mask in (cst.ARTI_TRACK, cst.ARTI_TRACK_REPAIRED) else None,
                                           )
        return replace(profile, input_artifact=image, input_alternatives=(),
                       additional_artifacts=(mask,), mask_requirement=requirement)
    if profile.step_name in (*IMAGE_OUTPUTS.keys(), cst.StepName.SEGMENT) and profile.step_name != cst.StepName.CONVERT:
        return replace(profile, input_artifact=image, input_alternatives=())
    if profile.input_artifact in (cst.ARTI_IMG, *cst.IMAGE_STAGE_ARTIFACTS):
        return replace(profile, input_artifact=image, input_alternatives=())
    if cst.ARTI_IMG in profile.additional_artifacts:
        return replace(profile, additional_artifacts=tuple(
            image if kind == cst.ARTI_IMG else kind for kind in profile.additional_artifacts))
    return profile
