# Domain boundaries and the next refactors

Original architecture review: 2026-12-03. The implementation continuations below
record separately authorised extractions; the original proposal sections are
retained as historical context.

This review uses the current working tree, including the concurrent
`input_selection/` work. Its plan currently records implementation and validation;
its source changes are still uncommitted at the time of this review. That work is
treated as an existing boundary, not something to redesign here. No other agent's
source or documentation has been edited for this review.

## Shared step definitions and runtime separation (2026-12-14–15) — implemented

Agreed boundary: `steps.api` owns runner-free processing descriptions and settings
contracts. Workflow planning resolves the configured chain; `tasks.api` resolves
saved processing inputs; runtime owns executable bindings and execution gates.

- [x] Establish baseline: 57 focused tests passed before edits.
- [x] Extract `StepProfile`, `StepDefinition` and the single authoritative catalogue
  into `steps/`, exposing a lightweight public API.
- [x] Move runner bindings, `StepSpec` and execution helpers into runtime; keep
  `item_runner_for()` public and scoped execution private to its implementation.
- [x] Split configured-chain resolution from saved-input resolution and remove
  eager numerical imports from `tasks/__init__.py`.
- [x] Replace `use_tracking_edits` with explicit preferred-artifact and acceptance
  requirements; preserve source identity, accepted legacy aliases and missing-file
  behavior. Editing itself is deferred to its own redesign.
- [x] Remove `reuse_tracking_final` from shared descriptions; use one integrity
  eligibility assessment in preflight and runtime, with configuration held by runtime.
- [x] Validate imports, execution, input selection, previews and changed-code types.
- [x] Update architecture documentation and complete the implementation record.

Unrelated incoming change: relocation of `docs/scope_io_rename_plan.md` into
`docs/dev/Done/` was already present and is left untouched.

Implementation notes: runtime retains the configured run on `StepSpec` so legacy
reuse can be evaluated without putting execution policy on `StepProfile`. Existing
unedited/edited result identities and tracking overwrite rules are preserved.

### Step-domain implementation journal

- Removed the old `workflows/definitions/` source package after updating all
  callers directly. `steps.api` owns descriptions; `workflows.planning.api` owns
  configured dependency selection; `tasks.api` owns saved-input resolution;
  `workflows.runtime.steps.api` owns runtime specifications and runner adaptation.
  The explicit numerical binding entry point is `runtime.steps.registry`.
- Settings, file previews and rebuild planning now use `DEFINITIONS` instead of
  importing numerical runners to read metadata. Automatic/interactive identity
  belongs to `StepDefinition`; concurrency and execution pools belong to `StepSpec`.
- `ArtifactRequirement` records the selected source identity, preferred variants
  and optional acceptance step. Existing accepted edits, raw-mask exclusion and
  missing-preferred-file behavior are retained. The editing feature is not redesigned.
- Found an import cycle after moving dependency resolution into planning: the
  package initializer eagerly loaded integrity-dependent guards. Removed those
  eager exports and updated callers to their focused owning modules. Guards that
  already belong to file management are now imported from that owner directly.
- Kept source-configured default image dependencies in catalogue construction to
  preserve existing behavior. Per-run enabled-stage resolution is in planning.
  Separating the default declarations further is a potential later refinement,
  not an unresolved blocker for this extraction.
- Runtime's `StepSpec.workflow_config` carries the run configuration outside shared
  step descriptions. Both preflight and runtime use
  `integrity.inputs.can_reuse_legacy_final()`; runtime also supplies the validated
  Tracking overwrite value. Integrity remains informative, and runtime skips work.
- Updated the missing-producer test fixture to remove a definition from the
  authoritative catalogue instead of removing an executable runner binding.

Validation completed:

- Before edits: **57 focused tests passed**.
- Focused contracts, execution, integrity, maintenance and rebuild suite:
  **146 passed**, including **14 new boundary/selection/runtime tests**.
- Separate GUI settings, previews, editing launch, rebuilding and conversion
  navigation group: **76 passed**; 14 upstream Torch deprecation warnings.
- Additional processing, legacy, input selection, run data, pipeline and artifact
  group: **306 passed, 12 failed**. All 12 failures reproduced against checkpoint
  `84032d3` in a temporary source snapshot: pipeline fixtures contain empty TIFF
  files rejected by existing header inspection. Baseline `test_pipeline.py`:
  **12 passed, 12 failed** with the same failing cases. No fixture-policy change here.
- Read-only differential comparison of the original and new mask resolver across
  **8,192 combinations** matched selected identities, paths and exception messages.
