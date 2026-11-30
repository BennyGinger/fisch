# Pipeline integrity and workflow restructuring

Status: complete; archived in `Done/` at the user's request on 2026-11-30.
Recorded validation limits remain applicable. This document records the
2026-11-23 discussion and the boundary/API refinements agreed on 2026-11-24.
Implementation was subsequently authorised on 2026-11-24; validation is recorded below.

## Purpose and scope

Make FIScH's responsibilities understandable without changing pipeline behaviour.
Narrow `workflows/` toward orchestration, and establish a top-level
`fisch.integrity` domain with a clear public entry point and small, focused
checkers. Numerical submodules remain outside this restructuring.

The eventual goal is a small number of orchestration files where checking,
planning and execution come together. Supporting modules should have focused
responsibilities and dependencies. Apply that principle incrementally; avoid both
large modules that assemble unrelated responsibilities and one-function-per-file
fragmentation.

The first implementation task is to separate execution planning from inspection.
Subsequent phases extract the five agreed integrity domains, then centralise
inspection coordination and reporting. Each phase should leave a working,
reviewable project; this is not a wholesale rewrite.

The [current workflow architecture](../Guides/workflow_architecture.md) describes
the existing implementation. The structure below is the proposed destination.

## Agreed integrity domains

| Domain | Responsibility | Boundary |
| --- | --- | --- |
| Structure | Supported format versions, folder layout, naming, saved paths, series identifiers and location-derived table fields. | Compatibility and locations share a domain but retain distinct findings and remedies. |
| Inputs | Raw-input suitability and enabled-step requirements, including dimensions and channel consistency. | Reports input problems; does not convert or reorganise acquisitions. |
| Artifacts | Integrity of saved images, masks and tables: parameters, provenance, input revisions, geometry dependencies, downstream invalidation and overwrite impact. | Individual and master tables are artifacts; table-specific checks are internal support, not a separate analysis checker domain. |
| Completion | Requested, completed and pending whole-step or channel-level work, accounting for overwrite. | Owns the existing `run_decision` calculation; does not establish scientific validity or execute work. |
| Space | Available storage against the estimated requirements of the proposed operation. | Reports whether the storage requirement is met; callers enforce whether an operation may proceed. |

Completion and artifact validity answer different questions. Preserve the current
completion semantics during extraction:

- Whole-step completion checks the saved completed-step marker and output
  presence.
- Channel-level completion uses the saved completed-channel information without
  an additional independent output-presence check.
- Overwrite makes all requested items pending. Keep this calculation together
  with completion rather than splitting it into a separate policy abstraction.
- A complete result can still be invalid. Artifact integrity remains responsible
  for provenance and processing-parameter checks.

Location-derived table fields belong to Structure; the same table's measurement
lineage and active-series membership belong to Artifacts. Shared table-reading
support must not be duplicated to implement these different checks.

## Public API and internal organisation

Every checker has one identifiable function or class entry point, explicit inputs
and a structured result. Prefer functions unless a class has a concrete stateful
responsibility. Existing names such as `decide_run()` can remain where they make
the responsibility clearer than a generic `check()`.

An integrity manager coordinates requested checks and assembles a run-wide report.
Individual checkers remain directly callable for focused use. Reports store
findings; they do not run checks, change settings, choose responses or perform
repairs. Workflow callers retain the enforcement of operation restrictions.

Suggested structure; internal filenames and exact signatures are to be settled
when each phase is reviewed:

```text
src/fisch/integrity/
    api.py                  # Public inspection coordinator
    report.py               # Run-wide and step-wise report composition
    structure/
        check.py            # Structure checker entry point
        ...                 # Compatibility/location-specific support
    inputs/
        check.py
        ...
    artifacts/
        check.py
        ...                 # Table, provenance, geometry and impact support
    completion/
        check.py            # Existing run_decision behaviour
        ...
    space/
        check.py
        ...
```

Do not create empty packages or speculative helper modules merely to match this
tree. Each checker may use several focused functions internally.

The manager owns inspection orchestration, not processing orchestration. It must
support staged inspection: some storage estimates are available only after an
execution choice has produced a plan. Existing lightweight inventory versus
authoritative execution checks must retain their different scopes and timing.
An inspection omitted from a focused request must not be reported as passed.

### Run-wide and step-wise reports

