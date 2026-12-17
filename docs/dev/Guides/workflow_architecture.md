# Workflow responsibilities

| Package | Responsibility |
| --- | --- |
| `fisch.steps/` | Runner-free step descriptions, settings contracts and explicit artifact requirements. |
| `fisch.tasks/` | Saved processing input resolution and numerical implementations. |
| `fisch.run_data/` | Saved experiment state, provenance value types, persistence, artifact representation and storage layout. |
| `fisch.input_selection/` | Raw source discovery, run-relative ignore rules and portable converted-experiment exclusion. |
| `fisch.integrity/` | Read-only Structure, Inputs, Artifacts, Completion and Space checks, with run-wide and step-wise reports. |
| `planning/` | Configured producer dependencies, pipeline preparation guards, compacted-series execution scopes and processing budgets. |
| `fisch.file_management/` | Plan and apply reviewed file operations; own contracts, safeguards, backups, restore and rollback. |
| `runtime/` | Runner bindings, scoped execution, batch/conveyor/interactive engines, progress and errors. |

`fisch.pipeline` coordinates these responsibilities. `planning/` and the other
relative packages in this table are under `fisch.workflows`; `fisch.integrity`,
`fisch.input_selection`, `fisch.run_data`, `fisch.steps`, `fisch.tasks` and
`fisch.file_management` are separate domains. Numerical implementations
remain in `fisch.tasks` and their submodules; GUI dialogs remain in `fisch.gui`.
The top-level `fisch` package contains the pipeline entry point and package files;
supporting implementations live in the responsibility packages below it.

## Shared step contracts and processing inputs

`fisch.steps.api` exposes `StepProfile`, `StepDefinition`, `ArtifactRequirement`,
`DEFINITIONS` and `step_definitions()`. This is a runner-free description of available
processing operations. The catalogue owns settings models and automatic/interactive
identity; the runtime registry adds concrete runners and resource requirements.
Source-configured default image dependencies still follow `WORKFLOW_ORDER`, as
before; per-run enabled-stage selection belongs to planning. There is one catalogue
construction implementation, not separate definitions for checking and execution.

`fisch.workflows.planning.api.configured_profile()` resolves enabled image/mask
producers and accepted-edit requirements. `quantification_mask_kind()` supplies the
same selected-producer rule for input inspection. Processing-space budgets and
write guards retain their focused `planning.space`, `planning.guards` and
`file_management.guards` boundaries; package initializers do not eagerly load them.

`fisch.tasks.api` exposes `resolve_inputs()`, `resolve_quantification_mask()` and
`mask_requirement()`. These are read-only input operations shared by integrity,
processing and previews. Importing them does not initialize numerical engines.
Numerical task entry points remain in their focused implementation modules;
`tasks/__init__.py` no longer eagerly imports all runners.

`StepProfile` has no `use_tracking_edits` or `reuse_tracking_final` flags. A resolved
mask requirement records the original artifact identity, preferred saved variants
and optional acceptance step. Edited-mask selection retains the original tracking
identity in analysis/provenance, including accepted historical aliases and existing
missing-file behavior. Editing functionality itself is unchanged and awaits its
separate redesign.

`fisch.workflows.runtime.steps.api` exposes `StepSpec`, `item_runner_for()` and
`require_automatic_specs()`. Executable bindings are in the explicit numerical
entry point `runtime.steps.registry`. `StepSpec` carries the configured run for
execution-only policy. Scoped execution is private to the public runner adapter;
it honors scopes, checkpoints, reusable results and compacted-series restrictions.
Legacy-final reuse eligibility is shared with preflight through
`integrity.inputs.can_reuse_legacy_final()`, using `legacy.api` recognition. Runtime
acts on that finding; integrity does not execute or skip work itself.

The former `workflows/definitions/` modules are removed. Consumers import their
owning APIs directly, without old-path compatibility exports.

## Input selection API

`fisch.input_selection` is the public boundary shared by GUI, CLI and integrity.
It replaces `workflows/experiments/discovery.py` and
`workflows/experiments/exclusion.py`; experiment model/persistence belong to
`fisch.run_data.api`.

