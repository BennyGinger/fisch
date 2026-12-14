# Shared input selection: implementation plan

Status: **implemented and validated**. All four steps below are complete.

## Agreed behavior

Raw-input discovery and converted-experiment exclusion belong to one public
`fisch.input_selection` package. Discovery is read-only. Run initialization creates
an empty `.pipeline/ignore.txt`; GUI selection actions update it, and CLI users can
edit it manually. Each nonempty line names one run-relative file or folder; a
folder covers all descendants. No wildcard or gitignore negation syntax.

Ignore rules apply only to unconverted inputs. Converted experiments retain their
portable exclusion flags; neither ignore rules nor presentation folders may hide
their saved states or integrity conflicts. Mixed selections apply both mechanisms.
The browser retains two actions, Exclude/Re-include and Exclude/Re-include others,
and uses its existing excluded decoration for ignored inputs.

## Steps and validation gates

1. **Package and persistence — validated.** Move
   `workflows/experiments/discovery.py` to `input_selection/discovery.py` and
   `workflows/experiments/exclusion.py` to `input_selection/exclusion.py`. Add
   `ignore.py` and a typed public API. Preserve converted-state ownership in
   `workflows/experiments`. Normalize paths, reject outside-run entries, write
   atomically, and reuse Windows metadata hiding. Validate persistence, path
   coverage, restoration and existing converted-experiment exclusion tests.
2. **Discovery and integrity — validated.** Apply ignore rules before raw metadata
   inspection and processing, including explicit-list inspection. Preserve
   converted origins even under ignored folders. Initialize the file at explicit
   run save/start, add CLI error guidance, update imports, and audit Reset so it
   cannot remove ignored presentation files. Validate fresh/mixed inputs,
   converted conflicts, pipeline behavior and reset safety with temporary data.
3. **GUI selection — validated.** Support individual raw files and folders through
   the existing two buttons. Coordinate ignore rules and exclusion flags, keep
   excluded/ignored inputs restorable, preserve selected inputs for Exclude
   others, and prevent changes while running. Load inventory outside paint and
   selection callbacks. Validate file/folder/mixed selections, others, decoration,
   and existing browser exclusion behavior with offscreen tests.
4. **Documentation and final verification — validated.** Update user and developer
   guides with storage, portability, manual CLI editing and the public API.
   Run focused regression suites, Pyright for changed Python, and diff checks.
   Record failures and limitations explicitly. Audit the supplied A549-HEK folder
   read-only; do not write ignore rules or process the user's data.

## Public API

- `collect_supported_files(root)` — eligible raw inputs, ignore rules applied.
- `load_ignored_paths(root)` — normalized paths, loaded once per scan.
- `set_ignored(root, paths, ignored)` — persist explicit ignore/restore actions.
- `is_ignored(path, ignored_paths)` — test loaded rules.
- `filter_ignored(root, paths, states=...)` — apply rules to explicit input lists.
- `ensure_ignore_file(root)` — initialize at explicit run creation/save/start.
- Existing `set_excluded`, `selected_experiments`, `active_states`, and
  `active_raw_files` keep their converted-experiment responsibilities.

## Progress and evidence

- Initial audit: the example run has seven two-channel ND2 acquisitions and ten
  one-channel presentation TIFFs. Omitting `Representative Images` removes the
  raw-input channel mismatch. No data or settings were modified.
- Step 1: moved discovery/exclusion into `input_selection`, updated repository
  imports, and added literal relative-path persistence with guarded atomic writes.
  Validation: **28 passed** across ignore persistence, converted exclusion and
  discovery tests. Reading a fresh run creates no files; Windows hiding is tested
  through the existing platform helper (native Windows execution unavailable).
- Step 1 diagnostics: Pyright reports **0 errors, 0 warnings**.
- Step 2: discovery and explicit-list raw inspection share ignore filtering;
  converted origins and states remain visible. Canonical Save and pipeline start
  initialize the list, errors provide manual CLI guidance, and Reset protects
  ignored presentation files even when their names resemble generated outputs.
  Initial validation: 70 passed; one existing test expected pipeline failure to
  create no metadata. Updated it to verify the newly agreed empty ignore file
  while still requiring unchanged raw inputs and no processing outputs.
