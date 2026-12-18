"""The ``rules`` command: show or create ``my_rules.ini``."""

from __future__ import annotations

from .. import config, i18n
from ..fileops import atomic_write_text
from ..output import message
from ..rules import load_custom_rules, rules_summary, rules_template
from .common import CmdArgs


def cmd_rules(args: CmdArgs) -> int:
    """Show my_rules.ini - and create the template on request."""
    file = config.current_paths().rules_file

    if getattr(args, "template", False):
        if file.exists():
            message(i18n.t("rules.present", path=file))
        else:
            try:
                atomic_write_text(file, rules_template())
                message(i18n.t("rules.created", path=file))
            except OSError as error:
                message(i18n.t("rules.error.create", error=error))
                return 2
        message()

    message(i18n.t("rules.file", path=file))
    if not file.is_file():
        try:
            atomic_write_text(file, rules_template())
        except OSError as error:
            message(i18n.t("rules.error.create", error=error))
            return 2

    warnings = load_custom_rules()
    summary = rules_summary() or i18n.t("rules.none")
    message(i18n.t("rules.loaded", summary=summary))
    for warning in warnings:
        message(i18n.t("rules.warning", text=warning))
    if not warnings:
        message(i18n.t("rules.status.ok"))
    return 0
