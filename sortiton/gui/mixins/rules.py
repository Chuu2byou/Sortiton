"""Rules card and the rules editor."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ... import config, rules
from .. import translations as i18n
from ...fileops import atomic_write_text
from .. import design
from ..confirm import ask_choice
from ..design import (ACCENT, BACKGROUND, BORDER, CARD, GREEN, LOG_BG, LOG_TEXT,
                      TEXT, TEXT_MUTED, YELLOW)
from ..dialogs import _ask_yes_no, _show_error
from ..widgets import Pill, RoundButton
from .base import GuiBase


class RulesMixin(GuiBase):
    """Rules card and the rules editor."""

    def _log_rules(self, prefix: str) -> None:
        """Reload the rules; update the log and the "active rules" card."""
        warnings = rules.load_custom_rules()
        for warning in warnings:
            self._log_line(i18n.t("gui.log.rule_warning", text=warning))
        summary = rules.rules_summary()
        if summary or warnings:
            self._log_line(i18n.t("gui.log.rules", prefix=prefix,
                                  summary=summary or i18n.t("gui.log.no_rules"),
                                  file=config.current_paths().rules_file.name))
        self._refresh_rules_card(len(warnings))

    def _refresh_rules_card(self, warnings: int = 0) -> None:
        """Show which rules are active - read from the file, not as prose."""
        pills = getattr(self, "_rules_pills", None)
        if pills is None:
            return
        for child in pills.winfo_children():
            child.destroy()

        status = rules.rules_status()
        own = [("gui.pill.artist", status["artist"]), ("gui.pill.regex", status["regex"]),
               ("gui.pill.genre", status["genre"]),
               ("gui.pill.protected", status["protected"])]
        shown = 0
        for key, count in own:
            if count:
                Pill(pills, i18n.t(key, count=count), GREEN)
                shown += 1
        if not shown:
            i18n.Label(pills, text=i18n.t("gui.pill.none"), bg=CARD, fg=TEXT_MUTED,
                     font=design.FONT_SMALL)

        if warnings:
            Pill(pills, i18n.t("gui.pill.warnings", count=warnings), YELLOW)
        self._layout_rule_pills()
        self.root.after_idle(self._refresh_content_layout)

    def _layout_rule_pills(self, _event=None) -> None:
        """Wrap rule badges to the available card width instead of clipping them."""
        pills = getattr(self, "_rules_pills", None)
        if pills is None:
            return
        width = pills.winfo_width()
        if width <= 1:
            return
        children = pills.winfo_children()
        if not children:
            return

        gap = design.px(8)
        row_height = max(child.winfo_reqheight() for child in children)
        x = 0
        y = 0
        for child in children:
            child_width = child.winfo_reqwidth()
            if x and x + child_width > width:
                x = 0
                y += row_height + gap
            child.place(x=x, y=y)
            x += child_width + gap
        pills.configure(height=y + row_height)

    def _rules_editor(self, prefill: str | None = None, restored: bool = False) -> None:
        """Small editor window for my_rules.ini."""
        if self._rules_window is not None:
            try:
                if self._rules_window.winfo_exists():
                    self._rules_window.lift()
                    self._rules_window.focus_set()
                    if prefill is not None:
                        current = self._rules_text.get("1.0", "end-1c") \
                            if self._rules_text is not None else ""
                        if current.strip() and not _ask_yes_no(
                                i18n.t("gui.rules.confirm_replace.title"),
                                i18n.t("gui.rules.confirm_replace.text")):
                            return
                        self._set_editor_text(prefill)
                        self._set_rules_status(i18n.t("gui.rules.status.prefilled"), YELLOW)
                    return
            except tk.TclError:
                pass
            self._rules_window = None

        window = tk.Toplevel(self.root)
        self._rules_window = window
        i18n.bind_title(window, i18n.t("gui.rules.editor.title"))
        window.configure(bg=BACKGROUND)
        window.transient(self.root)
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        width = min(design.px(1080), max(screen_width - design.px(48), design.px(720)))
        height = min(design.px(780), max(screen_height - design.px(80), design.px(520)))
        x = max(self.root.winfo_rootx() + (self.root.winfo_width() - width) // 2, 0)
        y = max(self.root.winfo_rooty() + (self.root.winfo_height() - height) // 2, 0)
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.minsize(min(design.px(760), width), min(design.px(520), height))
        window.columnconfigure(0, weight=1)
        window.rowconfigure(1, weight=1)

        header = tk.Frame(window, bg=BACKGROUND)
        header.grid(row=0, column=0, sticky="ew", padx=design.px(20),
                    pady=(design.px(16), design.px(8)))
        i18n.Label(header, text=i18n.t("gui.rules.editor.heading"), font=design.FONT_SECTION,
                 bg=BACKGROUND, fg=TEXT).grid(row=0, column=0, sticky="w")
        i18n.Label(header, text=i18n.t("gui.rules.editor.hint", path=config.current_paths().rules_file),
                 font=design.FONT_SMALL, bg=BACKGROUND, fg=TEXT_MUTED,
                 wraplength=design.px(800), justify="left").grid(
                     row=1, column=0, sticky="w", pady=(design.px(2), 0))

        frame = tk.Frame(window, bg=LOG_BG, highlightthickness=1,
                         highlightbackground=BORDER, bd=0)
        frame.grid(row=1, column=0, sticky="nsew", padx=design.px(20))
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)

        self._rules_text = tk.Text(frame, wrap="none", undo=True, bg=LOG_BG, fg=LOG_TEXT,
                                   insertbackground=TEXT, selectbackground=ACCENT,
                                   relief="flat", bd=0, highlightthickness=0,
                                   font=design.FONT_MONO, padx=design.px(12),
                                   pady=design.px(10))
        y_scroll = ttk.Scrollbar(frame, orient="vertical", command=self._rules_text.yview,
                                 style="Dark.Vertical.TScrollbar")
        x_scroll = ttk.Scrollbar(frame, orient="horizontal", command=self._rules_text.xview,
                                 style="Dark.Horizontal.TScrollbar")
        self._rules_text.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        self._rules_text.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")

        disk_text = self._read_rules_file() or ""
        self._rules_disk_text = disk_text
        content = prefill if prefill is not None else disk_text
        generated_template = not content.strip() and prefill is None
        if generated_template:
            content = rules.rules_template()
        self._rules_text.insert("1.0", content)
        if generated_template:
            # The template is a starting point, not an unsaved user change.
            self._rules_disk_text = content

        footer = tk.Frame(window, bg=BACKGROUND)
        footer.grid(row=2, column=0, sticky="ew", padx=design.px(20),
                    pady=(design.px(10), design.px(16)))
        footer.columnconfigure(0, weight=1)
        self._rules_status = tk.StringVar(value="")
        self._rules_status_label = i18n.Label(footer, textvariable=self._rules_status,
                                            bg=BACKGROUND, fg=TEXT_MUTED,
                                            font=design.FONT_SMALL)
        self._rules_status_label.grid(row=0, column=0, sticky="w")
        if prefill is not None and not restored:
            self._set_rules_status(i18n.t("gui.rules.status.prefilled"), YELLOW)

        buttons = tk.Frame(footer, bg=BACKGROUND)
        buttons.grid(row=1, column=0, sticky="e", pady=(design.px(10), 0))
        RoundButton(buttons, i18n.t("gui.button.insert_template"), self._insert_template,
                    style="quiet", height=34).pack(side="left")
        RoundButton(buttons, i18n.t("gui.button.reload"), self._reload_rules,
                    style="quiet", height=34).pack(side="left", padx=(design.px(8), 0))
        RoundButton(buttons, i18n.t("gui.button.system_editor"), self._open_system_editor,
                    style="quiet", height=34).pack(side="left", padx=(design.px(8), 0))
        RoundButton(buttons, i18n.t("gui.button.cancel"), self._close_rules_editor,
                    style="normal", height=34).pack(side="left", padx=(design.px(8), 0))
        RoundButton(buttons, i18n.t("gui.button.save"), self._save_rules,
                    style="primary", height=34).pack(side="left", padx=(design.px(8), 0))

        window.protocol("WM_DELETE_WINDOW", self._close_rules_editor)
        window.bind("<Escape>", lambda _e: self._close_rules_editor())
        window.bind("<Control-s>", lambda _e: self._save_rules())

    def _set_rules_status(self, text: str, colour: str | None = None) -> None:
        if self._rules_status is not None:
            self._rules_status.set(text)
            if self._rules_status_label is not None:
                variable = self._rules_status
                callback = (lambda: variable.set(i18n.resolve(text))) \
                    if isinstance(text, i18n.Text) else None
                i18n.subscribe(self._rules_status_label, "status", callback)
        if self._rules_status_label is not None:
            try:
                self._rules_status_label.configure(
                    fg=TEXT_MUTED if colour is None else colour)
            except tk.TclError:
                pass

    def _set_editor_text(self, text: str) -> None:
        """Replace the whole rules editor content with ``text``."""
        if self._rules_text is None:
            return
        self._rules_text.delete("1.0", "end")
        self._rules_text.insert("1.0", text)

    def _read_rules_file(self) -> str | None:
        """Current file content, or None when it is missing/unreadable."""
        try:
            return config.current_paths().rules_file.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return None

    def _editor_content(self) -> str:
        """The text currently in the rules editor."""
        if self._rules_text is None:
            return ""
        try:
            return self._rules_text.get("1.0", "end-1c")
        except tk.TclError:
            return ""

    def _editor_dirty(self) -> bool:
        """True when the editor differs from the last loaded/saved content."""
        return self._editor_content().rstrip() != getattr(
            self, "_rules_disk_text", "").rstrip()

    def _close_rules_editor(self) -> None:
        """Close the editor, asking first when unsaved changes would be lost."""
        window = self._rules_window
        if window is None:
            return
        if self._editor_dirty() and not _ask_yes_no(
                i18n.t("gui.rules.confirm_discard.title"),
                i18n.t("gui.rules.confirm_discard.text")):
            return
        try:
            window.destroy()
        except tk.TclError:
            pass
        self._rules_window = None
        self._rules_text = None
        self._rules_status = None
        self._rules_status_label = None

    def _reload_rules(self) -> None:
        """Replace the editor content with the current file from disk."""
        disk = self._read_rules_file()
        if disk is None:
            self._set_rules_status(i18n.t("gui.rules.status.missing"), YELLOW)
            return
        if self._editor_dirty() and not _ask_yes_no(
                i18n.t("gui.rules.confirm_discard.title"),
                i18n.t("gui.rules.confirm_discard.text")):
            return
        self._set_editor_text(disk)
        self._rules_disk_text = disk
        self._set_rules_status(i18n.t("gui.rules.status.reloaded"), GREEN)

    def _insert_template(self) -> None:
        text = self._rules_text
        if text is None:
            return
        if text.get("1.0", "end-1c").strip() and not _ask_yes_no(
                i18n.t("gui.rules.confirm_template.title"),
                i18n.t("gui.rules.confirm_template.text")):
            return
        text.delete("1.0", "end")
        text.insert("1.0", rules.rules_template())
        self._set_rules_status(i18n.t("gui.rules.status.template"))

    def _save_rules(self) -> None:
        text = self._rules_text
        if text is None:
            return
        content = text.get("1.0", "end-1c").rstrip() + "\n"
        # Keep the version marker even when the user replaced every line: it
        # tells the loader that the defaults were already offered.
        if rules.DEFAULT_RULES_MARKER not in content:
            content = rules.DEFAULT_RULES_MARKER + "\n" + content

        disk = self._read_rules_file()
        if disk is not None and disk != getattr(self, "_rules_disk_text", ""):
            choice = ask_choice(
                self.root,
                title=i18n.t("gui.rules.conflict.title"),
                heading=i18n.t("gui.rules.conflict.title"),
                text=i18n.t("gui.rules.conflict.text"),
                choices=[("reload", i18n.t("gui.button.reload")),
                         ("overwrite", i18n.t("gui.button.overwrite")),
                         ("cancel", i18n.t("gui.button.cancel"))])
            if choice == "cancel":
                return
            if choice == "reload":
                self._set_editor_text(disk)
                self._rules_disk_text = disk
                self._set_rules_status(i18n.t("gui.rules.status.reloaded"), YELLOW)
                return

        try:
            atomic_write_text(config.current_paths().rules_file, content)
        except OSError as error:
            _show_error(i18n.t("gui.dialog.save_failed.title"),
                        i18n.t("gui.dialog.save_failed.text", error=error))
            return
        self._rules_disk_text = content

        warnings = rules.load_custom_rules()
        for warning in warnings:
            self._log_line(i18n.t("gui.log.rule_warning", text=warning))
        summary = rules.rules_summary()
        self._log_line(i18n.t("gui.log.rules", prefix=i18n.t("gui.rules.prefix_saved"),
                              summary=summary or i18n.t("gui.log.no_rules"),
                              file=config.current_paths().rules_file.name))
        if warnings:
            self._set_rules_status(i18n.t("gui.rules.status.saved_warnings",
                                          count=len(warnings)), YELLOW)
        else:
            self._set_rules_status(i18n.t("gui.rules.status.saved",
                                          summary=summary or i18n.t("gui.rules.status.none")),
                                   GREEN)
        self._inputs_changed()

    def _open_system_editor(self) -> None:
        """Save and open the rules file in the system's default editor."""
        self._save_rules()
        if config.current_paths().rules_file.is_file():
            self._xdg_open(config.current_paths().rules_file)
            self._inputs_changed()
