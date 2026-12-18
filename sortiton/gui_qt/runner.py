"""Run one core operation in a worker thread and report back via signals.

The worker uses the same :class:`sortiton.output.RunContext` as the rest of
the application, so log lines, progress, plan events and counters arrive
unchanged.
Qt delivers the signals to the GUI thread automatically (queued connection).
"""

from __future__ import annotations

import threading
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


__all__ = ["ScanRunner", "TaskRunner"]