- Fresh-process imports passed with runtime bindings, processing, rebuild and
  planning initialized first. `steps.api` and `tasks.api` load no numerical runners,
  GUI, integrity or workflow modules; integrity loads no numerical implementations.
- Pylance diagnostics were unavailable. Pyright over **66 changed source files**:
  **0 errors, 0 warnings**. New regression tests are clean. The **36 modified existing
  test files** retain exactly the same **85 diagnostics** as the checkpoint under
  identical import-path configuration; no added diagnostic messages.
- Whitespace checks and the architecture-guide updates are complete. No version
  bump or new commit was made during this implementation.

## Run-data extraction (2026-12-04) — implemented

The owner has authorised the extraction and the function-level split of mixed
modules. Preserve all earlier uncommitted changes and current behaviour.

| Responsibility | Destination |
| --- | --- |
| Experiment state, JSON representation/persistence, run roots and recorded provenance | `run_data`, through a public `api.py` |
| Saved artifact metadata/header facts, portable references, geometry identity and storage layout | Run data |
| Assembly according to conversion/overwrite choices | Workflow preparation |
| Moving original acquisitions and refreshing accepted geometry metadata | File management |
| Step-aware revision payloads and tuner preview input selection | Processing support |
| Accepted-checkpoint evaluation | Completion |
| Imported channel names and conversion-coverage findings | Channel labels and Inputs integrity respectively |

Implementation gates:

- [x] Save the dirty baseline and validate existing persistence/integrity/file tests.
- [x] Extract the data foundation and expose the existing useful operations/types.
- [x] Split the mixed helpers into their owners, updating consumers directly.
- [x] Verify ordinary data imports do not load workflows, tasks, integrity, input
  selection, file management or GUI; preserve legacy translation on load.
- [x] Validate portable layouts, unchanged serialized state, exclusions, mutation
  boundaries, processing publication, checkpoint decisions and GUI integrations.
- [x] Run changed-code diagnostics, review dependencies and update this record.

No numerical algorithms, stored schemas, artifact names or selection/rebuild
policies are being redesigned. Temporary execution fields remain unchanged.
Step-definition ownership and general writer-lock consolidation are follow-up work.

### Run-data implementation journal

- Saved the full dirty source/test/doc baseline before moving code. The baseline
  persistence/integrity/legacy/input-selection/file-operation group: **150 passed**.
- The same group passes **150 tests after extraction**. Three new API regressions
  pass: fresh-process import isolation, read-only empty discovery/root lookup,
  and byte-preserving historical state loading with excluded-state inventory and
  non-persisted runtime context.
- `run_data.api` exposes state discovery/load/save/serialization, root recognition,
  recorded metadata types, artifact/header reading, references, geometry identity
  and membership representation. `run_data.layout` is the explicit storage-layout
  helper/constant surface used by persistence and file operations.
- Both membership consumers already supply active states via input selection.
  The shared builder now consumes those contributors directly, avoiding a reverse
  run-data dependency on selection and retaining one membership implementation.
- Removed the old workflow experiments/artifacts/metadata packages and the
  environment path module without forwarding adapters. Their mixed operations
  moved to the owners in the table above. Step definitions are not being extracted
  in this task.
- Initial metadata imports accidentally pointed at their own package facade;
  fixed them to import their sibling model modules directly. Import-order checks
  also caught Conversion importing the heavyweight file facade while it was
  initializing. It now uses the lightweight public acquisition-operation module.
  Geometry publication likewise has a lightweight public file-operation module.
- Cold run-data, inspection-first, task-first and file-operation-first imports pass.
  Ordinary run-data import loads no workflow/task/GUI/integrity/selection/file/
  rebuild modules. Initial changed-source Pyright: **0 errors, 0 warnings**.
- Temporary execution fields, legacy translation and persisted schemas stay
  unchanged. Processing/geometry/worker/rebuild regressions: **163 passed**.
  GUI file-management/rebuild/reset/previews/results/status: **61 passed**;
  conversion/navigation/labels/input-selection/browser: **50 passed, 1 baseline
  deselected**. The pre-existing browser master-status assertion is unchanged.
- Added fresh-process operation import-order regressions alongside the three
  initial data API checks: **6 new tests pass**. State/model persistence tests
  now live under `tests/run_data`; source-discovery tests follow input selection,
  and assembly tests remain under workflows.
- Removed the redundant `IMAGE_OUTPUTS` workflow re-export imports from legacy,
  relocation, pipeline and checkpoint evaluation; each reads the same existing
  constant directly. Legacy source no longer imports workflows.