Use separate report objects for run-wide and step-wise inspection. A run contains
several series, so identify each step result by both series and step. Prefer a
nested mapping for straightforward lookup:

```text
RunIntegrityReport
    structure
    inputs
    artifacts               # Run-wide artifact findings, including master tables
    space
    steps                   # series -> step -> StepIntegrityReport

StepIntegrityReport
    artifacts               # Integrity of this step's outputs
    completion              # Requested/completed/pending items
```

The five domains do not require five repeated attributes in every report type.
Completion naturally belongs to a series/step; Structure is principally run-wide.
A focused step inspection returns one `StepIntegrityReport`, while run inspection
contains those same results in `steps`. Preserve the existing per-step
`RunDecision` information as the completion result.

Named attributes retain domain-specific reports, for example
`report.steps[series_id]["segment"].completion`. Run-wide artifact summaries derive
from the step findings plus run-owned artifacts such as master tables. Do not
repeat inspections or maintain independently assembled copies of the same findings.
Use the established series identity rather than introducing another identity
scheme just for report keys.

Keep status handling simple:

- An attribute may be `None` when its inspection was not requested.
- If a requested inspection cannot complete, its report retains the reason; do
  not represent that as a successful check or conflate it with an omitted check.
- Preserve distinctions between missing, outdated and incompatible results, and
  existing warning/blocking information for the inspected operation.

Inspection dependencies belong to the manager: an unsupported structure may
limit which later checks can be performed reliably. Display priority belongs to
GUI/CLI presentation. Do not build a generic hierarchy or severity framework;
start with named reports and add a small summary helper only for a concrete need.

### Public boundaries, protocols and orchestration

Cross-domain callers use public APIs exposing a small set of meaningful operations
and report types. Internal helpers remain implementation details. Within a domain,
focused modules may import one another directly; every internal call does not
need another facade.

Public APIs should make dependencies easier to understand as well as concentrate
imports into coherent sections. A large, varied import list in a focused checker
is a reason to inspect its responsibilities. Moving the same imports behind an
`api.py` without changing ownership is insufficient. Broad wiring belongs in the
few orchestration files that connect the domains.

Use protocols where they define capabilities a consumer needs without exposing
the supplying implementation. The orchestrator supplies concrete implementations
and common inspection context. For example, an artifact checker may need metadata
reading and input resolution without knowing discovery, migration or numerical
runner internals. Do not introduce a protocol for every helper or a general
dependency-injection framework.

Treat dependency separation as an ongoing refactoring principle, not an additional
upfront package redesign. Group related functions together, keep shared rules in
one implementation, and address concrete dependency crossings during each phase.

## Supporting code and dependency ownership

Organise by the capability served, rather than treating today's folder boundaries
as fixed domains:

1. Support used by one checker lives inside that checker subdomain.
2. Support used by several checkers has one implementation inside integrity,
   grouped by responsibility. Do not create a miscellaneous dumping ground.
3. Support also needed by processing or publication has a shared owner outside
   integrity, used by both consumers. This includes shared experiment state,
   persistence, input contracts and artifact-writing behaviour where applicable.

Artifact and experiment inspection support can therefore live inside integrity.
Moving the entirety of today's `workflows/artifacts/` or
`workflows/experiments/` is not a prerequisite: inspect their functions and callers
to distinguish checker support from shared pipeline machinery.

Do not introduce additional experiment/artifact support subdomains merely because
helpers use similar approaches or names. Put them with the precise responsibility
they support. Future restructuring of other domains may eventually remove today's
folders, but that is not required for this extraction.

In particular, reuse the same definitions of required inputs, provenance fields,
analysis membership, effective parameters and accepted checkpoints. Do not write
alternative checker versions of these rules.

The target dependency direction is:

```text
pipeline / maintenance callers
    -> integrity API -> focused checkers -> shared data and contracts
    -> workflow planning -> execution
    -> file management -> backups, publication and repairs
```

Integrity may consume workflow definitions, but should not need numerical runners
or runtime schedulers just to inspect a run. Existing registry imports and
cross-package helpers need review before enforcing this boundary.

## Execution planning boundary

