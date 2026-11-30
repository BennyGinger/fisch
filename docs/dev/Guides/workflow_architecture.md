# Workflow responsibilities

| Package | Responsibility |
| --- | --- |
| `definitions/` | Step profiles/specifications, registry and configured input selection. |
| `experiments/` | Acquisition grouping, run-root recognition, source discovery and state assembly/persistence. |
| `metadata/` | Run/step metadata models and serialization values. |
| `artifacts/` | Artifact paths/provenance and REF/ROI geometry dependencies. |
| `fisch.integrity/` | Read-only Structure, Inputs, Artifacts, Completion and Space checks, with run-wide and step-wise reports. |
| `planning/` | All file/numerical plan construction, response settings, previews, processing budgets and maintenance orchestration. |
| `fisch.file_management/` | Execute reviewed file transformations; own file-operation contracts, write safeguards, backups, restore and rollback. |
| `runtime/` | Batch, conveyor and interactive execution; run decisions, progress and errors. |

`fisch.pipeline` coordinates these responsibilities. `planning/` and the other
relative packages in this table are under `fisch.workflows`; `fisch.integrity`
and `fisch.file_management`
are separate domains. Numerical implementations
remain in `fisch.tasks` and their submodules; GUI dialogs remain in `fisch.gui`.
The top-level `fisch` package contains the pipeline entry point and package files;
supporting implementations live in the responsibility packages below it.

## Integrity API and execution planning

Use `fisch.integrity.api.inspect_run()` for coordinated inspection and
`inspect_step()` for a focused series/step result. Each domain also exposes a
public API through `fisch.integrity.structure`, `.inputs`, `.artifacts`,
`.completion` or `.space`.

`RunIntegrityReport` contains `structure`, `inputs`, `artifacts`, `space` and
`steps[series_id][step_name]`. Each `StepIntegrityReport` contains `artifacts` and
`completion`. Step findings reference the same artifact records as the run report;
master-table integrity remains at run scope. Omitted checks are `None`; requested
checks that cannot run return `UnavailableInspection` with a reason. A storage
budget must be supplied before storage can be checked.

Master-table membership follows the available per-series measurement artifacts.
A converted series without a quantification or distance-profile table contributes
no input to the corresponding master. New or revised measurements, removal of a
contributing measurement, and exclusion of a contributor invalidate that master.
Pre-run inspection also propagates requested overwrite impact through existing
measurements to existing masters. Missing future measurements remain completion
work; they are not invented as master prerequisites. Master checks run as part of
artifact inspection for every operation, including conversion-only launches;
there is no separate `check_analysis` switch.

Integrity performs no repairs or execution-setting changes. Whole-step completion
checks the saved marker and output presence; channel completion uses the saved
channel markers. Artifact validity remains a separate inspection.

`inspect_run()` and `inspect_step()` use `pre_run=True` by default. Set
`pre_run=False` for static inspection. Both modes are read-only and compare
saved artifacts with configured processing settings.

| Behaviour | Static (`pre_run=False`) | Pre-run (`pre_run=True`) |
| --- | --- | --- |
| Inspect saved provenance and configured parameters | Yes | Yes |
| Predict overwrite impact on downstream artifacts and masters | No | Yes |
| Make completed work pending because overwrite is requested | No | Yes |
| Require compacted intermediates needed for reprocessing | No | Yes |
| Report an absent master when measurement inputs exist | No | Yes |

Missing step outputs remain pending in both modes. Static inspection preserves
recorded channel completion; pre-run inspection applies overwrite to requested
channels too.

`inspect_step(state, step, config, *, requested_items=None, pre_run=True)` always
inspects both artifact integrity and Completion. For only one concern, use that
domain's focused checker. A new step call inspects the run's artifact dependencies
before selecting the step's findings. To reuse a previous run inspection without
another scan, retrieve `run_report.steps[series_id][step]`; run-wide composition
already shares the original findings internally. An unavailable artifact check
retains its reason alongside the Completion result.

`fisch.workflows.planning.inspect_preflight()` combines artifact inspection with
`preview_rebuild()` for existing pipeline and maintenance reviews. Only its
`PreflightReport` adds `rebuild_outputs`; `ArtifactReport` has no executable output
plan. `apply_decision()` creates response settings, while workflow guards enforce
structure, inclusion and space constraints at their established operation points.