- Final source and new-regression Pyright: **0 errors, 0 warnings**. Edited
  existing tests retain their **246 baseline diagnostics**, with no new messages;
  the comparison accounts for tests moved to their new owners. Pylance tooling
  is unavailable in this environment.
- Comparing the 50 moved functions/classes confirms unchanged execution bodies,
  excluding import relocation, documentation/type annotations and the membership
  filter now supplied upstream. State models, schemas and all mutation ordering
  are retained.
- Broad suite outside `tests/gui`: **794 passed, 14 failed, 1 deselected**. Its
  failures are the same previously confirmed baseline cases: empty-TIFF fixtures,
  old producer-error wording and an unavailable writable Cellpose log location.
  All 14 reproduce against this extraction's saved pre-move snapshot; no new
  broad-suite failure was found.
- Full collection initially exposed an older test importing `environment.paths`
  through the package instead of the full module path, and a duplicate `test_api`
  basename. Updated the layout import and gave the new API test its descriptive
  name; no compatibility shim or pytest configuration change was needed.
- The current API is `run_data.api`; `run_data.layout` is its public layout
  companion. Acquisition and geometry publication are lightweight public file
  operation modules, avoiding eager facade/task registration during startup.
  Definitions, runtime-context redesign and generic lock consolidation remain
  follow-up work. Existing dirty changes are preserved; nothing is committed.

## File-operation planning continuation (2026-12-04)

Implemented the first obvious extraction under the refined rule: **domain-specific
plans belong to their domain; workflows owns pipeline orchestration and runtime**.
The original review below is a historical proposal snapshot; its suggestion to
retain all file-operation planning inside workflows is superseded.

- Compaction eligibility/planning/review, reset planning/application coordination,
  location-update planning and reserved-name move planning now live beside their
  executors in `fisch.file_management`.
- `fisch.file_management.api` exposes the existing operations. GUI/CLI, legacy,
  rebuild and tests import their new owners directly; no forwarding modules remain
  at the five removed workflow paths (`api`, `compaction`, `reset`, `relocation`,
  `naming`). Legacy migration now uses the file-management relocation planner.
- Compaction still uses the caller's optional rebuild callback and the same
  preflight preview. That review-only dependency is loaded when the operation is
  called, keeping basic file API imports independent of rebuild initialization.
- Pipeline guards, processing budgets and compacted-series execution scopes remain
  in `workflows/planning`. Shared data/step contracts and the run lock are unchanged
  in this slice and remain explicit follow-up work.
- Existing locks, reviewed scopes, fingerprints, backups, rollback, reset guidance
  and report/callback order are preserved. No persisted formats or processing
  policies have changed.

See the [file-management progress record](file_management_restructure_plan.md)
for current validation and remaining boundaries.

## 1. Main finding and recommended starting point

`workflows/` currently contains two different categories of code:

1. Actual workflows: planning a run, coordinating maintenance, scheduling work,
   joining interactive outcomes, handling failures and reporting execution.
2. The shared representation of FIScH data: experiments, artifact paths,
   provenance, metadata, identities and storage conventions.

The second category is the strongest candidate for a separate **run-data domain**.
It is used by processing, integrity, maintenance and presentation; it is not owned
by workflow orchestration. Moving this responsibility would give several existing
folders one understandable umbrella, rather than creating a new domain for each
small module.

**Recommended first extraction:** establish `fisch.run_data` with experiment
state, its provenance models and ordinary state persistence. Leave workflow
assembly and raw acquisition movement behind with their appropriate owners.
Bring shared artifact representation into the same umbrella in a subsequent
slice, after separating its embedded execution and mutation policies.

There is also a smaller, useful prerequisite: give the shared writer lock a
lightweight home outside `channel_labels`. This can be its own reviewable change;
it should not expand into a generic storage framework.

Names below describe responsibilities. Suggested package/API names are proposals,
not an instruction to create every listed file or a complete new package tree.

## 2. Current map: what already has an owner

The source inventory found 70 Python files under `workflows/`, approximately
5,400 lines. Size alone is not the problem: much of `runtime/` legitimately
coordinates execution. The stronger evidence is how many other domains depend on
the non-orchestration packages. A static scan found 54 source modules outside
`workflows/` importing `experiments`, 41 importing `artifacts`, and 27 importing
`definitions`. These are direct imports, including function-local imports, not a
complete runtime dependency graph; counts are a snapshot of a changing checkout.