| Integrity reports | Workflow planning determines | File management performs |
| --- | --- | --- |
| Invalid/missing artifacts and prerequisites. | Which stages and series execute for a selected response. | Backup retention and file replacement. |
| Existing downstream artifacts affected by an overwrite. | Effective settings for continue, selected-only or rebuild. | Migration, relocation, compaction and restore. |
| Completion/pending work for an explicit request. | The executable rebuild scope and prerequisite enablement. | Publication and recovery around reviewed operations. |

Read-only code can still be execution planning: constructing the settings for a
rebuild belongs to workflows even if it does not write files. This includes
hypothetical execution plans and output lists used for previews. Integrity remains
informative; workflow callers decide whether to proceed and apply the response.

Today `checks/artifacts.py` calls `apply_decision()` while expanding rebuild
outputs. Move that executable-plan expansion out of inspection while preserving
the existing preview information. Callers may assemble inspection findings and a
separate planning preview for display; inspection must not call back into the
executor or silently choose a response.

## Phased implementation

The checkboxes below record implementation progress. Before editing in each phase,
review its function/caller mapping and reuse existing utilities. Record changes,
validation and any remaining limitations here as work proceeds. Each phase is a
review boundary: explain the concrete ownership changes, implement and validate
the authorised phase, and report its outcome before proceeding beyond the
authorised scope. Several phases may be explicitly authorised together.

### Phase 1 — Extract execution planning first

- [x] Map callers of `checks/decisions.py`, `checks/planning.py` and rebuild
  planning in `file_management/rebuild.py`; record the function-level split.
- [x] Move response application and prerequisite enablement from
  `checks/decisions.py` to a focused workflow-planning location.
- [x] Split `checks/planning.py` by responsibility: retain overwrite impact and
  affected-artifact analysis with inspection; place executable rebuild selection
  with workflow planning. Reuse shared dependency rules.
- [x] Remove the inspection-to-`apply_decision()` dependency, including
  `_include_required_rebuild_outputs()`, by composing the planning preview outside
  the checker. Review other rebuild-output construction in `_build_report()` too.
- [x] Update pipeline and maintenance callers while preserving decisions,
  enabled-step changes, output previews, scope and cancellation behaviour.
- [x] Verify that inspection remains read-only and does not construct execution
  settings by applying a hypothetical rebuild decision.

Exit condition: inspection describes findings and impact; workflow planning
constructs executable responses. Existing user-visible choices and previews remain
equivalent. Do not expand this into a scheduler or file-management rewrite.

### Phase 2 — Extract Completion

- [x] Move `runtime/run_decision.py` into `integrity/completion/` with a clear
  public entry point and result type.
- [x] Preserve whole-step, channel-level and overwrite semantics unchanged.
- [x] Update task preparation, conversion, tracking-edit and storage-estimation
  callers to use the new entry point.
- [x] Keep the completion result suitable for direct use and nesting within a
  `StepIntegrityReport`, without introducing a second completion calculation.
- [x] Verify completion separately from artifact validity.

Exit condition: one completion implementation serves all callers, without a
second run/skip algorithm in runtime.

### Phase 3 — Extract Space

- [x] Move storage checks from `checks/space.py` and the inspection portion of
  `checks/pipeline.py` into `integrity/space/`.
- [x] Distinguish operation-budget calculation from checking available storage;
  keep processing/rebuild plan construction outside this checker.
- [x] Reuse Completion for pending-work estimates and retain shared size helpers.
- [x] Preserve pre-run, per-task, conversion and file-management guard timing,
  including backup budgets.

Exit condition: one storage-check implementation serves processing and maintenance.

### Phase 4 — Extract Inputs

- [x] Move raw-input and enabled-step requirement inspection into
  `integrity/inputs/`, reusing source metadata and existing input contracts.
- [x] Keep source discovery/state machinery shared where execution needs it;
  place inspection-only acquisition/experiment helpers within this domain.
- [x] Keep presentation-only summaries outside core checking logic where practical.
- [x] Preserve blocking problems, warnings, channel-label defaults and dimensional
  requirements.

Exit condition: one Inputs entry point coordinates focused input checks without
duplicating discovery or conversion rules.

### Phase 5 — Extract Structure

- [x] Bring `checks/compatibility.py` and `checks/locations.py` under
  `integrity/structure/` with one domain entry point.
- [x] Retain distinct compatibility and location findings so migration requirements
  remain distinguishable from path/tag updates.
- [x] Reuse format, naming and metadata readers; keep relocation/migration writes
  in file management.
