"""Where the four core operations live in the window.

The domain description (:mod:`sortiton.core_features`) knows the options and
path roles; this module adds the Tk variable names, the run method and the
button label.  Keeping both apart means the domain never imports Tk.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..core_features import CORE_FEATURES, CoreFeature, core_feature


@dataclass(frozen=True)
class CorePage:
    """A core operation plus the widget names of its page."""

    feature: CoreFeature
    source_var: str
    target_var: str
    mode_var: str
    run_method: str
    execute_key: str
    pattern_var: str = ""
    show_pattern_hint: bool = False
    show_mode: bool = True

    @property
    def key(self) -> str:
        """The operation key, shared with the CLI sub-command."""
        return self.feature.key

    @property
    def options(self):
        """The options of the underlying operation."""
        return self.feature.options

    @property
    def target_required(self) -> bool:
        """Whether the target folder is mandatory for this operation."""
        return self.feature.target_required


CORE_PAGES: tuple[CorePage, ...] = (
    CorePage(core_feature("tags"), "var_tags_folder", "var_tags_target",
             "var_tags_mode", "_run_tags", "gui.button.write_tags",
             show_mode=False),
    CorePage(core_feature("rename"), "var_ren_folder", "var_ren_target",
             "var_ren_mode", "_run_rename", "gui.button.rename",
             pattern_var="var_ren_pattern", show_pattern_hint=True,
             show_mode=False),
    CorePage(core_feature("sort"), "var_source", "var_target", "var_sort_mode",
             "_run_sort", "gui.button.sort", pattern_var="var_sort_pattern"),
    CorePage(core_feature("all"), "var_all_source", "var_all_target",
             "var_all_mode", "_run_all", "gui.button.run_all",
             pattern_var="var_all_pattern"),
)


def core_page(key: str) -> CorePage:
    """Find the page description of a core operation by its key."""
    return next(page for page in CORE_PAGES if page.key == key)


def page_for_target(app, variable) -> CorePage | None:
    """The page whose target field is ``variable`` (used by the folder picker)."""
    for page in CORE_PAGES:
        if getattr(app, page.target_var, None) is variable:
            return page
    return None


__all__ = ["CORE_FEATURES", "CORE_PAGES", "CorePage", "core_page", "page_for_target"]
