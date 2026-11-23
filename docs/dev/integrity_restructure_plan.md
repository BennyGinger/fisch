# Pipeline integrity and workflow restructuring

Status: agreed direction; implementation pending. This document records the
2026-11-23 discussion. Creating this plan does not start the implementation.

## Purpose and scope

Make FIScH's responsibilities understandable without changing pipeline behaviour.
Narrow `workflows/` toward orchestration, and establish a top-level
`fisch.integrity` domain with a clear public entry point and small, focused
checkers. Numerical submodules remain outside this restructuring.

The first implementation task is to separate execution planning from inspection.
Subsequent phases extract the five agreed integrity domains, then centralise
inspection coordination and reporting. Each phase should leave a working,
reviewable project; this is not a wholesale rewrite.

The [current workflow architecture](Guides/workflow_architecture.md) describes
the existing implementation. The structure below is the proposed destination.

## Agreed integrity domains

| Domain | Responsibility | Boundary |
| --- | --- | --- |
| Structure | Supported format versions, folder layout, naming, saved paths, series identifiers and location-derived table fields. | Compatibility and locations share a domain but retain distinct findings and remedies. |
| Inputs | Raw-input suitability and enabled-step requirements, including dimensions and channel consistency. | Reports input problems; does not convert or reorganise acquisitions. |
| Artifacts | Integrity of saved images, masks and tables: parameters, provenance, input revisions, geometry dependencies, downstream invalidation and overwrite impact. | Individual and master tables are artifacts; table-specific checks are internal support, not a separate analysis checker domain. |
| Completion | Requested, completed and pending whole-step or channel-level work, accounting for overwrite. | Owns the existing `run_decision` calculation; does not establish scientific validity or execute work. |
| Space | Available storage against the estimated requirements of the proposed operation. | Reports/enforces the storage requirement; does not choose or perform the operation. |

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

An integrity manager coordinates requested checks and assembles a combined report.
Individual checkers remain directly callable for focused use. The combined
report stores findings; it does not run checks, change settings or perform repairs.

Suggested structure; internal filenames and exact signatures are to be settled
when each phase is reviewed:

