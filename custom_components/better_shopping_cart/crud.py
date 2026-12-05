"""CRUD helpers for the Smartcart store (PLAN.md M1).

``Crud`` holds the mutating operations on the frozen store shape (PLAN.md §4).
It is mixed into ``BetterShoppingCartStore`` (see ``store.py``) and operates on
``self.data``; callers must ``await store.async_save()`` after mutations.
Unknown ids raise ``ValueError`` (mapped to WebSocket errors from M2 on).
"""
from __future__ import annotations

from typing import Any

from . import models
from .const import DEFAULT_SECTION_ICONS, HISTORY_LIMIT, normalise_name
from .models import Item, Layout, Section, ShoppingList, Template, TemplateItem

# Sentinel: "field not provided" for update helpers (None has meaning of its own).
_UNCHANGED = object()

# Icon every custom section uses for now (NOTES: Sections tab).
CUSTOM_SECTION_ICON = "mdi:cart"


class Crud:
    """Mutating store operations (mixed into BetterShoppingCartStore)."""

    # ------------------------------------------------------------------
    # Sections
    # ------------------------------------------------------------------

    def create_section(self, name: str, icon: str | None = None) -> Section:
        """Create a custom section at the end of the store order.

        ``icon`` is accepted for contract compatibility but ignored: custom
        sections always use the default cart icon for now. Names colliding
        with a default section are rejected (NOTES: Sections tab).
        """
        if normalise_name(name) in DEFAULT_SECTION_ICONS:
            raise ValueError(f"'{name}' is a default section and cannot be created")
        entry: dict[str, Any] = {
            "id": models.new_id(),
            "name": name,
            "icon": CUSTOM_SECTION_ICON,
            "order": max((s["order"] for s in self.data["sections"]), default=-1) + 1,
        }
        self.data["sections"].append(entry)
        return Section.from_dict(entry)

    def update_section(
        self, section_id: str, *, name: str | None = None, icon: str | None = None
    ) -> Section:
        """Rename a custom section.

        Default sections are immutable: renaming is rejected and the icon
        always resets to the canonical one. Custom sections use the default
        cart icon for now, so ``icon`` is ignored.
        """
        entry = self._find("sections", section_id)
        key = normalise_name(entry["name"])
        if key in DEFAULT_SECTION_ICONS:
            if name is not None and normalise_name(name) != key:
                raise ValueError(
                    f"'{entry['name']}' is a default section and cannot be renamed"
                )
            entry["icon"] = DEFAULT_SECTION_ICONS[key]
        elif name is not None:
            if normalise_name(name) in DEFAULT_SECTION_ICONS:
                raise ValueError(f"'{name}' is a default section name")
            entry["name"] = name
            entry["icon"] = CUSTOM_SECTION_ICON
        return Section.from_dict(entry)

    def delete_section(self, section_id: str) -> None:
        """Delete a custom section.

        Items in it move to "Other" (or the first remaining section when
        "Other" itself is deleted); layout references are cleaned up.
        Default sections cannot be deleted (NOTES: Sections tab).
        """
        entry = self._find("sections", section_id)
        if normalise_name(entry["name"]) in DEFAULT_SECTION_ICONS:
            raise ValueError(
                f"'{entry['name']}' is a default section and cannot be deleted"
            )
        remaining = [s for s in self.data["sections"] if s["id"] != section_id]
        target = next(
            (s for s in remaining if normalise_name(s["name"]) == "other"),
            remaining[0] if remaining else None,
        )
        if target is not None:
            for lst in self.data["lists"]:
                for item in lst["items"]:
                    if item["section_id"] == section_id:
                        item["section_id"] = target["id"]
        for layout in self.data["layouts"]:
            layout["section_order"] = [
                i for i in layout["section_order"] if i != section_id
            ]
            layout["hidden_sections"] = [
                i for i in layout["hidden_sections"] if i != section_id
            ]
        self.data["sections"].remove(entry)

    def reorder_sections(self, ordered_ids: list[str]) -> None:
        """Set the custom section order from a full or partial id list.

        Default sections keep their fixed canonical positions (NOTES:
        Sections tab); unknown ids are ignored. Listed custom sections take
        the given order; unlisted ones keep their relative order after them.
        All customs are renumbered contiguously after the defaults, so a
        partial list never leaves duplicate order values.
        """
        by_id = {s["id"]: s for s in self.data["sections"]}
        known = [i for i in ordered_ids if i in by_id]
        defaults = sorted(
            (
                s
                for s in self.data["sections"]
                if normalise_name(s["name"]) in DEFAULT_SECTION_ICONS
            ),
            key=lambda s: s["order"],
        )
        expected = {s["id"]: position for position, s in enumerate(defaults)}
        for position, section_id in enumerate(known):
            if section_id in expected and expected[section_id] != position:
                raise ValueError("default sections cannot be reordered")
        listed = [i for i in known if i not in expected]
        listed_set = set(listed)
        unlisted = sorted(
            (
                s
                for s in self.data["sections"]
                if normalise_name(s["name"]) not in DEFAULT_SECTION_ICONS
                and s["id"] not in listed_set
            ),
            key=lambda s: s["order"],
        )
        for offset, section_id in enumerate(
            listed + [s["id"] for s in unlisted]
        ):
            by_id[section_id]["order"] = len(defaults) + offset

    # ------------------------------------------------------------------
    # Layouts
    # ------------------------------------------------------------------

    def create_layout(self, name: str) -> Layout:
        """Create a layout with the current section order."""
        entry: dict[str, Any] = {
            "id": models.new_id(),
            "name": name,
            # Display order (sorted), not raw array order: the load migration
            # appends restored defaults to the array end.
            "section_order": [s.id for s in self.sections()],
            "hidden_sections": [],
        }
        self.data["layouts"].append(entry)
        return Layout.from_dict(entry)

    def update_layout(
        self,
        layout_id: str,
        *,
        name: str | None = None,
        section_order: list[str] | None = None,
        hidden_sections: list[str] | None = None,
    ) -> Layout:
        """Update the name and/or section order of a layout."""
        entry = self._find("layouts", layout_id)
        if name is not None:
            entry["name"] = name
        if section_order is not None:
            entry["section_order"] = list(section_order)
        if hidden_sections is not None:
            entry["hidden_sections"] = list(hidden_sections)
        return Layout.from_dict(entry)

    def delete_layout(self, layout_id: str) -> None:
        """Delete a layout and clear references to it."""
        entry = self._find("layouts", layout_id)
        for lst in self.data["lists"]:
            if lst["layout_id"] == layout_id:
                lst["layout_id"] = None
        if self.data["settings"]["default_layout_id"] == layout_id:
            self.data["settings"]["default_layout_id"] = None
        self.data["layouts"].remove(entry)

    # ------------------------------------------------------------------
    # Lists
    # ------------------------------------------------------------------

    def create_list(self, name: str, layout_id: str | None = None) -> ShoppingList:
        """Create an empty shopping list."""
        if layout_id is not None:
            self._find("layouts", layout_id)
        entry: dict[str, Any] = {
            "id": models.new_id(),
            "name": name,
            "layout_id": layout_id,
            "items": [],
            "created_at": models.utc_now_iso(),
            "completed_at": None,
        }
        self.data["lists"].append(entry)
        return ShoppingList.from_dict(entry)

    def update_list(
        self,
        list_id: str,
        *,
        name: str | None = None,
        layout_id: str | None = _UNCHANGED,
    ) -> ShoppingList:
        """Rename a list and/or change its layout.

        ``layout_id`` omitted leaves the layout untouched; ``layout_id=None``
        clears it (matching the ``lists/update`` WebSocket contract, §5).
        """
        entry = self._find("lists", list_id)
        if name is not None:
            entry["name"] = name
        if layout_id is not _UNCHANGED:
            if layout_id is not None:
                self._find("layouts", layout_id)
            entry["layout_id"] = layout_id
        return ShoppingList.from_dict(entry)

    def delete_list(self, list_id: str) -> None:
        """Delete a shopping list and its items."""
        entry = self._find("lists", list_id)
        if self.data["settings"].get("active_list_id") == list_id:
            self.data["settings"]["active_list_id"] = None
        self.data["lists"].remove(entry)

    def clear_list(self, list_id: str) -> None:
        """Remove every item from a shopping list (NOTES: Shopping Cart View)."""
        entry = self._find("lists", list_id)
        entry["items"] = []

    def clear_completed(self, list_id: str) -> None:
        """Remove the checked items from a shopping list."""
        entry = self._find("lists", list_id)
        entry["items"] = [item for item in entry["items"] if not item["checked"]]

    def complete_list(self, list_id: str) -> ShoppingList:
        """Mark every item done and stamp the completion time.

        Used by the ``complete_list`` service, ``lists/complete`` and
        history/repeat_last; matches the documented service behaviour.
        """
        entry = self._find("lists", list_id)
        now = models.utc_now_iso()
        for item in entry["items"]:
            if not item["checked"]:
                item["checked"] = True
                item["checked_at"] = now
                self._record_history(item["name"], now)
        entry["completed_at"] = now
        return ShoppingList.from_dict(entry)

    # ------------------------------------------------------------------
    # Items
    # ------------------------------------------------------------------

    def add_item(
        self,
        list_id: str,
        name: str,
        *,
        section_id: str | None = None,
        quantity: float | None = None,
        unit: str | None = None,
        note: str | None = None,
        added_by: str | None = None,
    ) -> Item:
        """Add an item; without ``section_id`` it is auto-categorised."""
        entry = self._find("lists", list_id)
        sid = self.categorise(name, section_id)
        # Order is a global per-list position (unique across sections): the
        # todo entity and the panel both sort by it, and reorder_items
        # renumbers globally. Per-section values would collide across
        # sections and place new items unpredictably after a drag (#6).
        last = max((i["order"] for i in entry["items"]), default=-1)
        item: dict[str, Any] = {
            "id": models.new_id(),
            "name": name,
            "section_id": sid,
            "quantity": quantity,
            "unit": unit,
            "note": note,
            "checked": False,
            "checked_at": None,
            "added_by": added_by,
            "created_at": models.utc_now_iso(),
            "order": last + 1,
        }
        entry["items"].append(item)
        return Item.from_dict(item)

    def update_item(
        self,
        list_id: str,
        item_id: str,
        *,
        name: str | None = None,
        section_id: str | None = None,
        quantity: float | None = _UNCHANGED,
        unit: str | None = None,
        note: str | None = None,
        clear_note: bool = False,
    ) -> Item:
        """Update item fields; moving to a new section teaches the map.

        ``quantity`` omitted leaves the quantity untouched; an explicit
        ``None`` clears it. ``note=None`` leaves the note untouched;
        ``clear_note=True`` clears it (used by the todo platform, where
        clearing the description means clearing the note).
        """
        item_entry = self._find_item(list_id, item_id)
        if name is not None:
            item_entry["name"] = name
        if section_id is not None and section_id != item_entry["section_id"]:
            self._find("sections", section_id)
            item_entry["section_id"] = section_id
            self.learn_category(item_entry["name"], section_id)
        if quantity is not _UNCHANGED:
            item_entry["quantity"] = quantity
        if unit is not None:
            item_entry["unit"] = unit
        if clear_note:
            item_entry["note"] = None
        elif note is not None:
            item_entry["note"] = note
        return Item.from_dict(item_entry)

    def check_item(self, list_id: str, item_id: str, checked: bool) -> Item:
        """Tick or untick an item."""
        item_entry = self._find_item(list_id, item_id)
        item_entry["checked"] = checked
        item_entry["checked_at"] = models.utc_now_iso() if checked else None
        if checked:
            self._record_history(item_entry["name"], item_entry["checked_at"])
        return Item.from_dict(item_entry)

    def delete_item(self, list_id: str, item_id: str) -> None:
        """Delete an item from a list."""
        entry = self._find("lists", list_id)
        entry["items"].remove(self._find_item(list_id, item_id))

    def reorder_items(self, list_id: str, ordered_ids: list[str]) -> None:
        """Assign item order from a list of item ids (per-list).

        Unknown ids are ignored. Listed items take the given order; unlisted
        items keep their relative order after them and are renumbered
        contiguously, so a partial list never leaves duplicate order values.
        """
        entry = self._find("lists", list_id)
        by_id = {i["id"]: i for i in entry["items"]}
        known = [i for i in ordered_ids if i in by_id]
        known_set = set(known)
        unlisted = sorted(
            (i for i in entry["items"] if i["id"] not in known_set),
            key=lambda i: i["order"],
        )
        for position, item_id in enumerate(known + [i["id"] for i in unlisted]):
            by_id[item_id]["order"] = position

    # ------------------------------------------------------------------
    # Templates
    # ------------------------------------------------------------------

    def create_template(
        self, name: str, items: list[TemplateItem | dict[str, Any]]
    ) -> Template:
        """Create a template from model items or raw item dicts."""
        entry: dict[str, Any] = {
            "id": models.new_id(),
            "name": name,
            "items": [self._to_template_item(i).to_dict() for i in items],
        }
        self.data["templates"].append(entry)
        return Template.from_dict(entry)

    def update_template(
        self,
        template_id: str,
        *,
        name: str | None = None,
        items: list[TemplateItem | dict[str, Any]] | None = None,
    ) -> Template:
        """Rename a template and/or replace its items."""
        entry = self._find("templates", template_id)
        if name is not None:
            entry["name"] = name
        if items is not None:
            entry["items"] = [self._to_template_item(i).to_dict() for i in items]
        return Template.from_dict(entry)

    def delete_template(self, template_id: str) -> None:
        """Delete a template."""
        entry = self._find("templates", template_id)
        self.data["templates"].remove(entry)

    def apply_template(self, template_id: str, list_id: str) -> list[Item]:
        """Add all template items to a list; returns the created items."""
        tpl = self.template(template_id)
        if tpl is None:
            raise ValueError(f"unknown template: {template_id}")
        self._find("lists", list_id)
        return [
            self.add_item(
                list_id,
                item.name,
                section_id=item.section_id,
                quantity=item.quantity,
                unit=item.unit,
                note=item.note,
            )
            for item in tpl.items
        ]

    # ------------------------------------------------------------------
    # History (M3)
    # ------------------------------------------------------------------

    def recent_checked(self, limit: int = 20) -> list[str]:
        """Return the most recently checked item names, most recent first.

        Reads the persistent purchase-history ledger (recorded on check),
        so clearing completed items or deleting lists keeps the history.
        Names are deduplicated so each appears at most once.
        """
        checked = sorted(
            self.data.get("history", []),
            key=lambda entry: entry["checked_at"],
            reverse=True,
        )
        names: list[str] = []
        for entry in checked:
            if entry["name"] not in names:
                names.append(entry["name"])
            if len(names) >= limit:
                break
        return names

    def repeat_last(self, list_id: str) -> list[Item]:
        """Copy the items of the most recently completed list into a list.

        The source may be the target list itself (the single-list "repeat
        last shop" flow): its items are then replaced with fresh unchecked
        copies instead of duplicating them. For any other source the copies
        are appended. The source keeps its completion state; copied items
        start unchecked. Returns the created items (empty when no list has
        been completed yet).
        """
        entry = self._find("lists", list_id)
        completed = [
            lst for lst in self.data["lists"] if lst.get("completed_at")
        ]
        if not completed:
            return []
        source = max(completed, key=lambda lst: lst["completed_at"])
        items = list(source["items"])
        if source["id"] == list_id:
            entry["items"] = []
        return [
            self.add_item(
                list_id,
                item["name"],
                section_id=item.get("section_id"),
                quantity=item.get("quantity"),
                unit=item.get("unit"),
                note=item.get("note"),
            )
            for item in items
        ]

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _to_template_item(
        self, item: TemplateItem | dict[str, Any]
    ) -> TemplateItem:
        """Normalise a template item argument to a model."""
        return item if isinstance(item, TemplateItem) else TemplateItem.from_dict(item)

    def _record_history(self, name: str, checked_at: str) -> None:
        """Append a purchase to the bounded history ledger (#4)."""
        history = self.data.setdefault("history", [])
        history.append({"name": name, "checked_at": checked_at})
        if len(history) > HISTORY_LIMIT:
            del history[: len(history) - HISTORY_LIMIT]

    def _find(self, key: str, entry_id: str) -> dict[str, Any]:
        """Return a raw store entry by id, raising ValueError when missing."""
        entry = next((e for e in self.data[key] if e["id"] == entry_id), None)
        if entry is None:
            raise ValueError(f"unknown {key[:-1]}: {entry_id}")
        return entry

    def _find_item(self, list_id: str, item_id: str) -> dict[str, Any]:
        """Return a raw item entry, raising ValueError when missing."""
        entry = self._find("lists", list_id)
        item_entry = next((i for i in entry["items"] if i["id"] == item_id), None)
        if item_entry is None:
            raise ValueError(f"unknown item: {item_id}")
        return item_entry