- `collect_supported_files(root)` finds supported raw inputs and applies ignore
  rules before metadata reads. `include_ignored=True` is reserved for browser and
  Reset inventories, not analysis input selection.
- `load_ignored_paths(root)` returns absolute normalized literal paths loaded from
  `.pipeline/ignore.txt`; `is_ignored(path, rules)` tests a loaded set.
- `filter_ignored(root, paths, states=...)` applies the same rules to explicit
  input lists. Pass already discovered states to avoid repeating state scans.
- `set_ignored(root, paths, ignored)` updates run-relative rules atomically under
  the writer guard. File/folder paths can be relative or absolute inside the run.
  Restoring part of an ignored parent is unsupported; restore the parent instead.
- `ensure_ignore_file(root)` initializes an empty list at explicit canonical
  Save or pipeline start; all discovery/read APIs remain read-only.
- `set_excluded`, `selected_experiments`, `active_states`, and `active_raw_files`
  retain portable converted-experiment inclusion behavior. Saved-state discovery
  always returns excluded experiments, and ignore rules never hide their origins.

GUI selection coordinates both explicit write APIs, then rediscovers and inspects.
CLI users edit the literal relative-path file manually and retry. There is no
interactive prompt or gitignore pattern engine. Run-level ignore rules travel
with the whole run; converted exclusion flags travel with each acquisition.
Browser painting and selection use worker-prepared inventories rather than scans.
Reset inventories ignored originals too and protects ignored presentation assets
from generated-file deletion, even when their filenames resemble FIScH outputs.

## Run-data API

`fisch.run_data.api` is the public boundary for saved run/series representation:

- `ExperimentState` and recorded `PipelineMetadata`, `RunMetadata`, `StepMetadata`
  and `ChannelStepMeta` have the existing fields and persisted representation.
- `discover_saved_states`, `load_experiment_state`, `save_experiment_state`,
  `serialize_experiment_state` and `deserialize_experiment_state` own ordinary
  state persistence. Discovery includes excluded series. Loading translates
  supported historical representations in memory through `legacy.api` and
  never rewrites them.
- `resolve_run_root` / `is_run_root`, saved-image lookup (`image_for`,
  `first_image`), `read_metadata` / `inspect_header`, portable revision references
  and geometry identity expose shared data facts without processing them.
- `analysis_membership` constructs one canonical membership representation from
  contributors already selected by the operation. Input selection owns active
  filtering; integrity/analysis callers supply the same active states as before.
- `run_data.layout` is the public storage-layout contract: run/acquisition/state,
  tuning/cache, report and backup paths, reserved directory constants and explicit
  metadata-directory creation. Stored names/layouts and platform hiding behavior
  are unchanged. Shared current names still live in `environment/naming.py`.

The run-data API imports no workflows, numerical tasks, GUI, integrity, input
selection, file management or rebuild operations. Its internal modules use direct
sibling imports. Ordinary persistence belongs with its data model; recoverable
transformation of existing results belongs to file management. There is no new
manager class or persisted inventory format.

Temporary `execution_scope` and `acquisition_directory` fields remain on the
state during this refactor and remain absent from its serialized JSON. Workflow
preparation assembles fresh/saved work. File management groups original
acquisitions and publishes accepted geometry refreshes. Processing composes
step-specific result provenance and prepares tuner fallbacks. Completion owns
accepted-checkpoint evaluation. These operations are not exported by run data.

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

`fisch.rebuild.api.inspect_preflight()` combines artifact inspection with
`preview_rebuild()` for existing pipeline and maintenance reviews. Only its
`PreflightReport` adds `rebuild_outputs`; `ArtifactReport` has no executable output
plan. `apply_decision()` creates response settings, while workflow guards enforce
structure, inclusion and space constraints at their established operation points.

Data-only step contracts are exposed by `steps.api`. Runtime
`workflows/runtime/steps/registry.py` binds those contracts to numerical runners.
Importing the integrity API uses lightweight `tasks.api` input helpers without
loading numerical implementations or runner registration.
Portable membership/condition rules live in run data; accepted checkpoint
evaluation lives in integrity Completion; registration preset resolution lives in `settings/registration.py`.
These are single implementations shared with processing and maintenance.