- [x] Preserve write restrictions, established run-root behaviour and the rule
  that absent master tables alone do not require a location update.

Exit condition: structure inspection has a coherent API and performs no repairs.

### Phase 6 — Extract Artifacts and their inspection support

- [x] Consolidate `checks/artifacts.py`, parameter comparisons, table checks from
  `checks/analysis.py` and retained impact analysis into `integrity/artifacts/`.
- [x] Include per-series and master-table validity in the same artifact report.
- [x] Organise per-series findings by producing step for step-wise reports;
  retain master-table findings at run scope and derive summaries without
  rescanning or duplicating findings.
- [x] Move checker-specific artifact/experiment support alongside the checks;
  retain a single shared implementation for readers and contracts used by writers.
- [x] Resolve current cross-domain dependencies, including checkpoint checks from
  migration, parameter resolution from tasks and membership helpers used by
  aggregation. Choose owners by actual consumers, without copying the logic.
- [x] Preserve revision, settings, workflow-order, REF/ROI geometry, compacted and
  migrated-result handling, active-series membership and conflict propagation.

Exit condition: one Artifacts entry point covers all saved output types and their
dependency integrity, without execution planning embedded in inspection.

### Phase 7 — Centralise inspection coordination and reporting

- [x] Implement the public integrity manager over the extracted checkers.
- [x] Implement distinct `RunIntegrityReport` and `StepIntegrityReport` objects
  with the named attributes and nested series/step mapping defined above.
- [x] Reuse existing domain result types where practical; preserve domain detail
  and distinguish omitted checks, checks that could not complete and successful
  checks without introducing a generic status framework.
- [x] Support full and focused inspection, reusing common discovery/metadata
  within an inspection where safe. Avoid persistent caching without a demonstrated
  need and explicit freshness rules.
- [x] Preserve staged preflight and space checks after execution choices.
- [x] Coordinate inspection prerequisites in the manager while keeping display
  priority and presentation summaries in GUI/CLI adapters.
- [x] Update pipeline, CLI, maintenance and GUI consumers to use public entry
  points instead of internal helper imports; keep GUI behaviour unchanged.
- [x] Review cross-domain imports and supply shared inspection context through
  the orchestration layer. Introduce narrow protocols only where they remove a
  concrete dependency on implementation details.
- [x] Remove obsolete imports/adapters once callers have migrated. Any temporary
  adapter delegates to the single implementation and has an explicit removal point.
- [x] Update the current architecture guide to describe the implemented ownership.

Exit condition: callers can understand integrity through one public API, while
each checker remains usable independently. No second processing pipeline or
duplicate rule implementations have been introduced.

## Behaviour preservation and validation

Keep settings semantics, numerical processing, stage order, filenames, metadata
formats, exclusions, rebuild choices, backup guarantees and GUI/CLI reporting
unchanged. Preserve read-only inspection and avoid touching live processing data.
Preserve any unrelated changes present in the checkout during implementation.

Use focused existing tests for each phase. Relevant starting points include:

- Completion: `tests/workflows/engines/test_run_decision.py`.
- Space and inputs: `tests/test_space_check.py`, `tests/test_raw_input_check.py`
  and `tests/test_workflow_inclusion.py`.
- Structure: `tests/test_location_check.py` and migration/maintenance coverage.
- Artifacts: `tests/test_artifact_check.py`, `tests/test_artifact_provenance.py`,
  `tests/test_experiment_exclusion.py` and `tests/test_dynamic_workflow.py`.
- Planning and integration: `tests/test_pipeline.py`, relevant maintenance,
  scheduler and interactive tests, plus affected GUI/CLI consumers.

Add regression coverage only for meaningful gaps exposed by the extraction,
particularly report/planning composition and public API behaviour. After Python
changes, check Pylance diagnostics or the project's Pyright configuration and fix
changed-code warnings. Run `git diff --check` for every phase. Use isolated
offscreen GUI test processes where needed; report hardware/platform/native-teardown
limits separately from focused test results.

Verify that direct step inspection and nested run inspection expose the same
findings, that missing/incompatible/stale/unchecked states remain distinguishable,
and that preview composition preserves the proposed operations and output lists.