| Current area | Actual responsibility | Assessment |
| --- | --- | --- |
| `integrity/` | Read-only structure, inputs, artifacts, completion and space findings | Established domain. Preserve its boundary. |
| `input_selection/` | Raw discovery/ignore rules and converted-experiment inclusion | New domain being handled separately. Respect it. |
| `file_management/` | Reviewed file transformations, retained history, publication and recovery | Established execution domain; some shared safety support still lives elsewhere. |
| `channel_labels/` | Inspect and apply coherent label changes across saved documents/artifacts | Coherent domain, with generic lock/write helpers mixed into its implementation. |
| `settings/` | Typed processing settings, TOML loading/persistence, registration presets | Sensible owner; workflow response policy and some protocol handling are elsewhere. |
| `tasks/` | FIScH processing adapters around numerical libraries, plus sessions and artifact publication | A real processing domain, but its boundary and lightweight API need attention. |
| `interaction/` | Headless image/mask sessions, plane stores, crop and preview support | Shared interactive-tool support, not workflow message transport. |
| `gui/` | Qt presentation, workers and user interaction | Mostly a presentation owner, with some substantial headless editing/settings logic inside. |
| `environment/` | Storage names/layout, process logging, platform hiding, step identities/order and numerical constants | Several owners hidden behind a broad name. Split by responsibility when consumers move. |
| `workflows/experiments/` | Durable state and persistence, but also run assembly, acquisition movement and conversion queries | Mixed; the package should not move as a unit. |
| `workflows/artifacts/` + `metadata/` | Shared artifact representation and provenance, mixed with publication/preview/completion policies | Strong run-data candidate, with function-level separation first. |
| `workflows/definitions/` | Step contracts, configured inputs, runner bindings and an execution wrapper | Some legitimate workflow definitions; data contracts and executable registration need a sharper split. |
| `workflows/planning/` | Response settings, file/numerical plans and maintenance sequences | Deliberate current holding area, agreed in the file-management refactor. |
| `workflows/runtime/` | Batch/conveyor/interactive engines, coordination, progress and outcomes | Mostly belongs in workflows. Extract specific domain rules, not the engines wholesale. |
| `pipeline.py` | Application entry point joining all these concerns | An appropriate orchestration owner; it can delegate more after lower domains have useful APIs. |
| `cli/`, `external_tools/` | Command adapters and external application integration | No strong reason for a domain extraction found in this review. |

The numerical submodules remain independent providers. This review concerns
FIScH's integration and data contracts, not moving numerical implementations out
of ScopeIO, StackAlign, BioImageQuant, TrackLink or the other contained libraries.

## 3. Candidate A: run data, experiments and artifact provenance

**Priority: first substantial extraction. Confidence: high for the responsibility;
the exact package name and public operation set need owner review.**

### Responsibility

Describe a saved run/acquisition/series and its artifacts: identities, portable
references, persisted state, recorded processing metadata and storage layout.
Ordinary save/load operations belong here. Whether data should be processed,
excluded, considered scientifically valid, or repaired belongs to other domains.

This is one umbrella with focused internal areas for experiment state, artifact
records and provenance. It must not become a general container for everything
that takes an `ExperimentState` argument.

### What belongs and what needs separation

| Current code | Proposed owner/action |
| --- | --- |
| `experiments/model.py`, `serialization.py`, state save/load/discovery in `persistence.py` | Run data: the canonical representation and persistence of every saved series. |
| `metadata/pipeline.py`, `run.py`, `step.py` | Run data: recorded provenance values, not live execution reports. Keep one set of serialized models. |
| `experiments/roots.py` and the run/acquisition/state path conventions in `environment/paths.py` | Run data/layout support; preserve recognition of current and legacy layouts. |
| Managed artifact identities/names and their legacy aliases in `environment/constant.py` and `naming.py` | Run-data storage contracts, progressively relocated without changing names on disk. |
| `artifacts/provenance.py` metadata reading, revision references and producer stamps | Shared artifact/provenance support. Keep the low-level record API independent of numerical runners. |
| `artifacts/paths.py:image_for`, `first_image` | Shared discovery of saved artifact representations. Keep raw-input selection distinct. |
| `experiments/assembly.py:assemble_experiment_states` | Workflow planning: it interprets conversion enable/overwrite and combines fresh and saved work. |
| `experiments/acquisitions.py:group_acquisition` | File management: it actually moves an original acquisition and creates metadata directories. Conversion decides when to call it. |
| `ExperimentState.execution_scope`, `acquisition_directory` | Temporary execution/planning context currently carried on the state. Preserve initially; consider a separate execution context only if this removes concrete coupling. |

`metadata/` is not a second run-status system: `RunMetadata` records producer,
version, user and timestamp; `StepMetadata` records parameters/channel history.
Those fit the same run-data umbrella as experiment state. Runtime `RunProgress`
and integrity reports remain different objects with different owners.