## Experiment and artifact inspection

- `file_management/acquisitions.py`: group an original acquisition and its series.
  Conversion calls this lightweight public operation; it preserves raw names and
  the existing rollback behavior.
- `workflows/planning/preparation.py`: assemble saved/fresh series according to
  conversion and overwrite choices.
- `integrity/inputs/requirements.py:needs_conversion`: report conversion coverage.
  `channel_labels.imported_channel_names` reads the existing imported names by
  source index. GUI startup uses those APIs without owning either rule.
- `run_data/roots.py`: resolve the selected folder or its nearest established run,
  preserving fresh/mixed portable selection behavior.

- `integrity/structure/compatibility.py`: `inspect_run_compatibility()` inventories format/layout
  problems; `workflows.planning.require_current_run()` enforces the read-only boundary before migration.
- `integrity/artifacts/check.py`: `inspect_run()` compares recorded input revisions with
  current files, propagates conflicts and returns an `ArtifactReport`, without selecting execution or predicting rebuild outputs.
- `integrity/structure/locations.py`: `inspect_locations()` checks portable state/settings
  references and streams identity/tag columns from existing masters. It does not
  classify location differences as scientific provenance conflicts. Missing
  masters do not imply an update is needed.
- `rebuild/decisions.py`: `apply_decision()` resolves explicit pre-run choices into
  a settings copy without modifying artifacts.
- `integrity/artifacts/impact.py`: shared dependency impact and source classification; rebuild response settings remain in the rebuild domain.
- `integrity/artifacts/models.py`: artifact records and inspection reports. Structure and Inputs own their report models; the rebuild domain owns the rebuild preview subtype.
- `integrity/space/check.py`: read-only storage reports and raw/final-array output estimates. Workflow planning enforces the result before writes.
- `workflows/planning/space.py`: count pending enabled outputs before pipeline execution.
- `run_data/artifacts.py`: read metadata, recognize compatible format provenance,
  record producer versions and construct portable revision references.
  `tasks/common/artifact_results.py:revision_payload` composes a producing step's
  actual inputs/settings and publishes through the same shared data helpers.
- `run_data/paths.py`: locate saved current/compacted images. Configured tuner
  input/fallback preparation belongs to `tasks/common/preview.py`; execution's
  `resolve_inputs()` remains strict. Preview fallback never relinks provenance.
- `run_data/geometry.py`: independent-mask identities and recorded geometry.
  `file_management/geometry.py` refreshes explicitly accepted metadata without
  changing drawing pixels, preserving the existing geometry-mismatch safeguards.
  This is a lightweight public operation module, available during task startup.
- `integrity/completion/checkpoints.py`: one shared evaluator for accepted image
  checkpoints, reused by execution, integrity and processing-budget calculations.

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

Cross-domain callers use `fisch.file_management.api` for file plans and operations,
and `fisch.rebuild.api` for reconstruction plans, pre-run choices and reviewed
coordination. Historical
adoption plans use `fisch.legacy.api.plan_migration`. GUI/CLI presentation remains
outside these domains. File-only actions do not launch processing.

| Owner | Responsibility |
| --- | --- |
| `file_management/api.py` | Public eligibility, plan and application operations for locations, compaction, reset and retained history. |
| `file_management/relocation.py`, `naming.py` | Plan and apply moves/reference updates and reserved-name adoption; legacy supplies historical interpretation and accepted payload transformations. |
| `file_management/compaction.py` | Select retained/removed files, coordinate conflict review and optional rebuild callback, confirm the plan, recheck fingerprints/space and publish with rollback. |
| `file_management/reset.py` | Validate originals, plan removals and execute under the same writer lock with existing partial-failure guidance. |
| `fisch/rebuild/` | Numerical reconstruction scope/settings, reviewed sequencing, output/dependency verification and master regeneration. File management provides the transactional publication/cleanup. |
| `workflows/planning/` | Configured step dependencies, pipeline-specific guards, mixed-compacted execution scopes and processing storage budgets. |

