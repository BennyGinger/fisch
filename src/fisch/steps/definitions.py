"""Processing step contracts shared by checking, planning and execution."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal, Mapping
from fisch.environment import constant as cst
from fisch.environment.constant import StepName
from fisch.settings.models import BGSubSettings, ConvertSettings, RegisterChannelSettings, RegisterTimeSettings, SegmentSettings, TrackSettings, RepairTrackSettings, EditTrackSettings, ExtractSettings, DistanceProfileSettings, SettingsModel
from .models import StepProfile


@dataclass(frozen=True)
class StepDefinition:
    """
    Describe step inputs, outputs and parameter validation without a runner.
    """
    profile: StepProfile
    settings_model: type[SettingsModel]
    kind: Literal["automatic", "interactive"] = "automatic"

    @property
    def is_interactive(self) -> bool:
        """
        Return whether this operation requires interactive acceptance.
        """
        return self.kind == "interactive"

    def model_validate(self, params: Mapping[str, Any]) -> SettingsModel:
        """
        Validate parameters using the same model execution consumes.
        """
        return self.settings_model.model_validate(params)


def step_definitions() -> dict[str, StepDefinition]:
    """
    Build step contracts using the current source-configured workflow order.
    """
    definitions: dict[str, StepDefinition] = {
        StepName.CONVERT: StepDefinition(
            profile=StepProfile(step_name=StepName.CONVERT,
                                distribution=cst.DIST_IO,
                                input_artifact=cst.ARTI_RAW,
                                output_artifact=cst.ARTI_IMG_RAW,
                                output_name=cst.ARRAY_RAW,
                                ),
            settings_model=ConvertSettings,
        ),
        StepName.BG_SUB: StepDefinition(
            profile=StepProfile(step_name=StepName.BG_SUB,
                                distribution=cst.DIST_BG_SUB,
                                input_artifact=cst.ARTI_IMG,
                                output_artifact=cst.ARTI_IMG_BGSUB,
                                output_name=cst.ARRAY_BGSUB,
                                ),
            settings_model=BGSubSettings,
        ),
        StepName.REGISTER_TIME: StepDefinition(
            profile=StepProfile(step_name=StepName.REGISTER_TIME,
                                distribution=cst.DIST_REGISTER,
                                input_artifact=cst.ARTI_IMG,
                                output_artifact=cst.ARTI_IMG_TIME,
                                output_name=cst.ARRAY_REG_TIME,
                                ),
            settings_model=RegisterTimeSettings,
        ),
        StepName.REGISTER_CHANNEL: StepDefinition(
            profile=StepProfile(step_name=StepName.REGISTER_CHANNEL,
                                distribution=cst.DIST_REGISTER,
                                input_artifact=cst.ARTI_IMG,
                                output_artifact=cst.ARTI_IMG_CHANNEL,
                                output_name=cst.ARRAY_REG_CHANNEL,
                                ),
            settings_model=RegisterChannelSettings,
        ),
        StepName.SEGMENT: StepDefinition(
            profile=StepProfile(step_name=StepName.SEGMENT,
                                distribution=cst.DIST_SEG,
                                input_artifact=cst.ARTI_IMG,
                                output_artifact=cst.ARTI_SEG,
                                output_name=cst.MASK_SEG,
                                ),
            settings_model=SegmentSettings,
        ),
        StepName.TRACK: StepDefinition(
            profile=StepProfile(step_name=StepName.TRACK,
                                distribution=cst.DIST_TRACK,
                                input_artifact=cst.ARTI_SEG,
                                additional_artifacts=(cst.ARTI_IMG,),
                                output_artifact=cst.ARTI_TRACK,
                                output_name=cst.MASK_TRACK,
                                ),
            settings_model=TrackSettings,
        ),
        StepName.REPAIR_TRACK: StepDefinition(
            profile=StepProfile(step_name=StepName.REPAIR_TRACK,
                                distribution=cst.DIST_PIPELINE,
                                input_artifact=cst.ARTI_TRACK,
                                output_artifact=cst.ARTI_TRACK_REPAIRED,
                                output_name=cst.MASK_TRACK_REPAIRED),
            settings_model=RepairTrackSettings,
        ),
        StepName.EDIT_TRACK: StepDefinition(
            profile=StepProfile(step_name=StepName.EDIT_TRACK,
                                distribution=cst.DIST_PIPELINE,
                                input_artifact=cst.ARTI_TRACK,
                                additional_artifacts=(cst.ARTI_IMG,),
                                output_artifact=cst.ARTI_TRACK_EDITED,
                                output_name=cst.MASK_TRACK_EDITED,
                                ),
            settings_model=EditTrackSettings,
            kind="interactive",
        ),
        StepName.EXTRACT: StepDefinition(
            profile=StepProfile(step_name=StepName.EXTRACT,
                                distribution=cst.DIST_EXTRACT,
                                input_artifact=cst.ARTI_IMG,
                                output_artifact=cst.ARTI_QUANTI,
                                output_name=cst.QUANTI_NAME,
                                ),
            settings_model=ExtractSettings,
        ),
        StepName.DISTANCE_PROFILE: StepDefinition(
            profile=StepProfile(step_name=StepName.DISTANCE_PROFILE,
                                distribution=cst.DIST_DISTANCE_PROFILE,
                                input_artifact=cst.ARTI_IMG,
                                output_artifact=cst.ARTI_DIST_PROF,
                                output_name=cst.DISTANCE_PROFILE_NAME,
                                ),
            settings_model=DistanceProfileSettings,
        ),
    }


    # Default profiles also follow the current flow when used outside a configured run.
    # Configured execution narrows these alternatives to the latest enabled producer.
    _images: list[str] = []
    for _step in cst.WORKFLOW_ORDER:
        _spec = definitions[_step]
        if _spec.profile.input_artifact == cst.ARTI_IMG:
            _spec = replace(_spec, profile=replace(_spec.profile,
                            input_artifact=_images[-1],
                            input_alternatives=tuple(reversed(_images[:-1]))))
            definitions[_step] = _spec
        if _step in cst.IMAGE_OUTPUTS:
            _images.append(cst.IMAGE_OUTPUTS[_step])
    return definitions


DEFINITIONS = step_definitions()
