# Sortiton: UI Handoff

Status: 25 October 2026. Design specification, implemented in
`sortiton/gui_qt`. The earlier Tkinter prototype has been removed.

## Decision

Sortiton should feel like a tool for checking and editing a music collection,
not like a long settings page. The layout is a compact, two-column workspace:
operation and rules on the left, preview on the right, and approval and status
at the bottom. Additional window space shows more content that users can
review.

The Qt interface is the single graphical interface. It reuses the shared core,
preview logic and colour palettes; no second GUI is maintained.

## Target layout

Wide desktop window, schematic; numbers and content are sample data:

```text
 Sortiton   Clean tags | Rename | Sort | All | Tools                 [Settings]
 ------------------------------------------------------------------------------
 Operation / 320 px            | Preview                    [Search] [Filter]
                               | 120 files / 198 changes
 Source folder       [Folder]  | ---------------------------------------------
 Target folder       [Folder]  | File       Field       Before       Planned
 Copy | Move                   | Track 01   Artist      SAMPLE BAND  Sample Band
                               | Track 03   Title       Track  03    Track 03
 Rules                         | Track 08   Genre       jpop         J-Pop
 Custom rules       [Edit]     | ... more visible rows ...
 Corrections       [Details]   | ---------------------------------------------
                               | Selected: Track 03
 More options          [v]     | Full values / path / matching rule
 ------------------------------------------------------------------------------
 Ready / Backup on             [Create preview]       [Apply changes]
```

Avoid decorative cards around entire page sections. A narrow divider separates
configuration from the review area. Table rows and group spacing structure the
content. Keep the existing app icon as the visual brand. Do not show album
artwork when reliable cover data is unavailable.

### Navigation and layout

- Keep all five existing functions directly accessible. Use real tabs instead
  of the visually equal, stretched segment bar.
- Use a resizable configuration pane on the left: 320 logical px by default,
  280 minimum and 420 maximum. Long paths must remain accessible in full.
- Let the preview fill the remaining space on the right and grow vertically.
  Its rows scroll; navigation and approval remain visible.
- At 1200 logical px and above, use two columns. Between 900 and 1199 px, make
  configuration collapsible. Below that, place configuration above the
  preview without horizontal scrolling of the entire application.
- Remove the global 1120 px limit. Apply sensible maximum widths only to
  reading text and individual input fields. Place scrollbars directly beside
  the content they scroll.
- After a run, replace the preview header with the result summary. Open logs
  in a separate resizable area on demand. Do not keep an empty, permanently
  176 px-high result block.
- Keep settings in a separate window. Keep restore in its own dialog, reached
  through a recognizable undo action.

### Visual specification

| Element | Specification |
| --- | --- |
| Colour scheme | Auto (system), Light or Dark; selected in settings and applied immediately |
| Background / workspace | `#F4F5F7` / `#FFFFFF` |
| Primary / secondary text | `#20242B` / `#545D6B` |
| Lines | `#D8DDE4`, used sparingly |
| Primary accent | Teal `#006B68`, white text |
| Success / warning / error | `#187346` / `#875400` / `#B42318` |
| Font | Cantarell, then Noto Sans, then the available system font |
| Font sizes | 11 pt base, 15 pt page title, secondary values at least 10 pt |
| Grid | 4 / 8 / 12 / 16 / 24 logical px |
| Controls | 36 px high; icon targets at least 32 x 32 px |
| Table rows | 32 px, fixed height, clear selection state |
| Corners | 4 px for fields and buttons; no pill-shaped status labels |

Never convey status using colour alone: add text and an icon. Check the final
light and dark colour combinations against WCAG AA. Use one consistent icon
set, drawn by the interface itself, instead of mixed Unicode symbols. Folder,
refresh, settings and undo controls need icons, tooltips and accessible names.
Keep text on primary commands. Show keyboard focus clearly; avoid blinking
effects and decorative animations.

## Interaction and safety rules