`file_management/models.py` owns `PortablePlan`, `CompactionPlan`,
`CompactionSelection` and `ResetPlan`; they are executor input contracts shared
with planners. `history.py` owns `Snapshot` and inventories/restores/deletes
explicitly selected history. `snapshots.py` retains coherent experiment/state
copies. `run_history.py` retains/restores complete run folders, excluding retained
history from recursive copies. `transactions.py` remains the single rollback
implementation.

Rebuild orchestration supplies the files to keep and the settings to enable.
`finalize_rebuild()` keeps its transaction open while the rebuild manager verifies
integrity, so a failed dependency check still restores the previous state,
settings and superseded files. `protect_files()` likewise supports transactional
master-table publication. Both are used inside the workflow's existing writer
lock. Numerical tasks and table aggregation remain their existing implementations.

`fisch.rebuild.api.inspect_rebuild()` composes existing artifact, completion and
availability findings. `plan_rebuild()` accepts that report to avoid rediscovery,
combines stale results with missing intermediates, expands prerequisites once and
includes master-table work. Missing raw tracking does not invalidate a verified
historical final. `apply(plan, run)` validates the reviewed plan, coordinates existing
backed-up file operations and invokes the normal numerical pipeline through `run`.
A master-only plan does not invoke numerical processing. `prepare_run()` coordinates
legacy preparation for accepted pre-run reconstruction; inspection itself never
moves files. Callers import the rebuild API directly; old workflow forwarding
modules have been removed. Full reconstruction
still applies to migrated/compacted series when required. `compact_run()` coordinates review/rebuild/confirmation
in file management, then calls `apply_compaction()` with the accepted plan.
The optional numerical rebuild is still supplied by the caller; no new numerical executor is introduced.

`settings.loader.run_config()` is the single saved-settings/fallback loader shared
by planning and presentation. Compatibility and free-space enforcement have a
single implementation in `file_management/guards.py`. Its lightweight public
guards are also re-exported through the existing workflow planning package:
processing tasks must be able to import them while the numerical registry loads.
File-action planning and execution share `file_management.api`; rebuild callers use
`fisch.rebuild.api` directly. There are no adapters at the old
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
is grouped into pipeline dependency/preparation planning and runtime execution,
alongside run data, integrity, input selection, legacy, rebuild and file management. See the [workflow responsibility map](workflow_architecture.md)
for module locations; `fisch.file_management.api` executes file actions and
`fisch.rebuild.api` coordinates reviewed numerical reconstruction.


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

## Tracking, repair and resource ownership

`track` produces artifact `tracking` (`proc_masks_track.tif`). Independent
`repair_track` consumes only genuine raw tracking and produces `tracking_repaired`
(`proc_track_repaired.tif`). `RepairTrackSettings` owns its scientific parameters;
`TrackSettings` has no repair fields. Accepted edits use `tracking_edited` and do
not replace the raw tracking entry. Analysis maps all tracked variants to the
existing `tracking` object name to preserve table and motion semantics.

`fisch.legacy.tracking` translates old settings before validation and classifies
recorded historical computation. `legacy.artifacts` provides an effective state
view; historical embedded events are not rewritten. File management owns the
backed-up, transactional rename. The new Repair execution alone creates a new
Repair timestamp, revision and raw dependency. Missing raw intermediates are
attention findings, not format incompatibility. Unknown old repair provenance is
not evidence of an unrepaired mask.

`integrity.inputs.availability` checks required execution separately from artifact
freshness, per experiment and selected channel. It permits saved results or valid
planned producers, complete-result reuse and verified legacy final reuse. Its GUI
consumer uses revision-keyed header facts, without reading pixel arrays. The CLI
runs the same rules before execution. Compacted compatible analysis resolves its
retained image/mask roles; processing and editing require an explicit rebuild.

