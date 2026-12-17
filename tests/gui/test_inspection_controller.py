"""Responsive inspection scheduling and browser notification boundaries."""

from collections.abc import Callable
from pathlib import Path
from threading import Event, Timer, get_ident
from time import monotonic

import pytest
from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest

from fisch.gui.main_window.inspection import RunInspection
from fisch.gui.main_window.inspection_controller import InspectionController
from fisch.gui.main_window.run_browser import RunDirectoryBrowser
from fisch.gui.main_window.window import FischMainWindow
from fisch.gui.settings import SettingsAdapter
from fisch.gui.theme import get_application


def _wait(condition: Callable[[], bool], timeout: float = 4) -> None:
    """
    Keep the GUI event loop responsive while awaiting a bounded condition.
    """
    deadline = monotonic() + timeout
    while not condition() and monotonic() < deadline:
        QTest.qWait(10)
    assert condition(), 'GUI inspection did not settle.'


def test_worker_is_background_and_superseded_request_is_discarded() -> None:
    """
    Deliver only the newest queued request while timers run during active inspection.
    """
    get_application()
    controller = InspectionController()
    release, started = Event(), Event()
    threads: list[int] = []
    published: list[RunInspection] = []
    queued: list[str] = []
    ticks: list[bool] = []
    first, latest = RunInspection(size=1), RunInspection(size=3)
    controller.ready.connect(published.append)

    def slow() -> RunInspection:
        """
        Hold background work until the GUI has processed other events.
        """
        threads.append(get_ident())
        started.set()
        assert release.wait(3)
        return first

    def middle() -> RunInspection:
        """
        Fail if a superseded pending request is executed.
        """
        queued.append('middle')
        return RunInspection(size=2)

    try:
        controller.request(slow)
        _wait(started.is_set)
        QTimer.singleShot(0, lambda: ticks.append(True))
        controller.request(middle)
        controller.request(lambda: latest)
        _wait(lambda: bool(ticks))
        assert threads == [threads[0]] and threads[0] != get_ident()
        release.set()
        _wait(lambda: not controller.is_busy)
        assert published == [latest]
        assert not queued
    finally:
        release.set()
        controller.close()


def test_cancel_and_suspend_prevent_old_run_results() -> None:
    """
    Invalidate the active run's result and defer the next request while suspended.
    """
    get_application()
    controller = InspectionController()
    started, release = Event(), Event()
    published: list[RunInspection] = []
    controller.ready.connect(published.append)

    def old_run() -> RunInspection:
        """
        Return a result belonging to a cancelled inspection generation.
        """
        started.set()
        assert release.wait(3)
        return RunInspection(size=1)

    try:
        controller.request(old_run)
        _wait(started.is_set)
        controller.cancel_pending()
        controller.suspend(True)
        next_run = RunInspection(size=2)
        controller.request(lambda: next_run)
        release.set()
        QTest.qWait(200)
        assert not published
        controller.suspend(False)
        _wait(lambda: not controller.is_busy)
        assert published == [next_run]
    finally:
        release.set()
        controller.close()


def test_close_joins_worker_and_ignores_queued_requests() -> None:
    """
    Finish background work before controller teardown without publishing stale data.
    """
    get_application()
    controller = InspectionController()
    started, release, completed = Event(), Event(), Event()
    published: list[RunInspection] = []
    controller.ready.connect(published.append)

    def inspect() -> RunInspection:
        """
        Record worker completion so close must demonstrably wait for it.
        """
        started.set()
        assert release.wait(3)
        completed.set()
        return RunInspection()

    controller.request(inspect)
    _wait(started.is_set)
    timer = Timer(.05, release.set)
    timer.start()
    try:
        controller.close()
        assert completed.is_set()
        controller.request(lambda: RunInspection(size=5))
        QTest.qWait(150)
        assert not controller.is_busy and not published
    finally:
        release.set()
        timer.join()
        controller.close()


def test_browser_ignores_decorations_and_batches_filesystem_changes(tmp_path: Path) -> None:
    """
    Report real additions while avoiding feedback loops from integrity status colours.
    """
    get_application()
    (tmp_path / 'existing.tif').write_bytes(b'header placeholder')
    browser = RunDirectoryBrowser()
    hints: list[tuple[Path, ...]] = []
    browser.files_changed.connect(hints.append)
    browser.set_root(tmp_path)
    browser.show()
    try:
        existing = tmp_path / 'existing.tif'
        _wait(lambda: browser.model.index(str(existing)).isValid())
        QTest.qWait(200)
        hints.clear()
        index = browser.model.index(str(existing))
        roles = [int(Qt.ItemDataRole.ForegroundRole), int(Qt.ItemDataRole.DecorationRole), int(Qt.ItemDataRole.ToolTipRole)]
        browser.model.dataChanged.emit(index, index, roles)
        QTest.qWait(150)
        assert not hints
        (tmp_path / 'new1.tif').write_bytes(b'placeholder')
        (tmp_path / 'new2.tif').write_bytes(b'placeholder')
        _wait(lambda: bool(hints))
        assert hints == [(tmp_path,)]
    finally:
        browser.close()
        browser.deleteLater()
        QTest.qWait(10)


