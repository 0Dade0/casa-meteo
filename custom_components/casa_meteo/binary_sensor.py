"""Pioggia in arrivo entro 45 minuti e, dove si trova il telefono, grandine, temporali e vento forte: accendono le notifiche."""
import time

from homeassistant.core import callback
from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import avvisi
from .const import CONF_TEMPORALE, FONTI
from .entita import dispositivo, frase

PARALLEL_UPDATES = 0
ENTRO = 45


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities(InArrivo(entry.runtime_data.radar, entry, k, n) for k, n in (("casa", "Pioggia in arrivo casa"), ("telefono", "Pioggia in arrivo telefono")))
    d = entry.runtime_data
    async_add_entities([Grandine(d, d.radar, entry), Cella(d, d.radar, entry), Previsto(d, d.posto, entry), Vento(d, d.posto, entry)])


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


class Allerta(CoordinatorEntity, BinarySensorEntity):
    """Resta accesa finche' il motivo manca da un po': lo stesso evento non avvisa due volte."""

    _attr_attribution = FONTI
    _attr_has_entity_name = True
    _chiave = ""
    _tieni = 3600

    def __init__(self, dati, coordinator, entry) -> None:
        super().__init__(coordinator)
        self._d = dati
        self._attr_unique_id = f"{entry.entry_id}_{self._chiave}"
        self._attr_device_info = dispositivo(entry)
        self._visto = 0.0
        self._testo = None
        self._attr_is_on = False
        self._valuta()

    def _motivo(self) -> str | None:
        """Testo dell'avviso se in questo momento c'e' motivo, altrimenti None."""
        raise NotImplementedError

    def _valuta(self) -> None:
        if not self.coordinator.last_update_success:
            return
        if t := self._motivo():
            self._visto, self._testo, self._attr_is_on = time.time(), t, True
        elif time.time() - self._visto >= self._tieni:
            self._testo, self._attr_is_on = None, False

    @callback
    def _handle_coordinator_update(self) -> None:
        self._valuta()
        super()._handle_coordinator_update()

    @property
    def extra_state_attributes(self):
        return {"testo": self._testo}


class Grandine(Allerta):
    _attr_name = "Grandine telefono"
    _attr_icon = "mdi:weather-hail"
    _chiave = "grandine_telefono"
    _tieni = 2700

    @property
    def available(self) -> bool:
        return super().available and bool((x := (self.coordinator.data or {}).get("telefono")) and x["copertura"])

    def _motivo(self):
        x = (self.coordinator.data or {}).get("telefono")
        return frase(x) if x and (x.get("grandine") or 0) >= 40 else None


class Cella(Grandine):
    _attr_name = "Temporale in arrivo telefono"
    _attr_icon = "mdi:weather-lightning-rainy"
    _chiave = "temporale_arrivo_telefono"
    _tieni = 3600

    def _motivo(self):
        c = ((self.coordinator.data or {}).get("telefono") or {}).get("cella")
        return avvisi.frase_cella(c) if avvisi.in_arrivo(c, avvisi.instabile(self._d.posto.ore, time.time())) else None


class Previsto(Allerta):
    _attr_name = "Temporale previsto telefono"
    _attr_icon = "mdi:weather-lightning"
    _chiave = "temporale_previsto_telefono"
    _tieni = 10800

    def _motivo(self):
        x = (self.coordinator.data or {}).get("temporale")
        return x["testo"] if x and x["prob"] >= self.coordinator.soglia(CONF_TEMPORALE) else None


class Vento(Allerta):
    _attr_name = "Vento forte telefono"
    _attr_icon = "mdi:weather-windy"
    _chiave = "vento_forte_telefono"
    _tieni = 10800

    def _motivo(self):
        x = (self.coordinator.data or {}).get("vento")
        return x["testo"] if x and x["raffica"] >= x["soglia"] else None

    @property
    def extra_state_attributes(self):
        x = (self.coordinator.data or {}).get("vento") or {}
        return {"testo": self._testo, "raffica": x.get("raffica"), "accordo": x.get("accordo"), "soglia": x.get("soglia")}
