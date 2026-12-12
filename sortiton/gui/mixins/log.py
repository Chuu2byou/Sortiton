"""Result area, log view, footer and the open-* actions."""

from __future__ import annotations

import subprocess
from pathlib import Path
import tkinter as tk
from tkinter import ttk

from ... import config
from .. import design, translations as i18n
from ..common import ROW_FOOTER, ROW_LINE_BOTTOM, ROW_RESULT, _LOG_MAX_LINES, _LOG_TRIM_LINES
from ..log_history import line_marker
from ..design import (ACCENT, BACKGROUND, BORDER, GREEN, LOG_BG, LOG_TEXT, RED,
                      TEXT, TEXT_FAINT, TEXT_MUTED)
from ..panels import ResultPanel
from ..restore import RestoreWindow
from ..widgets import ProgressBar, RoundButton
from .base import GuiBase


class LogMixin(GuiBase):
    """Result area, log view, footer and the open-* actions."""

    @property
    def _log_history(self) -> list[str]:
        return self._history.lines()

    def _build_result_area(self) -> None:
        """Open the result and log only when needed; do not keep a permanent block."""
        self._result_area = tk.Frame(self.root, bg=BACKGROUND)
        self._result_area.grid(row=ROW_RESULT, column=0, sticky="nsew")
        self._result_area.columnconfigure(0, weight=1)
        self._result_area.rowconfigure(0, weight=1)

        self.result_panel = ResultPanel(self._result_area, i18n.t("gui.section.result"),
                                        i18n.t("gui.label.last_entries"), recent_lines=3)
        self.result_panel.grid(row=0, column=0, sticky="nsew")
        self._last_backup: Path | None = None
        last_kind = getattr(self, "_last_result_kind", None)
        last_values = getattr(self, "_last_result_values", None)
        if last_kind and last_values is not None:
            self._render_stats(last_kind, last_values)
        else:
            self._rebuild_result_header()
            # No run yet: keep the result area closed.
            self._result_area.grid_remove()

        view = tk.Frame(self._result_area, bg=LOG_BG, highlightthickness=1,
                        highlightbackground=BORDER, bd=0)
        self._log_view = view
        view.columnconfigure(0, weight=1)
        view.rowconfigure(1, weight=1)

        header = tk.Frame(view, bg=LOG_BG)
        header.grid(row=0, column=0, sticky="ew", padx=design.px(12),
                    pady=(design.px(10), design.px(6)))
        header.columnconfigure(1, weight=1)
        i18n.Label(header, text=i18n.t("gui.label.log").upper(), bg=LOG_BG, fg=TEXT_FAINT,
                 font=design.FONT_LABEL).grid(row=0, column=0, sticky="w")
        RoundButton(header, i18n.t("gui.button.back"), self._show_result_view,
                    style="quiet", height=28).grid(row=0, column=2, sticky="e")
        RoundButton(header, i18n.t("gui.button.clear"), self._clear_log, style="quiet",
                    height=28).grid(row=0, column=3, sticky="e", padx=(design.px(8), 0))

        frame = tk.Frame(view, bg=LOG_BG)
        frame.grid(row=1, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)

        self.logbox = tk.Text(frame, wrap="word", state="disabled", height=6, bg=LOG_BG,
                              fg=LOG_TEXT, insertbackground=TEXT, selectbackground=ACCENT,
                              relief="flat", bd=0, highlightthickness=0, font=design.FONT_MONO,
                              padx=design.px(12), pady=design.px(10), spacing1=1,
                              spacing3=1)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.logbox.yview,
                               style="Dark.Vertical.TScrollbar")
        self.logbox.configure(yscrollcommand=scroll.set)
        self.logbox.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        scroll.grid_remove()
        self._log_scroll = scroll
        self.logbox.bind("<Configure>", lambda _event: self._update_log_scrollbar())

        self.logbox.tag_configure("err", foreground=RED)
        self.logbox.tag_configure("ok", foreground=GREEN)
        self.logbox.tag_configure("info", foreground=ACCENT)
        self.logbox.tag_configure("dim", foreground=TEXT_MUTED)
        self._log_lines = 0

    def _update_log_scrollbar(self) -> None:
        """Keep the scrollbar beside the log and show it only when text overflows."""
        scroll = getattr(self, "_log_scroll", None)
        if scroll is None or not self.logbox.winfo_ismapped():
            return
        try:
            visible = self.logbox.yview()[1]
        except tk.TclError:
            return
        if visible < 0.999 and self._log_lines:
            scroll.grid()
        else:
            scroll.grid_remove()

    def _show_log_view(self) -> None:
        """Switch the result area to the full log and let it take the space."""
        self._result_area.grid()
        self.result_panel.grid_remove()
        self._log_view.grid(row=0, column=0, sticky="nsew")
        self._log_shown = True
        self._resize_result_area(self._log_height, weight=1)
        self.root.after_idle(self._update_log_scrollbar)
        self.logbox.see("end")

    def _show_result_view(self) -> None:
        """Switch back to the counters; keep the area closed if there is no result."""
        self._log_view.grid_remove()
        self.result_panel.grid(row=0, column=0, sticky="nsew")
        self._log_shown = False
        self._resize_result_area(self._result_height, weight=0)
        self._refresh_recent()

    def _resize_result_area(self, height: int, weight: int) -> None:
        """Open the result area only when a result or log exists."""
        has_result = bool(getattr(self, "_last_result_kind", None))
        if self._log_shown or has_result:
            self._result_area.grid()
            self.root.rowconfigure(ROW_RESULT, weight=weight, minsize=0)
        else:
            self._result_area.grid_remove()
            self.root.rowconfigure(ROW_RESULT, weight=0, minsize=0)

    def _refresh_recent(self) -> None:
        """Show the newest log lines in the result view (not while it is hidden)."""
        if self._log_shown or not hasattr(self, "result_panel"):
            return
        self.result_panel.set_recent(self._log_history)

    def _log_line(self, line: str = "") -> None:
        self._history.append(line)
        self._insert_log(line)
        self._refresh_recent()

    def _insert_log(self, line: str) -> None:
        marker = line_marker(line)

        self.logbox.configure(state="normal")
        if marker:
            self.logbox.insert("end", line + "\n", marker)
        else:
            self.logbox.insert("end", line + "\n")
        self._log_lines += 1
        if self._log_lines > _LOG_MAX_LINES:
            self.logbox.delete("1.0", f"{_LOG_TRIM_LINES + 1}.0")
            self._log_lines -= _LOG_TRIM_LINES
        self.logbox.see("end")
        self.logbox.configure(state="disabled")
        self.root.after_idle(self._update_log_scrollbar)

    def _replay_log(self) -> None:
        for line in self._log_history:
            self._insert_log(line)

    def _clear_log(self) -> None:
        self._history.clear()
        self._log_lines = 0
        self.logbox.configure(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.configure(state="disabled")
        self._update_log_scrollbar()
        self._refresh_recent()

    def _build_footer(self) -> None:
        """Bottom row: settings on the left, status and shortcuts on the right."""
        tk.Frame(self.root, bg=BORDER, height=1).grid(row=ROW_LINE_BOTTOM, column=0,
                                                      sticky="ew")
        footer = tk.Frame(self.root, bg=BACKGROUND)
        footer.grid(row=ROW_FOOTER, column=0, sticky="ew",
                    pady=(design.px(8), design.px(design.SPACE_M)))
        # Place flexible space between settings and the status group so the
        # status indicator stays on the right at every window width.
        footer.columnconfigure(1, weight=1)
        self._footer = footer

        left_buttons = tk.Frame(footer, bg=BACKGROUND)
        left_buttons.grid(row=0, column=0, sticky="w")
        self._settings_button = RoundButton(left_buttons,
                                            "⚙  " + i18n.t("gui.button.settings"),
                                            self._open_preferences, style="normal",
                                            height=30)
        self._settings_button.grid(row=0, column=0, sticky="w")
        self._custom_rules_button = RoundButton(
            left_buttons, i18n.t("gui.button.custom_rules"), self._rules_editor,
            style="normal", height=30)
        self._custom_rules_button.grid(row=0, column=1, sticky="w",
                                       padx=(design.px(6), 0))

        self._state_dot = tk.Canvas(footer, width=design.px(12), height=design.px(12),
                                    bg=BACKGROUND, highlightthickness=0, bd=0)
        self._state_dot.grid(row=0, column=2, sticky="e")
        self._set_state(TEXT_MUTED)

        status = tk.Label(footer, textvariable=self.status_var, bg=BACKGROUND, fg=TEXT_MUTED,
                          font=design.FONT_SMALL)
        status.grid(row=0, column=3, sticky="e", padx=(design.px(8), 0))
        i18n.subscribe(status, "status", self.status_var.refresh)
        progress_holder = tk.Frame(footer, bg=BACKGROUND)
        progress_holder.grid(row=0, column=4, sticky="e",
                             padx=(design.px(16), 0))
        self.progress = ProgressBar(progress_holder, width=220)
        self.progress.grid(row=0, column=0, sticky="w")
        self.progress_label = tk.Label(footer, text="", bg=BACKGROUND, fg=TEXT_FAINT,
                                       font=design.FONT_SMALL)
        self.progress_label.grid(row=0, column=5, sticky="e",
                                 padx=(design.px(12), 0))

        self._cancel_button = RoundButton(footer, i18n.t("gui.button.cancel"),
                                          self._cancel_run, style="normal", height=30)
        self._cancel_button.grid(row=0, column=6, sticky="e",
                                 padx=(design.px(design.SPACE_M), 0))
        self._cancel_button.grid_remove()

        undo_button = RoundButton(footer, i18n.t("gui.button.undo"),
                                  self._open_restore, style="normal", height=30)
        undo_button.grid(row=0, column=7, sticky="e", padx=(design.px(6), 0))
        self._footer_undo = undo_button
        logs_button = RoundButton(footer, i18n.t("gui.button.open_logs"),
                                  self._open_logs, style="quiet", height=30)
        logs_button.grid(row=0, column=8, sticky="e", padx=(design.px(6), 0))
        self._footer_logs = logs_button
        footer.bind("<Configure>", self._fit_footer, add="+")
        self.progress_label.bind("<Configure>", self._fit_footer, add="+")
        self._apply_minsize()
        self.root.after_idle(self._fit_footer)
        self.root.after_idle(self._apply_minsize)

    def _fit_footer(self, event=None) -> None:
        """Hide shortcuts when there is not enough room in the footer.

        Keep settings, status and progress visible. Hide shortcuts in this
        order: logs, then undo. Nothing can extend beyond the window edge.
        """
        footer = getattr(self, "_footer", None)
        if footer is None:
            return
        width = footer.winfo_width()
        if width <= 1:
            return
        links = [("logs", getattr(self, "_footer_logs", None), design.px(6)),
                 ("undo", getattr(self, "_footer_undo", None), 0)]
        cancel = getattr(self, "_cancel_button", None)
        total = 0
        for child in footer.winfo_children():
            if child is cancel and not child.winfo_manager():
                continue
            total += child.winfo_reqwidth()
        total += design.px(72)

        show = {name: True for name, _button, _extra in links}
        for name, button, extra in links:
            if total <= width or button is None:
                continue
            total -= button.winfo_reqwidth() + extra
            show[name] = False

        for name, button, _extra in links:
            if button is None:
                continue
            if show[name] and not button.winfo_manager():
                button.grid()
            elif not show[name] and button.winfo_manager():
                button.grid_remove()

    def _set_state(self, colour: str) -> None:
        """Colour the small dot in the status bar (idle / busy / problem)."""
        try:
            self._state_dot.delete("all")
            self._state_dot.create_oval(2, 2, 10, 10, fill=colour, outline="")
        except tk.TclError:
            pass

    def _rebuild_result_header(self, backup: str = "", export_dir: str = "") -> None:
        """Buttons of the result card: log details, the export, the backup."""
        if getattr(self, "_last_result_kind", None) and not self._log_shown:
            # Show the result area only when a result is available.
            self._result_area.grid()
            self.root.rowconfigure(ROW_RESULT, weight=0, minsize=0)
        for child in self.result_panel.header_right.winfo_children():
            child.destroy()
        RoundButton(self.result_panel.header_right, i18n.t("gui.button.details"),
                    self._show_log_view, style="quiet", height=28).pack(side="right")
        if export_dir:
            RoundButton(self.result_panel.header_right, i18n.t("gui.button.open_export"),
                        self._open_last, style="quiet", height=28).pack(
                            side="right", padx=(0, design.px(8)))
            RoundButton(self.result_panel.header_right, i18n.t("gui.button.copy_prompt"),
                        self._copy_prompt, style="quiet", height=28).pack(
                            side="right", padx=(0, design.px(8)))
        if backup:
            self._last_backup = Path(backup)
            RoundButton(self.result_panel.header_right, i18n.t("gui.button.open_backup"),
                        self._open_backup, style="quiet", height=28).pack(
                            side="right", padx=(0, design.px(8)))

    def _copy_prompt(self) -> None:
        """Put ``00_prompt.md`` of the last export on the clipboard."""
        outdir = (getattr(self, "_last_result_values", None) or {}).get("outdir")
        if not outdir:
            return
        try:
            text = (Path(outdir) / "00_prompt.md").read_text(encoding="utf-8")
        except OSError:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def _xdg_open(self, path: Path) -> None:
        """Hand a file or folder to the desktop - no output, no waiting."""
        try:
            subprocess.Popen(["xdg-open", str(path)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def _open_last(self) -> None:
        if self.last_path and self.last_path.is_dir():
            self._xdg_open(self.last_path)

    def _open_logs(self) -> None:
        if config.current_paths().log_dir.is_dir():
            self._xdg_open(config.current_paths().log_dir)

    def _open_backup(self) -> None:
        if self._last_backup and self._last_backup.is_dir():
            self._xdg_open(self._last_backup)

    def _open_restore(self, preselect: Path | None = None) -> None:
        """Undo window: pick a journal, check the plan, then undo the run."""
        if self.running:
            return
        if self._restore_window is not None:
            try:
                if self._restore_window.winfo_exists():
                    self._restore_window.lift()
                    self._restore_window.focus_set()
                    return
            except tk.TclError:
                pass
            self._restore_window = None
        window = RestoreWindow(self.root, self._run_restore, self.var_backup,
                               preselect=preselect)
        self._restore_window = window
        window.bind("<Destroy>", self._restore_closed, add="+")

    def _restore_closed(self, event) -> None:
        """Forget the undo window once it is really gone."""
        if self._restore_window is not None and event.widget is self._restore_window:
            self._restore_window = None