At each phase, review the diff for changed behaviour and duplicated rules before
starting the next phase. Broader relocation of shared experiments, artifact
publication, metadata or file-management packages is a later ownership decision,
not an implicit addition to this integrity extraction.

## Implementation journal — 2026-11-24

The user authorised all phases together, with review after implementation. No
commits or changes to numerical submodules are included in this work.

### Baseline and questions encountered

- The initial working tree contained only the agreed changes to this plan; those changes were preserved.
- Baseline focused run: 99 passed, 1 failed. The existing
  `test_checker_detects_input_revisions_and_selected_only_scope` fixture records
  the former preprocessing order while the configured workflow now uses another
  order. Preserve checker behaviour; handle the fixture explicitly during final
  validation rather than treating this as a new regression.
- Pylance diagnostics are unavailable through this session. The repository has
  `.venv/bin/pyright` and VS Code extra paths but no project Pyright configuration;
  use a scoped temporary configuration with the actual environment.
- A validation command initially named a nonexistent `test_full_rebuild.py`;
  collection stopped without running tests. Use the actual maintenance/rebuild
  coverage already present in this checkout.

### Extraction progress (recorded during implementation)

- Phase 1: moved response application into `workflows/planning`; artifact
  inspection no longer applies a hypothetical rebuild response. A separate
  planning preview composes the same output list for pipeline/maintenance/GUI
  callers. The old report's passive preview field is temporarily retained until
  the artifact-report split; it is not populated by inspection.
- Phases 2–5: extracted completion, storage, input and structure implementations
  and redirected callers. Storage inspection now returns a report; workflow
  guards retain the original exception text and pre-write timing.
- Shared ownership decisions: portable table membership and condition-folder
  rules now live beside shared artifact support; accepted checkpoint semantics
  are shared with execution rather than imported from migration. Registration
  preset resolution belongs to settings. All use one implementation.
- Workflow contracts are now separated from runner registration so inspection
  and preview planning do not import numerical tasks just to obtain step inputs,
  outputs or settings models.
- Validation is in progress; the moves and new APIs are not yet marked complete.

### Validation and boundary refinements

- Reproduced both additional preprocessing-order failures against a temporary
  export of committed HEAD (outside the working tree). These are baseline
  fixtures, not changes caused by extraction. A shared test fixture now selects
  their intended historical order consistently across constants and execution
  modules; application defaults remain unchanged.
- Latest processing/maintenance/integrity regression batch: 159 passed.
- New public API tests: 9 passed, covering read-only inspection, nested/direct
  report equivalence, reuse of the same artifact records, completion versus
  validity, missing output, unavailable versus omitted checks, explicit storage
  budgets, exclusions, planning-only output previews and task-free imports.
- Artifact findings are now `ArtifactReport`; only workflow planning creates
  `PreflightReport` with `rebuild_outputs`. The temporary preview field has been
  removed from integrity reports.
- Phase 6 groups artifact inventory, dependency/parameter conflicts, impact and
  table checks internally. Phase 7 adds named run reports with nested series/step
  reports. No generic severity hierarchy or dependency-injection framework was
  introduced; data-only contracts suffice for the concrete import boundary.
- Guard functions for unsupported structure, invalid workflow combinations and
  insufficient storage belong to workflow planning. The integrity side remains
  informative. Existing write timing and exception messages are preserved.
- The first temporary Pyright configuration used absolute include paths, which
  this checker rejected. That run was stopped and replaced by a correctly scoped
  configuration with paths relative to `/tmp`. The first scoped check found three
  issues (a set element annotation, a shared checkpoint artifact type and a moved
  Path annotation); these have been corrected. Rechecking all changed source and
  the new API tests remains in progress.

### Function ownership after extraction