### Important exceptions inside artifacts

- `revision_payload()` currently resolves a `StepProfile`'s actual inputs and
  assembles the producing step's metadata. Keep that task-aware composition in
  processing/result publication; have it call the canonical provenance helpers.
  Moving its whole dependency chain into run data would couple the new domain
  back to execution definitions.
- `image_input_for()` implements configured tuner input selection and a visible
  fallback policy. It belongs with processing-preview preparation, while
  `image_for()` is a saved-artifact lookup. Strict execution input resolution
  must not acquire the preview fallback.
- `checkpoint_complete()` is a read-only completion rule used by execution and
  inspection. Consolidate its use under the completion API, or an explicitly
  shared completion rule, rather than treating it as generic storage code.
  Preserve its accepted-checkpoint semantics; do not copy it into both callers.
- `branch_masks.py` contains both geometry comparison and metadata writes.
  Shared geometry identity can live with artifact representation; inspection
  uses it to report mismatches. Accepted refresh/publication belongs to file
  operations or the producing task. A read-looking API must not silently rewrite
  metadata.
- `tables.py:analysis_membership()` currently calls `input_selection.active_states`.
  A foundational data package should not import the high-level selection API
  that itself loads its states. Keep contributor selection outside the data
  foundation and reuse one membership representation/builder. Do not duplicate
  exclusion or measurement-membership rules to avoid the import.

### Public boundary

Start from existing meaningful operations: discover/load/save experiment states,
resolve the run root, read artifact metadata and construct portable references.
Expose their existing state/metadata types through the domain boundary. A small
public layout surface can serve callers that genuinely need a state/cache path;
ordinary callers should not reconstruct storage paths themselves.

Do not introduce a mandatory `RunManager`, repository abstraction, universal
artifact class or new persisted inventory. In-memory inspection snapshots can
continue to be built by their existing callers.

**First slice:** state + provenance models + state persistence. Keep file formats,
identifiers, excluded flags, legacy reading and discovery of excluded states
unchanged. Move assembly/movement separately so the new facade has a coherent
responsibility from its first version.

Related records: [portable acquisitions](Done/portable_experiments_plan.md),
[run metadata layout](Done/run_metadata_layout.md),
[integrity extraction](Done/integrity_restructure_plan.md), and
[input selection](input_selection_plan.md).

## 4. Candidate B: processing contracts and task integration (historical proposal)

The 2026-12-14 continuation above records the agreed implementation, including
the later decision to own shared descriptions in a peer `steps/` domain.

**Priority: after the first run-data slice. Confidence: high for separating
contracts from runners; medium for a physical package move.**

`tasks/` already provides a processing umbrella. Prefer strengthening it over
creating a second parallel `processing/` package with overlapping operations.
There is no need to rename it as part of the next extraction.

The current `definitions/models.py` mixes `StepProfile` and `StepSpec` with
`item_runner_for()` / `_run_scoped()`, which implement scheduled execution and
checkpoint bypass. `contracts.py` is deliberately runner-free, whereas
`registry.py` imports the numerical task adapters. These differences matter more
than whether every file sits outside `workflows/`.

| Capability | Recommended boundary |
| --- | --- |
| Step input/output identities and parameter contracts | One lightweight contract surface, usable by integrity/settings without importing runners. Existing `DEFINITIONS` is a useful starting point. |
| Configured chain resolution and disabled-stage bypass | Workflow definition/planning policy. It is legitimate for this to remain in workflows. |
| Runner bindings and CPU/GPU/concurrency requirements | Runtime execution integration; do not export eagerly from the lightweight contract surface. |
| `_run_scoped()` and automatic-runner adaptation | Runtime, where scheduled scope and accepted checkpoints are enforced. |
| Actual processing adapters and result publication | Existing tasks, calling run-data/provenance and write-safety APIs. |

An immediate coupling example is `gui/settings/adapter.py`: it imports executable
`REGISTRY` for schema/default handling even though the runner-free definitions
already expose parameter validation. Review those uses against `DEFINITIONS` so
editing settings need not initialize numerical backends.

`tasks/__init__.py` also eagerly imports all the task adapters. A new light
contract module placed underneath that package would still execute its initializer
first. Resolve that import boundary before promising that moving a model to
`tasks/` makes it lightweight. Do not solve this with copied schemas or a second
registry.

Suggested API direction: a lightweight definition/type API and the existing task
operations as the executable API. An explicit runner-binding entry point is
reasonable; an additional generic processing manager is unnecessary.

## 5. Candidate C: shared file safety under file management

**Priority: useful small prerequisite. Confidence: high.**

