"""Public read-only recognition and translation of supported historical data."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, TYPE_CHECKING

from .metadata import (same_producer, translate_channel_metadata, recorded_step_parameters,
                       historical_repair_settings, parquet_field, translate_parquet_fields)
from .settings import translate_settings, translate_registration_params
from .state import translate_state
from .tracking import tracking_output_role
from .naming import (LEGACY_RUN_METADATA, LEGACY_ACQUISITION_METADATA, LEGACY_SETTINGS,
                     LEGACY_PREFIX, LEGACY_PARQUET_ARTIFACT, LEGACY_PARQUET_MEMBERSHIP,
                     LEGACY_FILES, LEGACY_IMAGES, LEGACY_MASKS, INTERNAL_DIRECTORIES,
                     canonical_name, canonical_path, is_legacy_name, metadata_directory,
                     branch_patterns, read_names, branch_files, is_history, legacy_paths)

if TYPE_CHECKING:
    from scope_io.metadata.models import ImageMetadata
    from fisch.file_management.models import PortablePlan
    from fisch.run_data.api import ExperimentState


def effective_tracking_state(state: ExperimentState) -> ExperimentState:
    """
    Interpret historical mask roles in memory without modifying saved state or files.
    """
    from .artifacts import effective_tracking_state as interpret
    return interpret(state)


def legacy_final_without_raw(state: ExperimentState) -> bool:
    """
    Recognise a verified historical repaired final with no genuine raw intermediate.
    """
    from .artifacts import legacy_final_without_raw as recognise
    return recognise(state)


def prepare_migration_state(state: ExperimentState) -> ExperimentState:
    """
    Interpret the saved stages and roles of an accepted historical experiment.
    """
    from .migration import prepare_state
    return prepare_state(state)


def migrate_payload(payload: ImageMetadata, *, inputs: Sequence[Mapping[str, Any]] = ()) -> ImageMetadata:
    """
    Build an accepted migration payload in memory while preserving historical facts.
    """
    from .migration import migrate_payload as translate
    return translate(payload, inputs=inputs)


def accepted_inputs(path: Path, state: ExperimentState) -> list[dict[str, Any]]:
    """
    Identify retained dependencies for an explicit migration without inventing history.
    """
    from .migration import accepted_inputs as inspect
    return inspect(path, state)


def plan_migration(root: Path) -> PortablePlan | None:
    """
    Review adoption of supported historical data without modifying the run.
    """
    from .migration import plan_migration as plan
    return plan(root)


__all__ = ['translate_settings', 'translate_registration_params', 'translate_state', 'translate_channel_metadata',
           'recorded_step_parameters', 'historical_repair_settings', 'same_producer',
           'parquet_field', 'translate_parquet_fields', 'tracking_output_role',
           'effective_tracking_state', 'legacy_final_without_raw', 'prepare_migration_state',
           'migrate_payload', 'accepted_inputs', 'plan_migration', 'LEGACY_RUN_METADATA', 'LEGACY_ACQUISITION_METADATA',
           'LEGACY_SETTINGS', 'LEGACY_PREFIX', 'LEGACY_PARQUET_ARTIFACT', 'LEGACY_PARQUET_MEMBERSHIP',
           'LEGACY_FILES', 'LEGACY_IMAGES', 'LEGACY_MASKS', 'INTERNAL_DIRECTORIES',
           'canonical_name', 'canonical_path', 'is_legacy_name', 'metadata_directory',
           'branch_patterns', 'read_names', 'branch_files', 'is_history', 'legacy_paths']