| Capability / existing helper | Implemented owner |
| --- | --- |
| `apply_decision`, response enable/disable helpers, prerequisite restoration and `include_master_analysis` | `workflows/planning/decisions.py` |
| Hypothetical rebuild output construction, formerly embedded in artifact inspection | `workflows/planning/preview.py:preview_rebuild` |
| Artifact source classification, downstream relationships and overwrite impact | `integrity/artifacts/impact.py`, shared with planning through its public API |
| `decide_run` and `RunDecision` | `integrity/completion` |
| Free-space inspection and size estimates | `integrity/space`; operation enforcement and pending-output budgets in `workflows/planning/space.py` |
| Raw metadata and enabled-step requirements | `integrity/inputs` |
| Supported structure and saved-location checks | `integrity/structure` |
| Image/mask/table inspection, parameter comparisons and dependency propagation | `integrity/artifacts` |
| Portable table identity and accepted checkpoint rules used by writers too | Shared `workflows/artifacts` API, backed by `tables.py` and `checkpoints.py` |
| Read-only legacy-name discovery used by inspection and migration | `environment/naming.py`; transactional name moves remain in file management |
| Registration preset resolution shared with tasks | `settings/registration.py` |
| Existing maintenance-specific full-rebuild scope and transaction planning | Remains in `workflows/file_management/rebuild.py`; no scheduler/maintenance rewrite |

The integrity manager is `fisch.integrity.api`. Example entry points:

```python
from fisch.integrity import api

run_report = api.inspect_run(run_dir, config)
step_report = run_report.steps[series_id]["segment"]
focused = api.inspect_step(state, "segment", config)
```

The nested report reuses existing run findings; a new focused call performs its
own inspection of artifact dependencies and Completion. Domain-specific entry
points remain available for smaller requests. Storage-only
inspection does not discover experiment states. Expected check failures retain
both a readable reason and their original exception so workflow callers can
preserve exception types when enforcing a result.

### Review notes and validation limits

- The new directory layout follows responsibilities, not one function per file.
  The larger artifact checker groups inventory, conflict propagation, parameters,
  table checks and impact internally. There are no old-path compatibility shims
  and no duplicate checker implementations.
- Cross-domain imports use public APIs. Integrity has no direct imports of GUI,
  numerical tasks, runner registration, runtime, file management or workflow
  planning. A fresh-interpreter test checks the numerical-task boundary.
- Definitions retain one source for profiles/settings models; the runner registry
  binds those definitions to execution. No new protocol hierarchy was needed.
- The existing preview expansion trigger was preserved, including its original
  treatment of master-table findings, rather than broadening proposed work during
  a refactor.
- Import migration initially missed two indented test imports and a private
  helper reference; these were corrected. Two GUI fixtures that supplied planned
  outputs positionally now explicitly construct the workflow preview type.
- Three historical-order fixtures now use one shared fixture. A migration test's
  fixed `5.0.0` display assertion was reproduced failing on committed HEAD and
  updated to compare the displayed producer version with the parsed metadata.
- A monolithic collection of `tests/` also encounters existing duplicate
  `test_reset_run.py` basenames in GUI and non-GUI directories. Validation below
  separates those suites instead of changing test configuration.
- Known baseline limitations were reproduced using an export of committed HEAD
  under `/tmp`, without resetting the working tree:
  - `tests/startup/test_updater.py::test_legacy_hidden_configs_are_made_visible`
    fails on Linux because its mocked Windows environment references
    `subprocess.CREATE_NO_WINDOW`. Startup implementation is unchanged.
  - Five `tests/gui/test_window.py` cases assume a touched image file grants
    processing/tuner access. They fail identically against HEAD: main-window
    step selection, reopening converted data, post-run settings/tuner access,
    action-button tooltip and segmentation-tuner opening.
  - `tests/gui/test_browser_exclusion.py::test_main_browser_toggle_and_analysis_rebuild`
    expects an absent master to appear in the GUI outdated inventory, contrary to
    its current existing-master filtering. It fails identically against HEAD.
  - `tests/gui/test_portable_files.py::test_migration_dialog_defaults_to_metadata_only`
    hangs in its modal timer callback against HEAD too. The full current module
    was stopped after 90 seconds; a targeted baseline run timed out after 35
    seconds. Other portable GUI checks were run with these migration-dialog
    cases and three dependent migration/rebuild GUI scenarios excluded.
- No numerical submodules, user datasets, live jobs, settings formats, output
  filenames or processing defaults were changed. Desktop appearance, Windows
  operation and real GPU/model execution were not exercised.

### Final validation summary

All seven implementation phases are complete. No unresolved implementation
questions remain; the baseline failures and validation limits above are retained
for review. This record was subsequently moved to `docs/dev/Done/` at the user's
request on 2026-11-30; archiving does not imply additional test execution.