The run-wide lock lives in `channel_labels/lock.py`, but is used by maintenance,
input selection, GUI/CLI pipeline hosts and rebuild/reset orchestration. Its
responsibility is shared writer exclusion, not channel renaming.

Likewise, file management imports `channel_labels.persistence.atomic_bytes` and
`atomic_table`. The latter combines atomic table replacement with label-specific
metadata transformation. State/settings/task table writers have their own
publication paths with somewhat different guarantees.

Recommended ownership is **shared write-safety support within file management**,
accessible through a lightweight public module. Keep one writer-lock
implementation and one lock path. Preserve the existing transaction API and lock
scope; callers currently acquire locks at different operation boundaries.

Separate the generic atomic replacement mechanism from channel renaming's
payload transformation. Do not blindly merge every writer: state persistence
currently flushes/fsyncs; a new table write and a rewrite preserving existing
schema metadata are different operations; some callers provide a larger rollback
transaction. Those guarantees must be inventoried before consolidation.

The current channel-label package initializer imports apply/discovery and their
dependencies, so importing its lock can load much more than a lock. Existing
function-local imports already document this problem. A heavyweight
`file_management.api` import would reproduce it: the shared safety API must be
importable without loading maintenance operations or numerical registration.

Keep `channel_labels` as the owner of coherent label renaming and its transformation
rules. This proposal removes generic safety support from that domain; it does not
move the label feature or make all domain writes go through a universal executor.

Related record: [file-management extraction](file_management_restructure_plan.md).

## 6. Candidate D: headless annotation and editing sessions

**Priority: later, coordinated with the existing editing plans. Confidence: high
that there is a placement conflict; medium on the final umbrella.**

Related responsibilities currently sit in several places:

- `interaction/`: `FischImageSession`, `BinaryMaskSession`, plane stores and preview
  support, independent of Qt presentation.
- `tasks/reference_mask/session.py` and `tasks/roi_mask/session.py`: editable
  sessions, undo, mask generation and saved artifacts.
- `gui/viewer/tracking/session.py`: `TrackingViewerSession`, track merging and
  deletion, edit application/undo, temporal registration and edited-artifact
  saving. This is substantial editing logic under the GUI directory.
- `tasks/segmentation/local_seg/`: the existing headless prediction backends.
- `runtime/interactive/masks.py`: mask inventory and artifact validation as well
  as workflow request handling.

A possible **annotations** umbrella would own headless REF/ROI/tracking-edit
sessions and their domain operations, reusing the existing plane stores and
prediction providers. Its API could expose the distinct existing session types
and explicit save/load operations. There is no requirement for all mask types to
implement one large interface.

Qt tools would handle controls, display, prompts and worker dispatch. Workflow
code would request input, wait, match outcomes and continue execution. Validation
of a returned mask artifact should call its owner's loader/validator; queue and
request lifecycle remain runtime concerns.

Do not move the whole interactive engine into an annotation domain. Do not confuse
this domain with raw-input selection, or group unrelated code merely because
both use the word “interaction”. Keep inference in its existing backend owner;
temporal editing policy is not a µSAM responsibility.

This is an extraction of current behavior, not permission to implement the pending
independent-edited-mask policy or automatic registration migration. The existing
runtime still contains tracking-edit requests and step handling despite plans to
keep editing standalone. Resolve those behavior decisions in their own work.

Related records: [independent masks and registration](independent_masks_registration_plan.md),
[µSAM integration/cleanup](microsam_tracking_cleanup.md),
[tracking follow-ups](tracking_editor_followups.md), and
[large-stack sessions](large_stack_viewers_plan.md).

## 7. Analysis and measurement identity: strengthen the existing domain

**Priority: follow-up when artifact contracts move, or when merge work starts.**

`tasks/analysis/` already owns extraction, distance profiles, aggregation,
measurement IDs and tracking statistics. Keep that scientific integration
together. A new independent table-checking domain would split artifact integrity
again and repeat the confusion addressed by the integrity refactor.

The current boundary crosses `workflows/artifacts/tables.py`,
`tasks/analysis/identity.py`, `tasks/analysis/aggregate.py`, integrity's table checks
and file-management table refreshes. Distinguish the following responsibilities:

| Responsibility | Owner |
| --- | --- |
| Experiment identity and portable path/storage conventions | Run data. |
| Active/excluded selection | Input selection. |
| Measurement IDs, measurement schemas and aggregation | Analysis, reusing BioImageQuant for numerical work. |
| Canonical artifact membership/revision representation | Shared run-data artifact contract, with contributors supplied by the operation. |
| Whether saved measurements/masters are valid | Integrity. |
| Whether and when to regenerate a master | Workflow orchestration. |
| Recoverable replacement and relocation of existing tables | File management, calling the same table identity/metadata rules. |

