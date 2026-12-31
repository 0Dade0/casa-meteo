"""Pioggia in arrivo entro 45 minuti, a casa e dove si trova il telefono: accende le notifiche."""
from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import FONTI
from .entita import dispositivo, frase

PARALLEL_UPDATES = 0
ENTRO = 45


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities(InArrivo(entry.runtime_data.radar, entry, k, n) for k, n in (("casa", "Pioggia in arrivo casa"), ("telefono", "Pioggia in arrivo telefono")))


class InArrivo(CoordinatorEntity, BinarySensorEntity):
    _attr_attribution = FONTI
    _attr_has_entity_name = True
    _attr_icon = "mdi:weather-pouring"

    def __init__(self, coordinator, entry, chiave, nome) -> None:
        super().__init__(coordinator)
        self._k = chiave
        self._attr_name = nome
        self._attr_unique_id = f"{entry.entry_id}_arrivo_{chiave}"
        self._attr_device_info = dispositivo(entry)

    @property
    def _x(self):
        return (self.coordinator.data or {}).get(self._k)

    @property
    def available(self) -> bool:
        return super().available and bool(self._x and self._x["copertura"])

    @property
    def is_on(self) -> bool:
        x = self._x
        return bool(x and not x["piove"] and x["inizio"] is not None and x["inizio"] <= ENTRO)

    @property
    def extra_state_attributes(self):
        x = self._x
        if not x:
            return None
        return {
            "testo": frase(x),
            "piove": x["piove"],
            "minuti": x["inizio"],
            "fine": x["fine"],
            "intensita": x["intensita"],
            "grandine": x.get("grandine"),
            "immagine": x["immagine"],
        }
