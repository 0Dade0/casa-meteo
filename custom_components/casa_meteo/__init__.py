"""Casa Meteo: modelli incrociati e radar in tempo reale."""
from __future__ import annotations

from dataclasses import dataclass

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import ERRORI, Modelli, Posto, Radar

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PIATTAFORME = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.WEATHER]


@dataclass
class Dati:
    modelli: Modelli
    radar: Radar
    posto: Posto


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    websocket_api.async_register_command(hass, ws_previsione)
    websocket_api.async_register_command(hass, ws_radar)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    m, r = Modelli(hass, entry), Radar(hass, entry)
    d = Dati(m, r, Posto(hass, entry, m, r))
    entry.runtime_data = d
    # se una fonte non risponde all'avvio l'altra parte lo stesso e la prima si riprova da sola
    await d.modelli.async_refresh()
    await d.radar.async_refresh()
    await d.posto.async_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PIATTAFORME)
    entry.async_on_unload(entry.add_update_listener(_ricarica))
    return True


async def _ricarica(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PIATTAFORME)


@callback
def _dati(hass: HomeAssistant) -> Dati | None:
    L = hass.config_entries.async_loaded_entries(DOMAIN)
    return L[0].runtime_data if L else None


PUNTO = {vol.Optional("lat"): vol.All(vol.Coerce(float), vol.Range(35, 48)), vol.Optional("lon"): vol.All(vol.Coerce(float), vol.Range(5, 20)), vol.Optional("telefono"): bool}


def _dove(hass, d: Dati, msg) -> tuple[float, float] | None:
    if "lat" in msg and "lon" in msg:
        return msg["lat"], msg["lon"]
    return d.radar.punti().get("telefono" if msg.get("telefono") else "casa")


async def _rispondi(hass, connection, msg, quale) -> None:
    d = _dati(hass)
    p = _dove(hass, d, msg) if d else None
    if not p:
        connection.send_error(msg["id"], "non_pronto", "posizione non disponibile" if d else "Casa Meteo non è attivo")
        return
    try:
        out = await getattr(d, quale).punto(*p)
    except ERRORI as e:
        connection.send_error(msg["id"], "non_disponibile", str(e) or "servizio non raggiungibile")
        return
    connection.send_result(msg["id"], {**out, "lat": p[0], "lon": p[1]})


@websocket_api.websocket_command({vol.Required("type"): "casa_meteo/previsione", **PUNTO})
@websocket_api.async_response
async def ws_previsione(hass, connection, msg) -> None:
    await _rispondi(hass, connection, msg, "modelli")


@websocket_api.websocket_command({vol.Required("type"): "casa_meteo/radar", **PUNTO})
@websocket_api.async_response
async def ws_radar(hass, connection, msg) -> None:
    await _rispondi(hass, connection, msg, "radar")