Keep these functions single-owned. A lightweight identity/contract API may be
needed by integrity and migration without importing the entire executable task
package or pandas-heavy processing. Do not introduce it merely as another facade
over the same eager imports.

Another concrete hidden write is `AnalysisManager.reference_paths()` /
`roi_paths()`: they enumerate files and also call `refresh_branch()`, which can
rewrite metadata. Make acceptance/publication explicit at an operation boundary
when this area is refactored, preserving today's geometry safeguards.

The [merge-quantification proposal](merge_quantification_plan.md) depends on these
identity/membership boundaries. It remains a separate future feature, not a
reason to add another aggregation implementation during restructuring.

## 8. Settings and environment: route existing responsibilities to owners

### Settings

Keep schema values, TOML parsing, normalization, saved-protocol storage and
registration presets under the settings domain. `RegistrationPlan` describes
resolved registration settings; the word “plan” does not make it maintenance
orchestration.

By contrast, `settings/resolution.py:apply_overwrite_cascade()` interprets the
enabled workflow and changes execution choices. It is a candidate for workflow
planning, using the same dependency rules as the existing decision machinery.
Moving it is separate from changing those rules; the independent analysis
branches must retain their current behavior.

`gui/settings/adapter.py` mixes protocol/default/validation/storage handling with
labels and layouts. If a headless settings API is extracted, move only the
protocol operations. Keep field labels, widgets and `STEP_LAYOUTS` in GUI code.
Do not make settings import a GUI adapter as its public contract.

### Environment

`environment/constant.py` combines step names/order, artifact identities/names,
execution modes, registration option types and background statistics. `paths.py`
combines run/acquisition layout with cache, backup, log/report paths and Windows
hiding side effects. These are concrete responsibilities, not one “environment”
domain.

Distribute them gradually as owners become clear: data layout/names to run data;
workflow order and scheduling choices to workflows; processing-specific options
to the existing settings/task owner; process/platform helpers can remain small
shared support. Preserve the dependency between fixed artifact identities and
configurable stage order. Do not replace `environment/` with a new `core/`,
`common/` or `utils/` dumping ground, and do not move all constants in one commit.

## 9. What should stay in workflows

There is no goal to make workflows contain only one or two files. Its modules
should implement several understandable execution strategies behind a few public
operations.

- Run preparation and response planning: interpreting requested work, overwrite,
  saved findings, prerequisite steps and reviewed maintenance scopes.
- File-operation plans and maintenance sequences, as explicitly agreed in the
  [file-management extraction](file_management_restructure_plan.md). Their current
  placement in `planning/` is deliberate, not an accidental reintroduction of
  file execution into workflows.
- Batch and conveyor execution, worker/pool selection and scheduling.
- Interactive sequencing: publish requests, collect outcomes, contain failures,
  cancel and join prepared work with finalized inputs.
- In-memory progress, execution outcomes and run reporting. A run report describes
  what happened during execution; an integrity report describes saved-data
  findings. They should not become one report hierarchy.
- The application entry point, currently `pipeline.start_pipeline()`, joining
  domains and choosing an execution strategy.

`planning/rebuild.py` is still broad: it defines scope, computes settings, invokes
processing, verifies completion, orchestrates master regeneration and discovers
geometry reviews. After the lower APIs exist, split planning from operation
sequencing into a small number of cohesive modules inside workflows. A
`maintenance/` area within workflows may then be clearer; it is not a reason to
merge file execution back into planning or create a competing top-level manager.

The current public surface is spread across `planning/__init__.py`,
`planning/api.py` and engine package exports. Consolidate purposefully when
dependencies permit. Keep lightweight contracts/guards importable independently;
do not repeat the eager-import cycle documented in the previous extraction.

Some broad imports in `pipeline.py` are expected for an orchestration entry point.
The improvement is that it asks domains to perform meaningful operations, rather
than assembling their private rules. For example, state/scope assembly and
configured image-alias binding currently happen inline and are good delegation
candidates once the processing/run-data boundary is explicit.

## 10. Dependency direction and API rules

The intended foundation is lightweight data and contract APIs. Integrity, input
selection, tasks and file management can consume them. Workflows compose these
domains; GUI/CLI call their public operations and translate user interaction.

This is a responsibility direction, not a claim that today's Python import graph
is already acyclic. In particular:

- Run data must not acquire a dependency on input selection to discover all saved
  states. Excluded and ignored/converted data remain inspectable.
