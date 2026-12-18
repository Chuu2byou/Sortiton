"""Where the four core operations live in the Qt window.

The domain description (:mod:`sortiton.core_features`) knows the options and
path roles; this module adds the run button label and the small differences
between the pages.  The domain never imports a GUI toolkit.
"""

from __future__ import annotations

from dataclasses import dataclass

from .core_features import CORE_FEATURES, CoreFeature, core_feature


@dataclass(frozen=True)
class CorePage:
    """A core operation plus the page details the window needs."""

    feature: CoreFeature
    execute_key: str
    show_pattern: bool = False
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
    CorePage(core_feature("tags"), "gui.button.write_tags", show_mode=False),
    CorePage(core_feature("rename"), "gui.button.rename",
             show_pattern=True, show_pattern_hint=True, show_mode=False),
    CorePage(core_feature("sort"), "gui.button.sort", show_pattern=True),
    CorePage(core_feature("all"), "gui.button.run_all", show_pattern=True),
)


def core_page(key: str) -> CorePage:
    """Find the page description of a core operation by its key."""
    return next(page for page in CORE_PAGES if page.key == key)


__all__ = ["CORE_FEATURES", "CORE_PAGES", "CorePage", "core_page"]
