"""Run one core operation in a worker thread and report back via signals.

The worker uses the same :class:`sortiton.output.RunContext` as the rest of
the application, so log lines, progress, plan events and counters arrive
unchanged.
Qt delivers the signals to the GUI thread automatically (queued connection).
"""

from __future__ import annotations

import threading
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QObject, Signal

from .. import config, i18n, journal, output
from ..cancel import CancelToken, Cancelled
from ..tasks import cmd_scan


class TaskRunner(QObject):
    """One run at a time; the window connects to the signals."""

    log = Signal(str)
    progress = Signal(int, int, str)
    plan = Signal(object)
    stats = Signal(str, object)
    finished = Signal(int)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.running = False
        self.cancel_token: CancelToken | None = None
        self.last_path: Path | None = None
        self._thread: threading.Thread | None = None

    def start(self, description: str, function, args,
              last_path: str | Path) -> bool:
        """Start ``function(args)``; returns False while another run is active."""
        if self.running:
            return False
        self.running = True
        self.cancel_token = CancelToken()
        args.cancel = self.cancel_token
        self.last_path = Path(last_path).expanduser()

        context = output.RunContext(
            logger=self.log.emit,
            progress_sink=lambda i, n, text: self.progress.emit(i, n, text),
            plan_sink=self.plan.emit,
            stats_sink=lambda kind, values: self.stats.emit(kind, values),
            paths=config.current_paths(),
        )

        def worker() -> None:
            def run() -> int:
                rc = 99
                try:
                    log_file = output.open_log_file(f"{description} · {self.last_path}")
                    if log_file:
                        output.message(i18n.t("gui.log.log_file", path=log_file))
                    if getattr(args, "apply", False) and journal.enabled():
                        if log_file is None or journal.open_for(log_file) is None:
                            output.message(i18n.t("journal.error.open"))
                            return 2
                    rc = function(args)
                except Cancelled:
                    output.message(i18n.t("task.cancelled"))
                    rc = 130
                except Exception:
                    output.message(i18n.t("gui.log.error", text=traceback.format_exc()))
                    rc = 99
                finally:
                    journal.close()
                    output.close_log_file(rc)
                return rc

            report = context.execute(run)
            self.running = False
            self.finished.emit(report.returncode)

        self._thread = threading.Thread(target=worker, daemon=True)
        self._thread.start()
        return True

    def cancel(self) -> None:
        """Ask the running task to stop at its next check point."""
        if self.cancel_token is not None:
            self.cancel_token.cancel()

    def wait(self, timeout: float) -> bool:
        """Wait for the worker to finish; return True once it has stopped."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
            return not thread.is_alive()
        return not self.running


class ScanRunner(QObject):
    """Count files, albums and artists of a folder without touching the log."""

    stats = Signal(str, object)
    finished = Signal(int, int)
    error = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.running = False
        self.cancel_token: CancelToken | None = None
        self._thread: threading.Thread | None = None
        self.scan_id = 0

    def start(self, folder: str) -> bool:
        """Start the scan; returns False while another scan is active."""
        if self.running:
            return False
        self.running = True
        self.cancel_token = CancelToken()
        token = self.cancel_token
        self.scan_id += 1
        scan_id = self.scan_id

        context = output.RunContext(
            stats_sink=lambda kind, values: self.stats.emit(kind, values),
            log_to_file=False,
            paths=config.current_paths(),
        )

        def worker() -> None:
            def scan() -> int:
                try:
                    return cmd_scan(SimpleNamespace(folder=folder, cancel=token))
                except Cancelled:
                    return 130
                except Exception as caught:  # noqa: BLE001
                    self.error.emit(
                        "".join(traceback.format_exception(
                            type(caught), caught, caught.__traceback__))
                    )
                    return 99

            report = context.execute(scan)
            self.running = False
            self.finished.emit(scan_id, report.returncode)

        self._thread = threading.Thread(target=worker, daemon=True)
        self._thread.start()
        return True

    def cancel(self) -> None:
        """Stop the scan at its next check point."""
        if self.cancel_token is not None:
            self.cancel_token.cancel()

    def wait(self, timeout: float) -> bool:
        """Wait for the folder scan to finish."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
            return not thread.is_alive()
        return not self.running


#: Most fingerprint requests kept while one is running; older ones are dropped.
MAX_PENDING_FINGERPRINTS = 16


class FingerprintRunner(QObject):
    """Compute folder and file fingerprints off the GUI thread.

    The window asks for a fingerprint on every keystroke in a path field.
    Walking a library with tens of thousands of files there made typing lag by
    hundreds of milliseconds, so the walk runs in one background thread and
    reports back through a signal.  Requests are coalesced per key: a burst of
    keystrokes costs one walk per distinct path, not one per character.
    """

    done = Signal(str, str, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._pending: dict[tuple[str, str], object] = {}
        #: Key the worker is computing right now; requests for it are coalesced.
        self._active_key: tuple[str, str] | None = None
        #: Newest result per key, readable without waiting for the signal.
        self._results: dict[tuple[str, str], str] = {}
        self._thread: threading.Thread | None = None
        self._stopped = False

    def request(self, kind: str, path: str, compute) -> bool:
        """Queue one computation; False when that key is already queued."""
        key = (kind, path)
        with self._lock:
            if self._stopped or key in self._pending or key == self._active_key:
                return False
            while len(self._pending) >= MAX_PENDING_FINGERPRINTS:
                self._pending.pop(next(iter(self._pending)))
            self._pending[key] = compute
            if self._thread is not None and self._thread.is_alive():
                return True
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            return True

    def _run(self) -> None:
        while True:
            with self._lock:
                if self._stopped or not self._pending:
                    self._thread = None
                    return
                # Newest first: the path the user is typing now matters most.
                (kind, path), compute = self._pending.popitem()
                self._active_key = (kind, path)
            try:
                value = compute(path)
            except Exception:  # noqa: BLE001 - a fingerprint must never crash the window
                value = "-"
            with self._lock:
                self._active_key = None
                if self._stopped:
                    self._thread = None
                    return
                self._results[(kind, path)] = value
            self.done.emit(kind, path, value)

    def result(self, kind: str, path: str) -> str | None:
        """The last computed value for one key, or ``None`` before the first."""
        with self._lock:
            return self._results.get((kind, path))

    def stop(self) -> None:
        """Drop queued work; the running walk finishes and is then ignored."""
        with self._lock:
            self._stopped = True
            self._pending.clear()
            self._active_key = None
            self._results.clear()

    def wait(self, timeout: float) -> bool:
        """Wait for the background walk to finish; True once it has stopped."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
            return not thread.is_alive()
        return True

    def wait_idle(self, timeout: float) -> bool:
        """Wait until no request is queued or running; True when it is idle."""
        deadline = time.monotonic() + timeout
        while True:
            with self._lock:
                thread = self._thread
                busy = bool(self._pending) or (thread is not None and thread.is_alive())
            if not busy:
                return True
            if time.monotonic() >= deadline:
                return False
            if thread is not None:
                thread.join(min(0.05, max(0.0, deadline - time.monotonic())))


__all__ = ["FingerprintRunner", "ScanRunner", "TaskRunner"]