- Integrity must not import numerical runners, GUI, orchestration or write actions.
  Shared provenance does not belong inside integrity merely because a checker
  reads it.
- Task-produced artifact publication should use the canonical record and state
  machinery. File management should not become the owner of every task's result
  semantics just because output is saved to disk.
- Workflow helpers must not import GUI widgets to request a decision. Existing
  callbacks/message contracts already provide a workable pattern.
- Public APIs expose useful operations and their types. Internal helpers can
  import one another directly. A facade that just re-exports every helper does
  not establish a boundary.
- Use a protocol when a real caller needs a narrow capability supplied by
  multiple implementations. Do not add a protocol, manager class or backend
  registry to every folder as part of a move.
- Put exclusive support beside its owner; share real cross-domain rules once,
  through the appropriate contract or operation. Never copy a rule to make an
  import disappear.

## 11. Suggested sequence: small, separately reviewable changes

| Stage | Concrete scope | Completion/review gate |
| --- | --- | --- |
| A — Agree the next boundary | Review run data's first slice and the lightweight safety module; coordinate with the input-selection agent before touching its consumers. | Name the owner, exclusions and handful of public operations. No full-project move. |
| B — Shared writer lock | Give the existing lock one lightweight owner, update callers, preserve its lock path and acquisition/release scope. | Cold imports do not initialize task registration; concurrent-write and cancellation behavior is unchanged. |
| C — Run-data state foundation | Extract state/serialization/persistence and recorded provenance models; separate assembly and acquisition movement by owner. Keep broader artifact/definition cleanup out of this slice. | Save/load/relocation, excluded-state discovery, partial conversion and imported legacy states behave identically; input-selection tests still pass. |
| D — Artifact representation | Add saved artifact metadata/references/layout to the same umbrella. Separate task-aware revision composition, preview fallback, checkpoint evaluation and geometry writes. | Checkers, tasks and maintenance reuse the same metadata/identity rules without introducing reverse imports or silent writes. |
| E — Processing contract/API cleanup | Separate lightweight definitions from executable bindings; remove unnecessary runner imports from settings/inspection. Clarify task publication. | Inspecting data/settings does not import numerical backends; execution still follows configured inputs/order. |
| F — Reassess workflows | Delegate remaining inline rules and divide maintenance planning from sequencing where useful. | A reader can follow a run through public operations without knowing artifact/layout internals. |

Annotation/session extraction and analysis API cleanup are follow-up candidates,
not prerequisites that must all land before this sequence is useful. If a small
write-safety change is not needed to unblock stage C, it can remain independent.

For each implementation, map actual callers first, preserve the current behavior
with focused tests, check Python diagnostics, update the matching architecture
record and stop at that slice's review gate. Preserve state/Parquet/TIFF formats,
relative paths, raw data, retained results, locks and rollback. Validate imports
from a fresh process as well as an already-loaded test session.

Do not combine structural changes with the proposed common-prefix rebuilding,
independent mask migration, merge quantification, cancellation policy or new
downstream fallback semantics. Their existing plans remain the source of those
behavior decisions.

## 12. Decisions still needed before implementation

1. Confirm **run data** as the first substantial domain and choose its package
   name; the recommendation is `run_data`, with focused internal state/artifact/
   provenance areas added only when extracted.
2. Confirm that ordinary state persistence belongs with its data model, while
   destructive/recoverable transformations and write-safety support remain file
   management responsibilities.
3. Agree the first slice's public operation set using existing callers. Decide
   which layout queries genuinely need a public surface; avoid exporting every
   path helper automatically.
4. Decide whether step contracts should ultimately remain under a cleaned-up
   `workflows.definitions` boundary or join processing. Either can work; moving
   executable registration into the shared data foundation cannot.
5. Revisit an annotations umbrella after the standalone-editing behavior and
   current session ownership are reviewed. No naming decision here authorises
   changing which masks quantification uses.

Review method: source inventories, static imports and direct reading of models,
state persistence, artifact/definition helpers, pipeline/planning, interactive
runtime, processing publication, shared file safety, settings and editing
sessions. Existing plans were used to distinguish implemented boundaries from
pending features. **No processing tests or new diagnostics run was needed for
this documentation-only review; historical validation results have not been
claimed as new evidence.**


## Rebuild continuation (2026-12-04)

The agreed rebuild extraction is implemented in `fisch.rebuild`, consuming existing
integrity reports and coordinating existing file operations and numerical engines.
See [the tracking/rebuild implementation record](tracking_repair_rebuild_manager_and_gpu_execution_plan.md).
Earlier ownership descriptions above are the reviewed proposal snapshot; unrelated
domain moves remain deferred.
