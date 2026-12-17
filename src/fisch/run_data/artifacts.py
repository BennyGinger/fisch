"""Read artifact provenance and construct portable revision references."""

from __future__ import annotations

from typing import Any
from fisch.legacy import api as legacy
from collections.abc import Iterable
from fisch.run_data.metadata._values import distribution_version
from copy import deepcopy
import json
import re
from functools import lru_cache
from .fingerprints import FileFingerprint, fingerprint
from .headers import inspect_header
from pathlib import Path
from scope_io.metadata.models import ImageMetadata
from scope_io.metadata.provenance import input_reference
from fisch.environment import constant as cst
from fisch.environment import naming

PARQUET_PROVENANCE_KEY = naming.PARQUET_ARTIFACT


def read_metadata(path: Path) -> ImageMetadata:
    """
    Read FIScH provenance from a TIFF header or Parquet schema.
    """
    if path.suffix.lower() != '.parquet':
        return inspect_header(path)[0]
    revision = fingerprint(path)
    if revision is None:
        raise FileNotFoundError(path)
    return deepcopy(_parquet_metadata(path.resolve(), revision))


@lru_cache(maxsize=2048)
def _parquet_metadata(path: Path, revision: FileFingerprint) -> ImageMetadata:
    """
    Cache schema facts for the current table revision without decoding rows.
    """
    import pyarrow.parquet as pq
    fields = pq.read_schema(path).metadata or {}
    data = legacy.parquet_field(fields, PARQUET_PROVENANCE_KEY)
    return ImageMetadata.from_dict(json.loads(data)) if data else ImageMetadata()


def compatible(metadata: ImageMetadata) -> bool:
    """
    Check format compatibility and the presence of structured revision provenance.
    """
    version = metadata.custom_metadata.get("pipeline_meta", {}).get("version", "")
    match = re.match(r"^(\d+)\.", str(version))
    minimum_major = int(cst.COMPATIBLE_VERSION.split(".", 1)[0])
    return bool(match and int(match[1]) >= minimum_major and has_structured_lineage(metadata))


def has_structured_lineage(metadata: ImageMetadata) -> bool:
    """
    Check revision references independently of the producing application version.
    """
    refs = metadata.artifact.derived_from
    return bool(metadata.artifact.created_at and isinstance(refs, list) and all(
        isinstance(ref, dict) and isinstance(ref.get('artifact_path'), str)
        and (ref.get('external') or ref.get('created_at')) for ref in refs))


def produced_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """
    Record the current FIScH producer version while preserving other metadata.
    """
    result = deepcopy(metadata)
    result.setdefault("pipeline_meta", {})["version"] = distribution_version(cst.DIST_PIPELINE)
    result['pipeline_meta']['created_by'] = cst.DIST_PIPELINE
    return result


def input_references(paths: Iterable[Path], output_directory: Path) -> list[dict[str, Any]]:
    """
    Record portable references to each distinct actual input revision.
    """
    return [input_reference(path, read_metadata(path), output_directory) for path in dict.fromkeys(paths)]