| Validation | Result |
| --- | --- |
| Non-GUI suite, including processing, maintenance, input checks, completion, provenance, startup and analysis | **721 passed, 1 deselected**; the deselected Windows startup test was reproduced failing on HEAD. |
| Final API / pipeline / dynamic-order / registry batch, including the additional exception-preservation regression | **48 passed**. The new integrity API module contains 10 tests. |
| Artifact lineage plus conversion-navigation recheck | **33 passed**. |
| Artifact dialogs, file guidance/status, management/run inspection, review preparation, conversion imports, process isolation and tuner settings, each in an isolated process | **95 passed** across these batches. |
| Main-window checks excluding the five reproduced baseline failures | **57 passed, 5 deselected**. |
| Portable-file GUI checks excluding the modal migration group described above | **13 passed, 5 deselected**. |
| Channel table, browser exclusion, advanced tuner settings and pipeline/mask connection batch | **43 passed**, plus the one browser baseline failure reproduced on HEAD. The browser-only recheck was **3 passed, 1 deselected**. |
| Pyright: all changed implementation files, new integrity/planning/shared modules and the new API tests | **0 errors, 0 warnings** using the actual `.venv` and scoped temporary configuration. |
| New Python files | Function parameter/return annotations, function docstrings and trailing whitespace checked. |
| CLI | `fisch --help` imports and renders successfully. |
| Whitespace | `git diff --check` and explicit checks of new Python files passed. |

The broad non-GUI suite was run before adding the final exception-preservation
test; that additional test and its affected API/pipeline paths are included in the
48-test final batch. Counts above describe separate batches and should not be
summed as unique tests. GUI runs emit the existing Torch deprecation warnings.

