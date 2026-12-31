"""Riga del radar per casa e telefono, da leggere a colpo d'occhio."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import FONTI
from .entita import dispositivo, frase

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities(Riga(entry.runtime_data.radar, entry, k, n) for k, n in (("casa", "Radar casa"), ("telefono", "Radar telefono")))


class Riga(CoordinatorEntity, SensorEntity):
    _attr_attribution = FONTI
    _attr_has_entity_name = True
    _attr_icon = "mdi:radar"

    def __init__(self, coordinator, entry, chiave, nome) -> None:
        super().__init__(coordinator)
        self._k = chiave
        self._attr_name = nome
        self._attr_unique_id = f"{entry.entry_id}_radar_{chiave}"
        self._attr_device_info = dispositivo(entry)

    @property
    def native_value(self):
        return frase((self.coordinator.data or {}).get(self._k))