@pytest.mark.usefixtures('inline_inspection_dialogs')
def test_sync_matches_full_report_and_reuses_unchanged_integrity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Keep Sync alongside Full Report and avoid scientific inspection without changes.
    """
    get_application()
    adapter = SettingsAdapter()
    adapter.run_dir = str(tmp_path)
    window = FischMainWindow(adapter)
    window.show()
    try:
        _wait(lambda: not window._populating_settings and not window._inspection_controller.is_busy)
        assert window.sync_button.font() == window.report_button.font()
        assert window.sync_button.styleSheet() == window.report_button.styleSheet()
        assert window.sync_button.size() == window.report_button.size()
        layout = window.run_browser.title_layout
        assert layout.indexOf(window.sync_button) == layout.indexOf(window.report_button) + 1

        def unexpected(*args: object, **kwargs: object) -> None:
            """
            Reject full scientific reinspection of a completely unchanged run.
            """
            pytest.fail('Unchanged Sync repeated scientific inspection.')

        monkeypatch.setattr('fisch.integrity.api.inspect_run', unexpected)
        assert window.sync_button.isEnabled()
        window.sync_button.click()
        _wait(lambda: not window._populating_settings and not window._inspection_controller.is_busy)
        assert window.sync_button.isEnabled()
    finally:
        window.close()
        window.deleteLater()
        QTest.qWait(10)


@pytest.mark.usefixtures('inline_inspection_dialogs')
def test_draft_refresh_keeps_pending_external_changes(tmp_path: Path) -> None:
    """
    Do not lose a new acquisition when a later settings edit replaces queued work.
    """
    import numpy as np
    import tifffile
    from fisch.environment.constant import StepName
    get_application()
    adapter = SettingsAdapter()
    adapter.run_dir = str(tmp_path)
    window = FischMainWindow(adapter)
    try:
        _wait(lambda: not window._populating_settings and not window._inspection_controller.is_busy)
        window.run_browser.files_changed.disconnect(window._external_files_changed)
        source = tmp_path / 'new.tif'
        tifffile.imwrite(source, np.ones((8, 8), dtype=np.uint16), photometric='minisblack')
        window._external_files_changed((source,))
        adapter.set_field_value(StepName.BG_SUB, 'sigma', 2.0)
        window._update_run_button_text()
        _wait(lambda: not window._populating_settings and not window._inspection_controller.is_busy)
        assert window._raw_input_report is not None
        assert source in window._raw_input_report.channel_counts
        assert window._inspection_config['bg_sub']['params']['sigma'] == 2.0
    finally:
        window.close()
        window.deleteLater()
        QTest.qWait(10)


@pytest.mark.usefixtures('inline_inspection_dialogs')
def test_pending_full_sync_cannot_be_narrowed_by_browser_hint(tmp_path: Path) -> None:
    """
    Discover an unhinted acquisition when a later browser event follows manual Sync.
    """
    import numpy as np
    import tifffile
    get_application()
    adapter = SettingsAdapter()
    adapter.run_dir = str(tmp_path)
    window = FischMainWindow(adapter)
    try:
        _wait(lambda: not window._populating_settings and not window._inspection_controller.is_busy)
        window.run_browser.files_changed.disconnect(window._external_files_changed)
        sources = (tmp_path / 'hinted.tif', tmp_path / 'unhinted.tif')
        for source in sources:
            tifffile.imwrite(source, np.ones((8, 8), dtype=np.uint16), photometric='minisblack')
        window._sync_run_status()
        window._external_files_changed((sources[0],))
        _wait(lambda: not window._populating_settings and not window._inspection_controller.is_busy)
        assert window._raw_input_report is not None
        assert set(window._raw_input_report.channel_counts) == set(sources)
    finally:
        window.close()
        window.deleteLater()
        QTest.qWait(10)


@pytest.mark.usefixtures('inline_inspection_dialogs')
def test_failed_refresh_remains_visible_until_success(tmp_path: Path) -> None:
    """
    Keep an inspection failure visible across browser selection and clear it on Sync.
    """
    get_application()
    adapter = SettingsAdapter()
    adapter.run_dir = str(tmp_path)
    window = FischMainWindow(adapter)
    try:
        _wait(lambda: not window._populating_settings and not window._inspection_controller.is_busy)
        window._inspection_failed('Synthetic read failure')
        window._selection_status_changed(tmp_path)
        assert window.file_status_label.text().startswith('Refresh needed')
        assert 'Synthetic read failure' in window.file_status_label.toolTip()
        window._sync_run_status()
        _wait(lambda: not window._populating_settings and not window._inspection_controller.is_busy)
        assert 'Refresh needed' not in window.file_status_label.text()
        assert 'Synthetic read failure' not in window.file_status_label.toolTip()
    finally:
        window.close()
        window.deleteLater()
        QTest.qWait(10)