```text
src/fisch/integrity/
    api.py                  # Public inspection coordinator
    report.py               # Combined integrity report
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
rebuild belongs to workflows even if it does not write files.

Today `checks/artifacts.py` calls `apply_decision()` while expanding rebuild
outputs. Move that executable-plan expansion out of inspection while preserving
the existing preview information. Callers may assemble inspection findings and a
separate planning preview for display; inspection must not call back into the
executor or silently choose a response.

## Phased implementation

All implementation checkboxes start unchecked. Before editing in each phase,
review its function/caller mapping and reuse existing utilities. Record changes,
validation and any remaining limitations here as work proceeds.

### Phase 1 — Extract execution planning first

- [ ] Map callers of `checks/decisions.py`, `checks/planning.py` and rebuild
  planning in `file_management/rebuild.py`; record the function-level split.
- [ ] Move response application and prerequisite enablement from
  `checks/decisions.py` to a focused workflow-planning location.
- [ ] Split `checks/planning.py` by responsibility: retain overwrite impact and
  affected-artifact analysis with inspection; place executable rebuild selection
  with workflow planning. Reuse shared dependency rules.
- [ ] Remove the inspection-to-`apply_decision()` dependency, including
  `_include_required_rebuild_outputs()`, by composing the planning preview outside
  the checker. Review other rebuild-output construction in `_build_report()` too.
- [ ] Update pipeline and maintenance callers while preserving decisions,
  enabled-step changes, output previews, scope and cancellation behaviour.
- [ ] Verify that inspection remains read-only and does not construct execution
  settings by applying a hypothetical rebuild decision.

Exit condition: inspection describes findings and impact; workflow planning
constructs executable responses. Existing user-visible choices and previews remain
equivalent. Do not expand this into a scheduler or file-management rewrite.

### Phase 2 — Extract Completion

- [ ] Move `runtime/run_decision.py` into `integrity/completion/` with a clear
  public entry point and result type.
- [ ] Preserve whole-step, channel-level and overwrite semantics unchanged.
- [ ] Update task preparation, conversion, tracking-edit and storage-estimation
  callers to use the new entry point.
- [ ] Verify completion separately from artifact validity.

Exit condition: one completion implementation serves all callers, without a
second run/skip algorithm in runtime.

### Phase 3 — Extract Space

- [ ] Move storage checks from `checks/space.py` and the inspection portion of
  `checks/pipeline.py` into `integrity/space/`.
- [ ] Distinguish operation-budget calculation from checking available storage;
  keep processing/rebuild plan construction outside this checker.
- [ ] Reuse Completion for pending-work estimates and retain shared size helpers.
- [ ] Preserve pre-run, per-task, conversion and file-management guard timing,
  including backup budgets.

Exit condition: one storage-check implementation serves processing and maintenance.

### Phase 4 — Extract Inputs

- [ ] Move raw-input and enabled-step requirement inspection into
  `integrity/inputs/`, reusing source metadata and existing input contracts.
- [ ] Keep source discovery/state machinery shared where execution needs it;
  place inspection-only acquisition/experiment helpers within this domain.
- [ ] Keep presentation-only summaries outside core checking logic where practical.
- [ ] Preserve blocking problems, warnings, channel-label defaults and dimensional
  requirements.

Exit condition: one Inputs entry point coordinates focused input checks without
duplicating discovery or conversion rules.

### Phase 5 — Extract Structure

- [ ] Bring `checks/compatibility.py` and `checks/locations.py` under
  `integrity/structure/` with one domain entry point.
- [ ] Retain distinct compatibility and location findings so migration requirements
  remain distinguishable from path/tag updates.
- [ ] Reuse format, naming and metadata readers; keep relocation/migration writes
  in file management.
- [ ] Preserve write restrictions, established run-root behaviour and the rule
  that absent master tables alone do not require a location update.

Exit condition: structure inspection has a coherent API and performs no repairs.

### Phase 6 — Extract Artifacts and their inspection support

- [ ] Consolidate `checks/artifacts.py`, parameter comparisons, table checks from
  `checks/analysis.py` and retained impact analysis into `integrity/artifacts/`.
- [ ] Include per-series and master-table validity in the same artifact report.
- [ ] Move checker-specific artifact/experiment support alongside the checks;
  retain a single shared implementation for readers and contracts used by writers.
- [ ] Resolve current cross-domain dependencies, including checkpoint checks from
  migration, parameter resolution from tasks and membership helpers used by
  aggregation. Choose owners by actual consumers, without copying the logic.
- [ ] Preserve revision, settings, workflow-order, REF/ROI geometry, compacted and
  migrated-result handling, active-series membership and conflict propagation.

Exit condition: one Artifacts entry point covers all saved output types and their
dependency integrity, without execution planning embedded in inspection.

### Phase 7 — Centralise inspection coordination and reporting

- [ ] Implement the public integrity manager over the extracted checkers.
- [ ] Define the combined report from the existing findings, retaining domain
  detail and distinguishing unchecked scopes from successful checks.
- [ ] Support full and focused inspection, reusing common discovery/metadata
  within an inspection where safe. Avoid persistent caching without a demonstrated
  need and explicit freshness rules.
- [ ] Preserve staged preflight and space checks after execution choices.
- [ ] Update pipeline, CLI, maintenance and GUI consumers to use public entry
  points instead of internal helper imports; keep GUI behaviour unchanged.
- [ ] Remove obsolete imports/adapters once callers have migrated. Any temporary
  adapter delegates to the single implementation and has an explicit removal point.
- [ ] Update the current architecture guide to describe the implemented ownership.

Exit condition: callers can understand integrity through one public API, while
each checker remains usable independently. No second processing pipeline or
duplicate rule implementations have been introduced.

## Behaviour preservation and validation

Keep settings semantics, numerical processing, stage order, filenames, metadata
formats, exclusions, rebuild choices, backup guarantees and GUI/CLI reporting
unchanged. Preserve read-only inspection and avoid touching live processing data.
Unrelated GUI changes already present in the checkout are outside this plan.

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

At each phase, review the diff for changed behaviour and duplicated rules before
starting the next phase. Broader relocation of shared experiments, artifact
publication, metadata or file-management packages is a later ownership decision,
not an implicit addition to this integrity extraction.
