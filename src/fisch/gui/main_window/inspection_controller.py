"""Schedule read-only inspections without blocking routine GUI updates."""

from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from fisch.gui.file_management.tasks import FileTaskWorker
from .inspection import RunInspection


class InspectionController(QObject):
    """
    Batch requests, discard superseded results and finish workers on shutdown.
    """

    ready = Signal(object)
    failed = Signal(str)
    busy_changed = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        """
        Keep one background inspection and at most one newer request.
        """
        super().__init__(parent)
        self._worker: FileTaskWorker | None = None
        self._pending: Callable[[], RunInspection] | None = None
        self._sequence = 0
        self._active_sequence = 0
        self._suspended = False
        self._closed = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._start)

    @property
    def is_busy(self) -> bool:
        """
        Report a queued or active inspection.
        """
        return self._worker is not None or self._pending is not None

    def request(self, action: Callable[[], RunInspection]) -> None:
        """
        Queue the newest immutable request and keep any active worker isolated.
        """
        if self._closed:
            return
        self._sequence += 1
        self._pending = action
        self.busy_changed.emit(True)
        if self._worker is None and not self._suspended:
            self._timer.start()

    def cancel_pending(self) -> None:
        """
        Invalidate old results when switching runs or entering processing.
        """
        self._sequence += 1
        self._pending = None
        self._timer.stop()
        if self._worker is None:
            self.busy_changed.emit(self.is_busy)

    def suspend(self, suspended: bool) -> None:
        """
        Defer new work while a modal baseline or the pipeline owns the run.
        """
        self._suspended = suspended
        if suspended:
            self._timer.stop()
        elif self._pending is not None and self._worker is None:
            self._timer.start()

    def wait_for_current(self) -> None:
        """
        Allow an explicit background reconciliation to follow active work safely.
        """
        worker = self._worker
        if worker is not None:
            worker.wait()

    def close(self) -> None:
        """
        Join outstanding read-only work before destroying its owning window.
        """
        self._closed = True
        self.cancel_pending()
        worker = self._worker
        if worker is not None:
            worker.wait()
            self._worker = None
            worker.deleteLater()

    @Slot()
    def _start(self) -> None:
        """
        Start one request using the existing shared file-task worker.
        """
        if self._closed or self._suspended or self._worker is not None or self._pending is None:
            return
        action, self._pending = self._pending, None
        self._active_sequence = self._sequence
        worker = FileTaskWorker(action, self)
        self._worker = worker
        worker.finished.connect(self._finished)
        worker.start()

    @Slot()
    def _finished(self) -> None:
        """
        Publish only current results and then schedule any accumulated request.
        """
        worker = self._worker
        if worker is None:
            return
        worker.wait()
        self._worker = None
        if not self._closed and self._active_sequence == self._sequence:
            if worker.error is not None:
                self.failed.emit(str(worker.error))
            else:
                self.ready.emit(worker.result)
        worker.deleteLater()
        if self._pending is not None and not self._suspended:
            self._timer.start()
        else:
            self.busy_changed.emit(self.is_busy)