Data-only step contracts live in `workflows/definitions/contracts.py`.
`definitions/registry.py` binds those same contracts to numerical runners.
Importing the integrity API does not import numerical tasks or runner registration.
Portable membership/condition rules and accepted checkpoint semantics are shared
artifact support; registration preset resolution lives in `settings/registration.py`.
These are single implementations shared with processing and maintenance.

## Experiment and artifact inspection

- `experiments/acquisitions.py`: group an original acquisition and its series.
- `experiments/conversion.py`: read conversion coverage and imported channel
  names by source index. GUI startup requires coverage of every active original's
  expected series before opening processing directly.
- `experiments/roots.py`: resolve the selected folder or its nearest established
  parent run, otherwise accept the selection as a new run, including mixed fresh
  and portable processed acquisitions. Shared by GUI and CLI. Descendant run
  metadata does not determine the selected root or its processing settings.

- `integrity/structure/compatibility.py`: `inspect_run_compatibility()` inventories format/layout
  problems; `workflows.planning.require_current_run()` enforces the read-only boundary before migration.
- `integrity/artifacts/check.py`: `inspect_run()` compares recorded input revisions with
  current files, propagates conflicts and returns an `ArtifactReport`, without selecting execution or predicting rebuild outputs.
- `integrity/structure/locations.py`: `inspect_locations()` checks portable state/settings
  references and streams identity/tag columns from existing masters. It does not
  classify location differences as scientific provenance conflicts. Missing
  masters do not imply an update is needed.
- `workflows/planning/decisions.py`: `apply_decision()` resolves explicit pre-run choices into
  a settings copy without modifying artifacts.
- `integrity/artifacts/impact.py`: shared dependency impact and source classification; execution settings remain in workflow planning.
- `integrity/artifacts/models.py`: artifact records and inspection reports. Structure and Inputs own their report models; workflow planning owns the rebuild preview subtype.
- `integrity/space/check.py`: read-only storage reports and raw/final-array output estimates. Workflow planning enforces the result before writes.
- `workflows/planning/space.py`: count pending enabled outputs before pipeline execution.
- `artifacts/provenance.py`: metadata reading, compatibility, input references and
  creation of output revision metadata. FIScH-specific logic stays out of scope_io.
- `artifacts/paths.py`: locate current/compacted images and resolve viewer/tuner
  inputs through the step contracts used by execution. Tuners prefer their planned
  input, but may preview an available enabled upstream image (including converted
  raw) when that input is absent. A callback retains a visible input warning.
  Execution's `resolve_inputs()` remains strict; preview fallback does not change
  pipeline processing or relink stale provenance.
- `artifacts/branch_masks.py`: validate REF/ROI registration dependencies and
  refresh accepted metadata without changing drawing pixels.

Convert's Next action prepares acquisition-local label mappings through
`channel_labels/conversion.py`, then reuses the existing label transaction and
rollback before starting fresh conversion. Per-file mappings allow mixed imported
names without renaming source acquisitions or image pixels. Conversion-label
provenance is updated to the effective requested names, including originally
implicit defaults. Draft settings follow unambiguous old-to-new mappings; Convert's
requested values remain authoritative. Saving settings and Run pipeline do not
invoke this operation. See the [implementation record](../Done/conversion_import_labels.md).

GUI inventory excludes absent master tables from outdated-result reporting.
Initial run loading executes inventory, raw metadata and size checks in the
existing `run_file_task` worker with a Processing dialog, then applies the results
to GUI controls on the main thread. Saved settings are loaded before that single
inspection, avoiding a preliminary scan with template settings.
The wait screen remains visible while results are applied on the GUI thread.
Image channel names and imported-label suggestions are read in the worker and
cached; phase access reuses inventory rather than repeatedly searching the tree.
Manage files likewise prepares result checks, backup inventory, geometry reviews,
guidance and action availability in a background task. Main-window opening reuses
its fresh compatibility check and saves settings without a redundant full scan.
Tuner Apply callbacks rebuild controls from the current draft and cached inventory;
they do not invoke full run inspection. Embedded SegTune/compartment and background
draft updates do not run filesystem write checks. Standalone settings saves and
registration-cache writes retain compatibility checks, executed by the shared
background task dialog. Main Save settings and Run still refresh the checks normally.
GUI launch checks source metadata in a background task and saves settings without
repeating the full GUI inventory; the worker's preflight remains authoritative.
Conflict diagrams use one index of normalized report paths and experiment-local
record/planned-output groups. Graph preparation runs behind the Processing dialog;
Qt widgets consume the prepared groups on the main thread. Review choices and
execution decisions are unchanged, and graph construction does not rescan artifacts.
Execution checks retain missing-master planning. Conversion comparisons resolve
effective labels, using shared source colors and recorded artifact names rather
than treating an empty label list as a different processing operation by itself.