Reproduction commands (run from the repository root):

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests --ignore=tests/gui --deselect=tests/startup/test_updater.py::test_legacy_hidden_configs_are_made_visible
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_integrity_api.py tests/test_pipeline.py tests/test_dynamic_workflow.py tests/workflows/engines/test_registry.py
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/gui/test_artifact_lineage.py tests/gui/test_conversion_navigation.py
.venv/bin/fisch --help
git diff --check
```

Temporary detailed logs and the Pyright configuration are under
`/tmp/fisch-integrity-*`; the durable results and limitations are recorded here.
Only the plan was initially uncommitted. All implementation and documentation
changes remain uncommitted for the user's morning review.

The nested completion mapping describes discovered active saved series. Fresh
unconverted acquisitions remain in the Inputs report until conversion creates
series states; focused step inspection can also accept an explicit state. It
does not invent a parallel set of experiment identities or execution states.

## Follow-up — measurement-based master integrity (2026-11-25)

The user approved a behaviour refinement after reviewing the inspection API:
master tables depend on per-experiment measurement artifacts, not the mere
existence of converted experiments.

Implemented changes:

- Removed `check_analysis` from the integrity manager, artifact checker, workflow
  preflight and pipeline caller. Master integrity is always part of artifact
  inspection, including conversion-only launches.
- The shared membership function used by aggregation and checking now includes
  only active series with an existing table of the requested measurement kind.
  An unmeasured series contributes no placeholder membership entry. Portable
  identities and the legacy revision fallback for existing tables are retained.
- Removed the helper that fabricated missing measurement prerequisites for every
  active series when a master needed attention. Completion still reports pending
  analyses, but master repair does not implicitly schedule unproduced measurements.
- Existing contributing tables appearing, changing revision, disappearing or being
  excluded still invalidate the corresponding master. Reaggregation uses the
  available active tables; recreating a missing table is separate processing work.
- Pre-run overwrite impact now reaches existing masters through the existing
  per-series measurement outputs, reusing the artifact impact calculation. An
  upstream overwrite with no corresponding measurement output does not fabricate
  a future master input. Static inspection does not apply this future impact.
- Older masters whose metadata previously included raw-only placeholders may
  need one explicit reaggregation to record the corrected contributor set.
  Inspection does not rewrite existing masters or individual measurements.

Validation progress:

- Baseline focused suite: 56 passed.
- Added 11 regression cases covering fresh conversion with pending quantification,
  active/excluded unmeasured series, masters with/without membership metadata,
  new/revised/deleted measurements, direct/upstream overwrite impact and a real
  conversion-only launch that inspects but preserves an existing stale master.
- Updated the former missing-result reconstruction expectation: re-including an
  unmeasured series adds no master input; Completion remains pending for that step.
- Focused processing/maintenance/integrity suite: 138 passed.
- File guidance/status and artifact-lineage GUI suite: 38 passed, with the existing
  Torch deprecation warnings.
- Pyright initially found one new test reference needing a structured-provenance
  assertion and existing annotation issues in the workflow-order test file whose
  calls lost the removed flag. Added test annotations, typed dynamic namespaces
  and explicit fixture path assertions; recheck: 0 errors, 0 warnings.
- After those diagnostic fixes: 33 master/workflow-order tests passed. Broader
  non-GUI suite: **733 passed, 1 deselected**, with the previously documented
  baseline Windows startup test excluded. Existing Torch deprecation warnings
  remain. `git diff --check` passed; source/tests contain no remaining uses of
  the removed switch or synthetic-missing-measurement helper.

## Follow-up — static and pre-run inspection modes (2026-11-30)

The user approved replacing `for_execution` with `pre_run`, including consistent
Completion semantics across the two views.

Implemented changes:

- Renamed the argument throughout the integrity manager, focused step inspection,
  artifact helpers, workflow preflight, GUI/maintenance callers and tests. The
  default remains `True`; no compatibility alias, enum or additional abstraction
  was added.
- `pre_run=False` inspects saved provenance, configured processing parameters and
  completion while ignoring overwrite requests. Existing completed outputs stay
  complete; missing step outputs remain pending.
- `pre_run=True` also reports overwrite impact and reprocessing readiness, and
  makes overwritten work pending. Recorded per-channel completion follows the
  same distinction as whole-step completion.
- Missing-master and compacted-intermediate handling retain their established
  static/pre-run distinction. Both views are read-only. The low-level
  `decide_run(..., overwrite=...)` used by execution remains unchanged.
- Focused artifact snapshots should come from the same inspection mode. Workflow
  preflight may still compose a hypothetical repair preview from static findings;
  that remains planning, rather than integrity inspection.
- Updated the architecture guide with the two-mode contract. Existing unrelated
  uncommitted restructuring work and formatting were preserved.

Validation:

- Added six run/step/channel Completion cases, including missing outputs,
  unchanged config and the retained default mode, plus one missing-master case.
- API, artifact/master, workflow-order, settings, compaction, pipeline and direct
  Completion regression suite: **98 passed**.
- GUI run/management inspection, file status and guidance: **31 passed**, with
  existing Torch deprecation warnings.
- Pyright for all changed implementation modules and the new/extended API/master
  tests: **0 errors, 0 warnings**. Pylance diagnostics are unavailable; the scoped
  temporary configuration uses the actual `.venv`.
- Additional maintenance, location, exclusion and real processing suite:
  **49 passed**. These batches total **178 passing tests**. `git diff --check`
  passed, and no old argument names remain in source or tests. All changes
  remain uncommitted.

## Follow-up — focused step API simplification (2026-11-30)

After reviewing each step-inspection parameter, the user approved removing
`artifact_report`, `check_artifacts` and `check_completion` from the public
`inspect_step()` API.

- A focused step inspection now always performs artifact-integrity and Completion
  checks, retaining expected artifact read failures as an unavailable report
  alongside successful Completion results.
- Its remaining inputs are `state`, `step`, `config`, optional `requested_items`
  for channel-level Completion, and `pre_run=True` for the inspection mode.
- To reuse an existing run inspection, callers retrieve its nested step report.
  Run-wide composition still uses `_step_report()` to share findings without
  rescanning. Public step calls perform fresh dependency inspection, with no
  caller-supplied snapshot consistency to manage.
- Focused domain APIs remain available for completion-only or artifact-only work.
  The run manager's `checks` selection is unchanged.
- Updated tests to exercise both checks, count the single scan used by run-wide
  composition, compare independently inspected step findings, preserve static and
  pre-run Completion semantics, and retain expected artifact failures.
- Updated the current architecture guide and plan examples. Previous snapshot
  discussion above records the superseded API; it is no longer an argument.

Validation: **81 tests passed** across the integrity API, master artifacts,
pipeline, workflow ordering and low-level Completion. Pyright reported **0 errors,
0 warnings**, and `git diff --check` passed. No production caller currently uses
`inspect_step()` directly; the focused API tests exercise its changed contract.
The removed parameters have no remaining source/test references. Changes remain
uncommitted for review.
