"""Bind shared workflow contracts to their numerical execution runners."""

from typing import Any
from fisch.environment.constant import StepName
from fisch.tasks.convert import convert
from fisch.tasks.segmentation.segment import segment
from fisch.tasks.bg_sub import remove_bg
from fisch.tasks.registration.register_channel import register_channel
from fisch.tasks.registration.register_time import register_time
from fisch.tasks.tracking.track import track
from fisch.tasks.tracking.repair import repair_track
from fisch.tasks.analysis.extraction import extract
from fisch.tasks.analysis.dist_profile import run_distance_profile
from fisch.steps.api import step_definitions
from fisch.workflows.runtime.steps.models import StepSpec

_RUNNERS = {
    StepName.CONVERT: convert,
    StepName.BG_SUB: remove_bg,
    StepName.REGISTER_TIME: register_time,
    StepName.REGISTER_CHANNEL: register_channel,
    StepName.SEGMENT: segment,
    StepName.TRACK: track,
    StepName.REPAIR_TRACK: repair_track,
    StepName.EDIT_TRACK: None,
    StepName.EXTRACT: extract,
    StepName.DISTANCE_PROFILE: run_distance_profile,
}

REGISTRY: dict[str, StepSpec[Any]] = {
    name: StepSpec(profile=definition.profile,
                   settings_model=definition.settings_model,
                   item_runner=_RUNNERS[StepName(name)],
                   pool="gpu" if name in (StepName.SEGMENT, StepName.TRACK) else "cpu",
                   kind=definition.kind,
                   max_concurrency=(3 if name == StepName.SEGMENT else 5 if name == StepName.REPAIR_TRACK else
                                    1 if name in (StepName.TRACK, StepName.REGISTER_TIME, StepName.EDIT_TRACK, StepName.EXTRACT) else None),
                   )
    for name, definition in step_definitions().items()
}
