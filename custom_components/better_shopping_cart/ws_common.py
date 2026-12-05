"""Shared helpers for the Smartcart WebSocket commands (M3).

The §5 commands are split across several modules (``websocket_api.py`` for
sections/layouts, ``ws_lists.py`` for lists, ``ws_items.py`` for items,
``ws_templates.py`` for templates/history and ``ws_settings.py`` for
settings/subscribe) to keep each file close to the ~300-line target. The
shared schema pieces, the store lookup, the error mapping and the M9
notify hook live here.
"""
from __future__ import annotations

import logging
import math
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import DOMAIN, SIGNAL_UPDATED
from .models import Item
from .store import BetterShoppingCartStore

_LOGGER = logging.getLogger(__name__)

_TYPE = f"{DOMAIN}/"
Msg = dict[str, Any]

# A name: a non-empty string.
_NAME = vol.All(cv.string, vol.Length(min=1))
# An updatable name: a non-empty string, or null (null = leave unchanged).
_OPT_NAME = vol.Any(_NAME, None)
# An optional identifier: a string, or explicit null (clears / no change).
_ID = vol.Any(cv.string, None)
# An optional free-form string: a string, or null (null = leave unchanged).
_OPT_STRING = vol.Any(cv.string, None)
# A quantity: a finite, non-negative number.
def _finite(value: float) -> float:
    """Reject NaN/Infinity quantities (they do not survive JSON round-trips)."""
    if not math.isfinite(value):
        raise vol.Invalid("quantity must be a finite number")
    return value


_QTY = vol.All(vol.Coerce(float), vol.Range(min=0), _finite)
# An updatable quantity: a valid quantity, or explicit null (clears it).
_OPT_QTY = vol.Any(_QTY, None)


def get_store(hass: HomeAssistant) -> BetterShoppingCartStore:
    """Return the loaded store, or a WS-visible error when not set up."""
    store = hass.data.get(DOMAIN)
    if store is None:
        raise HomeAssistantError("Smartcart is not set up")
    return store


def as_error(err: ValueError) -> HomeAssistantError:
    """Map a store-level ValueError (unknown id) to a WS error response."""
    return HomeAssistantError(str(err))


async def commit(hass: HomeAssistant, store: BetterShoppingCartStore) -> None:
    """Persist a mutation and notify listeners (PLAN.md §5)."""
    await store.async_save()
    async_dispatcher_send(hass, SIGNAL_UPDATED)


async def notify_item_added(
    hass: HomeAssistant,
    settings: dict[str, Any],
    item: Item,
    list_name: str,
    user_name: str | None = None,
) -> None:
    """Send ``"<user> added <item> to <list>"`` when enabled (PLAN.md M9).

    Shared by every single-item add path (WS ``items/add``, the ``add_item``
    service and ``todo/add_item``); bulk paths (template apply, repeat_last)
    stay silent. ``notify_service`` is stored as ``"<domain>.<service>"``
    (e.g. ``"notify.demo"``). A missing or failing notify service must never
    break the add, so every failure is logged and swallowed.
    """
    if not settings.get("notify_on_add"):
        return
    domain, sep, service_name = str(settings.get("notify_service") or "").partition(
        "."
    )
    if not sep or not service_name:
        _LOGGER.warning(
            "Shopping cart notify_service is invalid: %r",
            settings.get("notify_service"),
        )
        return
    message = f"{user_name or 'Home Assistant'} added {item.name} to {list_name}"
    try:
        await hass.services.async_call(domain, service_name, {"message": message})
    except Exception as err:  # noqa: BLE001 - notify must never break items/add
        # Includes schema-validation errors (vol.Invalid / probatio.Invalid)
        # raised synchronously by async_call, not just HomeAssistantError.
        _LOGGER.warning(
            "Could not send shopping cart notification via %s.%s: %s",
            domain,
            service_name,
            err,
        )
