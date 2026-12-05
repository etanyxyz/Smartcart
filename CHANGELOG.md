# Changelog

## v1.2 — Bug-hunt fixes (2026-12-05)

24 issues found by a full-codebase bug hunt, all fixed and verified
(186 automated tests on HA 2026.10.4; panel fixes verified live in the
browser on HA 2026.12.0).

### Fixed

- **Settings integrity** — `settings/update` no longer persists the
  WebSocket envelope `id` into the settings store; unknown keys are
  stripped from existing stores on load (#1).
- **`complete_list`** now marks every item done, as documented (#2).
- **Repeat last shop** works when repeating into the just-completed list
  itself (items are replaced with fresh unchecked copies) (#3).
- **Purchase history** survives clear-completed / clear-list / delete-list
  via a persistent history ledger, backfilled on upgrade (#4).
- **New layouts** capture the displayed section order after the section
  migration (#5).
- **Item order** is now a globally unique per-list position: the todo
  entity, drag reorder and new items agree (#6).
- **Notifications**: a failing notify service can never break `items/add`
  (#7), and the `add_item` service / `todo/add_item` now notify too (#17).
- **`items/add`** no longer crashes when the list is deleted mid-commit (#8).
- **`added_by`** is recorded for panel and service adds (#9).
- **Auto-categorisation** matches case-variant default section names from
  older installs (#10).
- **Deleting the active list** clears `settings.active_list_id` (#11).
- **Quantity can be cleared**: `items/update` accepts `quantity: null`,
  and emptying the Qty field in the edit form works (#12).
- **Template editor** preserves units and notes when saving (#13).
- **Partial reorders** no longer leave duplicate order values (#14).
- **`layouts/update`** rejects unknown section ids (#15).
- **Quantities** must be finite and non-negative (#16).
- **Load migrations** all run in a single pass (#18).
- **Panel**: no more document-listener leak on reconnect (#19); background
  refreshes no longer wipe in-progress edits or input focus (#20); items in
  layout-excluded sections stay visible and editable (#21); a newly created
  list stays active after reload (#22); the error state offers Retry (#23).
- **README**: correct default-section count and reorder wording (#24).

## v1.1 — Smartcart (2026-11-27)

The repository was renamed to **Smartcart** (`etanyxyz/Smartcart`) and the
integration's display name is now **Smartcart**.

### New

- **Auto-scroll while dragging** — while reordering an item, hold the pointer
  near the top or bottom edge of the screen and the list scrolls away on its
  own (linear ramp over the outer 64px, up to ~16px/frame right at the edge).
  Works in the shopping view, layout editor and template editor.
- **Marketplace brand icon** — the HACS / HA Marketplace card now shows the
  Smartcart icon (`brand/icon.png` 256×256 and `brand/icon@2x.png` 512×512).
- **Rebrand** — display name changed from "Better Shopping Cart" to
  "Smartcart" (HA UI, store card, setup flow); documentation and issue
  tracker links point at the new repository.

### Changed

- **Up/down arrow buttons removed** — the drag grip is the only reorder path
  (shopping view items, layout sections, template items).

### Notes

- The internal domain stays `better_shopping_cart`, so existing installs
  keep working; the repository rename is handled by GitHub's redirect.

## v1.0

First release:

- Shopping cart view with multiple lists: add/check/delete items, hide
  checked items, list actions
- Store manager: default (immutable) and custom sections, per-store layouts
  with a section order
- Templates: save the active list as a template, edit and apply templates
- List history
- Settings screen
- Drag-and-drop reordering (plus up/down arrows, removed in v1.1)
- 146 automated tests; installable via HACS
