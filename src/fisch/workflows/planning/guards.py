"""Enforce integrity findings before processing, editing or maintenance writes."""

from collections.abc import Mapping
from typing import Any
from fisch.integrity.inputs import workflow_step_problems


def require_workflow_steps(config: Mapping[str, Any]) -> None:
    """
    Reject incompatible included steps before processing or artifact decisions.
    """
    from fisch.environment.constant import validate_workflow_order
    validate_workflow_order()
    errors = [message for step, message in workflow_step_problems(config).items()
              if config.get(step, {}).get("enabled")]
    if errors:
        raise ValueError("\n".join(errors))
