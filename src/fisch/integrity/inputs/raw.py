"""Read-only raw acquisition validation shared by the pipeline and GUI."""

from __future__ import annotations

from collections import Counter
from functools import lru_cache
from fisch.run_data.api import FileFingerprint, fingerprint
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from scope_io import ScopeIO
from scope_io.metadata.resolve import channel_label_warning
from fisch.run_data.layout import ACQUISITION_METADATA_DIR_NAME
from .models import RawInputReport
from fisch.input_selection import collect_supported_files, filter_ignored

if TYPE_CHECKING:
    from fisch.run_data.api import ExperimentState


def _display_path(path: Path, root: Path) -> str:
    """
    Display a run-relative path when the input belongs to the run.
    """
    return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)


def _plan_acquisition_directories(files: Sequence[Path], root: Path) -> tuple[dict[Path, Path], list[str]]:
    """
    Plan unique grouping folders without renaming or moving original files.
    """
    ungrouped = [path for path in files if not (path.parent / ACQUISITION_METADATA_DIR_NAME).is_dir()]
    stems = Counter((path.parent, path.stem) for path in ungrouped)
    directories: dict[Path, Path] = {}
    destinations: dict[Path, list[Path]] = {}
    problems: list[str] = []
    for path in ungrouped:
        name = path.stem
        if stems[path.parent, path.stem] > 1:
            name += f"_{path.suffix[1:].lower()}"
        target = path.parent / name
        directories[path] = target
        destinations.setdefault(target, []).append(path)
    grouped_stems: dict[tuple[Path, str], list[Path]] = {}
    for path in files:
        if path not in directories:
            grouped_stems.setdefault((path.parent, path.stem), []).append(path)
    for (parent, stem), sources in grouped_stems.items():
        if len(sources) > 1:
            inputs = "\n".join(f"  {_display_path(path, root)}" for path in sources)
            problems.append(f"Duplicate stem {stem!r} inside existing acquisition folder: {_display_path(parent, root)}.\n"
                            f"{inputs}\nMove newly added inputs into a separate run subfolder before conversion; "
                            "existing acquisition paths must remain intact.")
    for target, sources in destinations.items():
        if target.exists() or len(sources) > 1:
            inputs = "\n".join(f"  {_display_path(path, root)}" for path in sources)
            problems.append(f"Cannot create acquisition folder: {_display_path(target, root)}. "
                            "The destination already exists or is shared by multiple inputs.\n"
                            f"{inputs}\nRename the affected input files or resolve the existing folder before conversion.")
    return directories, problems


def channel_label_warnings(counts: dict[Path, int], labels: Sequence[str] | None) -> tuple[str, ...]:
    """
    Warn about label counts without blocking conversion or duplicating mixed-input errors.
    """
    expected = set(counts.values())
    if not labels or len(expected) != 1:
        return ()
    count = next(iter(expected))
    warning = channel_label_warning(count, len(labels), default_labels=[f"C{index + 1}" for index in range(count)])
    return (warning,) if warning else ()


def inspect_raw_inputs(root: Path,
                       files: Sequence[Path] | None = None,
                       *,
                       channel_labels: Sequence[str] | None = None,
                       states: Sequence[ExperimentState] | None = None,
                       ) -> RawInputReport:
    """
    Check channel/frame counts and acquisition destinations without reading image pixels or changing files.
    """
    root = root.expanduser().resolve()
    inputs = (collect_supported_files(root, states=states) if files is None else
              filter_ignored(root, files, states=states))
    sources = sorted({path.resolve() for path in inputs})
    counts: dict[Path, int] = {}
    frames: dict[Path, tuple[int, ...]] = {}
    colors: dict[Path, list[str | None] | None] = {}
    problems: list[str] = []
    for path in sources:
        try:
            count, frame_counts, palette = _raw_facts(path, fingerprint(path))
            counts[path] = count
            colors[path] = list(palette) if palette is not None else None
            frames[path] = frame_counts
        except Exception as error:
            problems.append(f"Cannot read raw input metadata: {_display_path(path, root)}.\n"
                            f"{error}\nCheck that this is a readable supported ND2/TIFF acquisition.")
    if len(set(counts.values())) > 1:
        values = ", ".join(str(count) for count in sorted(set(counts.values())))
        inputs = "\n".join(f"  {_display_path(path, root)}: {count} {'channel' if count == 1 else 'channels'}"
                           for path, count in counts.items())
        problems.append(f"Cannot convert files with different numbers of channels ({values}).\n{inputs}\n"
                        "Place acquisitions with different channel counts in separate run directories.")
    directories, destination_problems = _plan_acquisition_directories(sources, root)
    if problems or destination_problems:
        destination_problems.append('For non-analysis inputs, add one run-relative file or folder path per line to '
                                    f'{root / ".pipeline/ignore.txt"}, then retry. '
                                    'Converted experiments use their exclusion flags instead.')
    return RawInputReport(counts, directories, tuple(problems + destination_problems),
                          channel_label_warnings(counts, channel_labels),
                          frames,
                          colors,
                          )


@lru_cache(maxsize=2048)
def _raw_facts(path: Path, revision: FileFingerprint | None) -> tuple[int, tuple[int, ...], tuple[str | None, ...] | None]:
    """
    Cache acquisition dimensions and colours per physical revision without pixels.
    """
    reader = ScopeIO.from_path(path).reader
    if path.suffix.lower() == '.nd2':
        count = reader.shape[reader.axes.index('T')] if 'T' in reader.axes else 1
        frames = (count,) * reader.series_count
    else:
        frames = tuple(series.shape[series.axes.index('T')] if 'T' in series.axes else 1
                       for series in reader.split_series())
    palette = reader.channel_colors
    return reader.channel_count, frames, tuple(palette) if palette is not None else None