Format/layout status is separate from stale-result checks: a run can use the
current format while some downstream results need attention.
Execution completion is separate from both: `integrity/completion/check.py` uses
`decide_run()` to identify completed and pending work, while
`runtime/scheduler/planning.py` selects enabled steps.

Pipeline space is checked before logging/settings publication or numerical work,
then pending steps check again through task preparation (conversion checks before
acquisition grouping). File-management planners and executors use the same
space guard. Deleting retained history requires no extra data-copy budget.

## File management and maintenance planning

Cross-domain callers use `fisch.file_management.api` for file operations and
`fisch.workflows.planning.api` for maintenance plans and sequencing. GUI/CLI
presentation remains outside both. File-only actions do not launch processing.

| Planning (`workflows/planning/`) | Execution (`fisch/file_management/`) |
| --- | --- |
| `api.py`: guarded plan entry points and reviewed processing invocation | `api.py`: execution operations, plan contracts and retained-history inventory |
| `relocation.py`, `naming.py`: select moves, references and migration layout | `relocation.py`, `migration.py`, `naming.py`: execute moves, transform metadata/tables and retire old containers |
| `compaction.py`: eligibility, exact kept/removed files, conflict review and optional rebuild sequence | `compaction.py`: recheck preview fingerprints/space, publish canonical files and roll back failures |
| `reset.py`: validate originals, select removals and hold the lock across plan/apply | `reset.py`: execute those moves/removals and preserve partial-failure guidance |
| `rebuild.py`: `ProcessingPlan`, numerical scope/settings, replacement selection, output/dependency verification, master rebuilding and upgrade sequence | `rebuild.py`: protected state/settings publication, pending-upgrade marker and superseded-file cleanup |

`file_management/models.py` owns `PortablePlan`, `CompactionPlan`,
`CompactionSelection` and `ResetPlan`; they are executor input contracts shared
with planners. `history.py` owns `Snapshot` and inventories/restores/deletes
explicitly selected history. `snapshots.py` retains coherent experiment/state
copies. `run_history.py` retains/restores complete run folders, excluding retained
history from recursive copies. `transactions.py` remains the single rollback
implementation.

Rebuild orchestration supplies the files to keep and the settings to enable.
`finalize_rebuild()` keeps its transaction open while the workflow verifies
integrity, so a failed dependency check still restores the previous state,
settings and superseded files. `protect_files()` likewise supports transactional
master-table publication. Both are used inside the workflow's existing writer
lock. Numerical tasks and table aggregation remain their existing implementations.

`plan_required_rebuild()` combines full reconstruction for migrated/compacted
series with downstream-only scopes for other stale series. Healthy experiments
remain outside that scope. `compact_run()` coordinates review/rebuild/confirmation
in workflow planning, then calls `apply_compaction()` with the accepted plan.

`settings.loader.run_config()` is the single saved-settings/fallback loader shared
by planning and presentation. Compatibility and free-space enforcement have a
single implementation in `file_management/guards.py`. Its lightweight public
guards are also re-exported through the existing workflow planning package:
processing tasks must be able to import them while the numerical registry loads.
The maintenance API lives in `workflows.planning.api` so these lightweight imports
do not eagerly load rebuild orchestration. There are no adapters at the old
`workflows/file_management/` path.

## Shared user interfaces

- `fisch.gui.file_management.manager`: the GUI/CLI Manage files entry point, with
  Experiment files and Manage backups sections.
