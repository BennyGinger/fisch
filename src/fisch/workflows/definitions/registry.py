"""Bind shared workflow contracts to their numerical execution runners."""

from typing import Any
from fisch.environment.constant import StepName
from fisch.tasks import convert, segment, remove_bg, register_channel, register_time, track, repair_track, extract, run_distance_profile
from fisch.workflows.definitions.contracts import step_definitions
from fisch.workflows.definitions.models import StepSpec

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
                   kind="interactive" if name == StepName.EDIT_TRACK else "automatic",
                   max_concurrency=(3 if name == StepName.SEGMENT else 5 if name == StepName.REPAIR_TRACK else
                                    1 if name in (StepName.TRACK, StepName.REGISTER_TIME, StepName.EDIT_TRACK, StepName.EXTRACT) else None),
                   )
    for name, definition in step_definitions().items()
}