- Step 2 final validation: **71 passed**, including both real CLI execution modes,
  converted artifact-conflict preservation, explicit input-list filtering and
  destructive-reset safety. Pyright: **0 errors, 0 warnings**.
- Step 3 initial validation: **4 new GUI integration tests passed** for folder and
  file ignore/restore, Exclude others, mixed parent selections and converted-origin
  selection. Three existing browser selection tests passed. The existing
  analysis-rebuild integration test fails after re-inclusion because its missing
  disabled master is no longer marked outdated; baseline confirmation follows.
- Baseline confirmed: running the original browser, main-window class and original
  analysis-rebuild test reproduces the same missing-master assertion failure.
  This unrelated behavior is left unchanged.
- Final regression gates: **172 non-GUI tests passed** (selection,
  persistence, both CLI modes, integrity, artifact conflicts, run roots, reset and
  portable experiments); **65 GUI tests passed, 1 baseline test deselected**
  (selection, conversion navigation/imports, status and inspection).
- Source Pyright was clean. Including older tests initially exposed a missing
  tests-directory search path; the final diagnostic configuration includes that
  path rather than changing test imports or suppressing diagnostics.
- Final Pyright: **0 errors, 0 warnings** for all changed source and test files,
  using the project interpreter and tests search path; Pylance diagnostics were
  unavailable. `git diff --check` passes. After the final browser restoration
  adjustment, the seven selection tests passed again (one baseline deselected).
- Final example audit was read-only: with `Representative Images/` simulated as
  ignored, discovery/inspection retain **7 inputs, all 2-channel, 0 problems**.
  No ignore file, settings or experiment data were changed in the example run.
- Guides updated: runs/settings, workflow responsibilities/API, developer index,
  and the earlier converted-exclusion implementation record.
- Remaining limitations: no native Windows host was available for attribute
  verification; existing hiding-helper behavior is reused and its invocation is
  tested. The unrelated pre-existing analysis-rebuild assertion remains failing.

## Reproducible regression gates

Run with the repository `.venv/bin/python -m pytest`:

```text
# Non-GUI: 172 passed
tests/input_selection tests/test_raw_input_check.py tests/test_reset_run.py
tests/workflows/experiments tests/test_experiment_exclusion.py
tests/test_integrity_api.py tests/test_artifact_check.py tests/test_pipeline.py
tests/test_run_roots.py tests/test_location_check.py
tests/test_master_artifact_choices.py tests/test_portable_experiments.py

# GUI: QT_QPA_PLATFORM=offscreen; 65 passed, 1 baseline deselected
tests/gui/test_conversion_navigation.py tests/gui/test_conversion_imports.py
tests/gui/test_file_status.py tests/gui/test_run_inspection.py
tests/gui/test_input_selection_browser.py tests/gui/test_browser_exclusion.py
-k 'not test_main_browser_toggle_and_analysis_rebuild'
```

The lines above are argument lists to one pytest invocation per group, with
`-q --tb=short`. Baseline confirmation used the original HEAD browser, window and
test in an isolated temporary process, without replacing working-tree files.
Pyright checked every changed Python file using Python 3.12, the repository
`.venv`, and the repository `src`/`tests` paths.

## Follow-up: channel and frame status refresh

- Fixed Channels using selected saved images (including excluded experiments)
  instead of the active run inventory. Channels now reports active run-wide
  labels, falling back to raw counts, and explicitly shows mixed channel counts.
  Browser selection no longer changes this status or the main channel choices.
- Frames already consumed the filtered raw report. Regression checks now verify
  both fields when ignoring/restoring presentation folders and excluding/restoring
  converted experiments with different channel and frame counts.
- Validation: **60 GUI tests passed** across input selection, channel choices,
  portable imports, run inspection and status. Pyright: **0 errors, 0 warnings**
  for the changed Python files. No user experiment data was modified.