`workflows.runtime.resources` owns persistent spawned scientific processes and
resource admission shared by batch, conveyor and interactive execution. Up to
three Segmentation processes share exclusive GPU-family ownership with one
Tracking process. CPU Repair runs independently, up to five workers, bounded by
CPU allocation and a conservative mask-volume/RAM estimate. Interactive drawing
joins bounded asynchronous computation futures rather than blocking on one
experiment's Repair. Model processes are released when switching GPU families.
Confirmed typed CUDA OOM is classified in the child before exception serialization;
the parent drains outstanding work, preserves successes and retries unfinished
Segmentation at 3→2→1. Reduced capacity lasts for the run. CPU memory errors,
scientific failures and broken pools propagate without GPU downgrade guesses.

`fisch.rebuild.api.plan_tracking_intermediates` reviews targeted raw-track
reconstruction without forcing Repair or analysis. Execution relocates verified
historical finals only for the reviewed experiments actually producing Tracking;
an analysis-only plan leaves their roles untouched. Host-memory admission also
bounds Segmentation workers using source volume and currently available RAM.
This estimate reduces concurrency; it cannot guarantee a single task will fit.

`workflows.planning.scope.scope_compacted_processing` binds temporary analysis-only
execution scopes for compacted peers in mixed runs. Batch, conveyor, interactive
execution and GUI preflight share this planning boundary. Global processing
overwrite therefore affects editable experiments without altering compacted ones;
required analysis roles remain strict and are never substituted silently.


## Historical application data

`fisch.legacy.api` owns recognition and read-only translation of supported FITS
names, pre-4 checkpoints, old settings/state/channel fields, producer aliases and
table metadata keys. Translations return copies. Settings loaders and GUI adapters
share that API before validating current models. Historical roles are interpreted
before integrity evaluates consistency and availability.

`legacy.api.plan_migration()` reviews adoption using the shared relocation
planner exposed by `file_management.api`, without importing workflow planning. `prepare_migration_state`, `migrate_payload` and `accepted_inputs` prepare
accepted changes in memory; file management owns backup, publication and rollback.
Rebuild coordinates numerical reconstruction when needed. Neither ordinary loading
nor the legacy API writes to experiments. Cached header inspection belongs to `run_data/headers.py`, independent of
historical compatibility.

See [the consolidation record](../legacy_domain_consolidation_plan.md) for the API,
removed import paths, coverage and validation. ScopeIO format readers, startup
upgrades and disposable component caches retain their own compatibility rules.


## Incremental inspection and GUI scheduling

Physical fingerprints and inventories belong to `run_data.api`; they contain no
scientific validity or selection policy. Existing input-selection/state discovery
functions accept a supplied inventory. Header/schema caches share the fingerprint
contract and return isolated metadata values; no pixels or persistent cache are
stored. Read-only integrity composes these facts and retains scientific decisions.

`integrity.api.InspectionSession` owns one process-local static inspection lifetime.
`refresh(config, paths=None, force=False)` returns `InspectionSnapshot(inventory,
report)`. Unchanged inputs reuse findings; changed experiments and recorded
consumers reuse the existing scientific checkers. Unrelated files only update
inventory facts. Shared master and availability findings are recomposed when
needed; settings changes conservatively refresh findings using cached file facts.
Full/static and pre-run modes remain separate, and CLI preflight still performs
fresh authoritative validation. The appended `RunIntegrityReport.inventory` field
records a physical inventory or its unavailable reason; omitted checks stay None.

`gui/main_window/inspection.py` creates presentation snapshots from these APIs.
`InspectionController` batches background work using the existing shared file-task
worker; it owns Qt scheduling and generation rejection, not integrity rules.
Internal workflow completion hints traverse the existing process message pipe;
file actions/draft changes invalidate the GUI inspection. During processing hints
are collected; final reconciliation also covers unpublished notifications after
failure/cancellation. Cached status/readiness drives ordinary control updates.

The browser emits filtered filesystem hints without interpreting integrity. Sync
beside Full Report requests full inventory reconciliation in the background; no
periodic full-run scan is installed. There is one worker and at most one newer
request. Queued scopes accumulate, full reconciliation dominates narrower hints,
old-run results are discarded, and failures retain previous findings with an
explicit refresh-needed indication. The implementation and validation record is
[Incremental integrity and GUI Sync](../incremental_integrity_and_gui_sync_plan.md).