| State | Display and allowed action |
| --- | --- |
| No operation | Folder fields visible; execution disabled |
| No preview yet | Empty review area; preview is the primary action |
| Analysis running | Show progress and Cancel; prevent parallel execution |
| Preview current | Show file/change counts; Apply is primary |
| Inputs changed | Mark preview stale; disable Apply |
| No changes | Show a clear empty state; do not imply a write run is needed |
| Execution running | Show progress and Cancel; lock configuration |
| Complete / partially failed | Show counters, error details, log and restore |

Keep preview and execution separate. The preview signature in
[`sortiton/gui_qt/window.py`](sortiton/gui_qt/window.py) must keep invalidating
approval when folders, rules, patterns or modes change. Show backup status;
the confirmation shows scope, target and file operation. Keep the special
warnings for moves and duplicates. Cancellation is not rollback; restore is a
separate operation.

Tags: preview by file and tag field. Rename/sort: source path, target path and
operation. All: distinguish the steps clearly. Tools: retain existing
feature-specific options and status values; do not force export and duplicates
into a tag table.

## Implementation

- [`sortiton/gui_qt/window.py`](sortiton/gui_qt/window.py): main window,
  settings, restore dialog and the preview/result states.
- [`sortiton/gui_qt/tools.py`](sortiton/gui_qt/tools.py): tools page and the
  fine-tuning controls of the settings window.
- [`sortiton/gui_qt/widgets.py`](sortiton/gui_qt/widgets.py): segments, combo
  box, status dot and pills.
- [`sortiton/gui_qt/theme.py`](sortiton/gui_qt/theme.py): style sheet, fonts and
  desktop-aware scaling.
- [`sortiton/preview.py`](sortiton/preview.py): toolkit-free plan aggregation,
  signatures and rendered rows.
- [`sortiton/feature_form.py`](sortiton/feature_form.py): sections, labels and
  grid placement of the tool forms.
- [`sortiton/palette.py`](sortiton/palette.py): colour palettes and theme
  detection.

Initially the preview uses the existing aggregated plan and is labelled clearly
as a summary. Do not offer search or filters that scan only a few examples while
implying completeness.

Review plan events from [`sortiton/output.py`](sortiton/output.py) for usable
file and field information. Then build a separate structured read model with run
ID, path, operation, field, old/new value and a status supported by the
evidence. Show rule provenance only when it is actually supplied. Bound memory
use; page large plans or spill them to temporary storage. Do not create a label
for every change.

Only then enable file-level search, filters and detail view. The table is
read-only initially: selecting a row opens its details; it does not enable
selective execution. Per-change checkboxes are outside this scope and require
their own execution semantics.

### Out of scope

No backend rewrite, new rule engine, CLI changes, automatic file changes or
new music-player functionality. Do not add persisted window layout without a
separate decision. Keep all visible text in both German and English in
[`sortiton/locales/`](sortiton/locales); preserve features and saved options.

## Acceptance

- At 900 x 600, 1280 x 720, 1920 x 1080 and 2560 x 1440, tabs, approval and
  Cancel remain visible; controls do not overlap.
- At 100%, 150% and 200% scaling, use logical measurements. Do not scale fonts
  and widgets twice. Smaller workspaces switch to the narrow layout instead
  of enforcing large minimum widths.
- More window height grows the preview, not empty space between configuration
  and actions. More width improves the review view.
- The form, header and footer share the same outer edges. Scrollbars appear
  only when content overflows and stay beside that content.
- Check all five pages, German/English text and long paths. Full values remain
  accessible through details or tooltips.
- Keyboard operation works, including tab order, focus, page switching,
  confirmation and cancellation. Icons alone need tooltips.
- Tests for current/stale previews, locking during a run, backup, errors and
  restore remain green.
- For the complete review view, test 10,000 changes with synthetic data. Search,
  scrolling and cancellation must not noticeably block the UI thread.
  Completeness and counters must match the plan.
- Add layout regression tests for a wide adaptive workspace in
  [`test_gui_qt.py`](tests/test_gui_qt.py). Then run the existing project gate.
- Use only synthetic paths and data for screenshots: wide/narrow layouts,
  light/dark appearance, preview, run and error states. Also test actual
  maximizing under KDE/Wayland and switching monitors.