- `fisch.gui.file_management.guidance`: shared plain-language summary, next actions
  and expandable affected-file details. The main status tooltip and the GUI/CLI
  manager use the same explanations; there is no separate Details dialog.
- `fisch.gui.file_management.compaction`: conflict review and exact compaction preview.
- `fisch.gui.file_management.tasks`: shared responsive execution of reviewed file writes.
- `fisch.gui.file_preview`: reusable document-icon rendering, per-file change lists
  and adapters for reviewed migration, processing, compaction and restore plans.
  `overview.py` aggregates stages across the run, deduplicating shared originals;
  `stage_files.py` lists exact per-file actions grouped by acquisition and series.
  These are temporary presentation models, not another persisted artifact registry.
- `fisch.gui.artifact_lineage`: recorded conflict dependencies and geometry-only
  REF/ROI relationships, adapted into the same file-preview renderer.
- `fisch.gui.run_result.dialog`: shared completion summary, full-report access and
  successful-run management navigation.
- `fisch.gui.run_result.report`: resizable, scrollable presentation of the full report.
- `runtime/progress/outcome.py`: Qt-independent success/failure/cancellation
  classification; intentional drawing skips are not failures.

Main-window completion waits for worker shutdown before opening management. The
interactive CLI uses a local Qt event loop, allowing nested maintenance without
quitting the main application or showing duplicate completion dialogs.

The main GUI's `PipelineWorker` supervises a spawned pipeline process from its
Qt worker thread. `pipeline_process.py` exchanges existing mask/tracking requests,
artifact decisions, logs and progress snapshots over a local pipe. No pixel
arrays are transported. Stop run requests cancellation, then terminates the
isolated process tree if processing does not return promptly. The run writer
lock belongs to that process and is released by the OS on termination. This
adds no persistent resume state; existing artifact publication/checks remain
responsible for outputs. Intentional Quit terminates FIScH-owned descendants and
exits with status 0 so the startup supervisor does not offer installation repair.

## Reference

Existing material moved from the project README; it has not been rewritten into a new walkthrough.

### Design

FIScH owns experiment discovery, scheduling, state, paths, provenance, and saved
artifacts. Numerical work is delegated to focused submodules that accept arrays
and can also be used independently:

- `scope_io` reads microscopy formats and writes metadata-rich FIScH TIFFs.
- `stackalign` performs time-wise and cross-channel registration.
- `bg_sub` removes spatially varying image background.
- `cellpose_kit` provides a stable Cellpose v3/v4 segmentation interface.
- `tracklink` links segmented objects over time.
- `mask_interpolation` completes sparsely drawn reference and ROI masks.
- `bioimagequant` performs object extraction and distance-profile analysis.
- `progress_bar` provides terminal progress and controlled log display.

`fisch.pipeline` is the top-level processing entry point. Supporting workflow code
is grouped into definitions, experiments, metadata, artifacts, planning
and runtime execution, alongside the integrity and file-management domains. See the [workflow responsibility map](workflow_architecture.md)
for module locations; `fisch.file_management.api` executes file actions and
`fisch.workflows.planning.api` constructs plans and coordinates maintenance.


## Changing processing order

`WORKFLOW_ORDER` in `src/fisch/environment/constant.py` is the source of truth
for stage order. Edit that tuple and restart FIScH. Image-stage discovery,
registry input defaults, configured input selection, GUI ordering and file
labels derive from it. Output artifact identities and filenames remain fixed.
Background subtraction and the two registration steps may be permuted freely.
Validation rejects missing or duplicate steps, conversion after processing,
preprocessing after segmentation, and tracking or analysis before their
prerequisites. This is a source configuration, not a per-run GUI preference.

The checker compares portable recorded input references with the inputs required
by the current enabled flow. New output metadata also carries `workflow_order`:
the executed ancestry inherited from the input plus the producing step. The
checker compares its relative order with the current tuple and reports a rebuild
conflict; saved history never selects the execution order. That history survives
moving acquisitions and compacting away intermediate images. Independent
analysis branches do not become stale merely because they exchange positions.
Older outputs without order history continue to use their existing input
provenance checks; deleted intermediates in older compacted experiments cannot
provide a complete historical order. Rebuild those experiments if changing their
processing order.
