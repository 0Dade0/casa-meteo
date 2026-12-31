"""Entita' meteo con la previsione incrociata, usata anche dalla Home di Casa Panel."""
from __future__ import annotations

import time
from datetime import datetime, timezone

from homeassistant.components.weather import SingleCoordinatorWeatherEntity, WeatherEntityFeature
from homeassistant.const import UnitOfPrecipitationDepth, UnitOfPressure, UnitOfSpeed, UnitOfTemperature
from homeassistant.core import callback

from .const import FONTI
from .entita import dispositivo

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([Meteo(entry.runtime_data.modelli, entry)])


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


class Meteo(SingleCoordinatorWeatherEntity):
    _attr_attribution = FONTI
    _attr_has_entity_name = True
    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_native_precipitation_unit = UnitOfPrecipitationDepth.MILLIMETERS
    _attr_native_pressure_unit = UnitOfPressure.HPA
    _attr_native_wind_speed_unit = UnitOfSpeed.KILOMETERS_PER_HOUR
    _attr_supported_features = WeatherEntityFeature.FORECAST_DAILY | WeatherEntityFeature.FORECAST_HOURLY

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_meteo"
        self._attr_device_info = dispositivo(entry)

    @property
    def _ora(self) -> dict:
        t = time.time()
        L = (self.coordinator.data or {}).get("ore") or []
        return min(L, key=lambda o: abs(o["ts"] - t)) if L else {}

    condition = property(lambda s: s._ora.get("cond"))
    native_temperature = property(lambda s: s._ora.get("t"))
    humidity = property(lambda s: s._ora.get("um"))
    native_pressure = property(lambda s: s._ora.get("p"))
    native_wind_speed = property(lambda s: s._ora.get("vento"))
    native_wind_gust_speed = property(lambda s: s._ora.get("raffica"))
    wind_bearing = property(lambda s: s._ora.get("dir"))
    cloud_coverage = property(lambda s: s._ora.get("nubi"))

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data or {}
        return {"modelli": [m["nome"] for m in d.get("modelli", [])], "affidabilita": self._ora.get("fid")}

    @callback
    def _async_forecast_hourly(self):
        t = time.time() - 1800
        return [
            {
                "datetime": _iso(o["ts"]),
                "condition": o["cond"],
                "native_temperature": o["t"],
                "humidity": o["um"],
                "native_pressure": o["p"],
                "cloud_coverage": o["nubi"],
                "native_precipitation": o["pioggia"],
                "precipitation_probability": o["prob"],
                "native_wind_speed": o["vento"],
                "native_wind_gust_speed": o["raffica"],
                "wind_bearing": o["dir"],
            }
            for o in (self.coordinator.data or {}).get("ore", [])
            if o["ts"] >= t
        ]

    @callback
    def _async_forecast_daily(self):
        return [
            {
                "datetime": _iso(g["ts"]),
                "condition": g["cond"],
                "native_temperature": g["max"],
                "native_templow": g["min"],
                "native_precipitation": g["pioggia"],
                "precipitation_probability": g["prob"],
                "native_wind_speed": g["vento"],
                "native_wind_gust_speed": g["raffica"],
                "wind_bearing": g["dir"],
            }
            for g in (self.coordinator.data or {}).get("giorni", [])
        ]
