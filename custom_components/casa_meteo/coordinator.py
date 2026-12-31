"""Letture periodiche: modelli ogni 30 minuti, radar ogni 5 (15 se e' asciutto entro 120 km)."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import avvisi, modelli, radar
from .const import AGENTE, CONF_TELEFONO, DOMAIN, SOGLIE

_LOG = logging.getLogger(__name__)
RADAR = "https://radar-api.protezionecivile.it"
TESTE = {**AGENTE, "Origin": "https://radar.protezionecivile.it"}
ATTESA = aiohttp.ClientTimeout(total=45)
PASSO = 300
ERRORI = (aiohttp.ClientError, TimeoutError, ValueError, KeyError, IndexError, OSError)


class Modelli(DataUpdateCoordinator[dict]):
    """Previsione incrociata per casa; gli altri punti si leggono su richiesta."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOG, config_entry=entry, name="Casa Meteo modelli", update_interval=timedelta(minutes=30))
        self._memoria: dict[tuple, tuple[float, dict]] = {}
        self._blocco = asyncio.Lock()

    async def _async_update_data(self) -> dict:
        try:
            return await self.punto(self.hass.config.latitude, self.hass.config.longitude)
        except ERRORI as e:
            raise UpdateFailed(f"previsioni non disponibili: {e or type(e).__name__}") from e

    async def punto(self, lat: float, lon: float) -> dict:
        k = (round(lat, 2), round(lon, 2))
        async with self._blocco:
            x = self._memoria.get(k)
            if x and time.time() - x[0] < 1500:
                return x[1]
            async with async_get_clientsession(self.hass).get(modelli.URL, params=modelli.parametri(*k), headers=AGENTE, timeout=ATTESA) as r:
                d = await r.json(content_type=None)
                if r.status != 200 or "hourly" not in d:
                    raise ValueError(str(d.get("reason") or f"Open-Meteo {r.status}")[:200])
            adesso = time.time()
            out = await self.hass.async_add_executor_job(modelli.incrocia, d, adesso)
            out["giorni"] = modelli.giorni(out["ore"], dt_util.get_default_time_zone())
            out["letto"] = int(adesso)
            if len(self._memoria) > 30:
                self._memoria.pop(min(self._memoria, key=lambda z: self._memoria[z][0]))
            self._memoria[k] = (adesso, out)
            return out


class Posto(DataUpdateCoordinator[dict]):
    """Vento e temporali previsti dove si trova il telefono. Vicino a casa riusa la previsione di casa."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, previsioni: Modelli, radar_: Radar) -> None:
        super().__init__(hass, _LOG, config_entry=entry, name="Casa Meteo telefono", update_interval=timedelta(minutes=30))
        self._previsioni, self._radar = previsioni, radar_
        self.ore: list[dict] | None = None

    def soglia(self, k: str) -> float:
        return float(self.config_entry.options.get(k, SOGLIE[k]))

    async def _async_update_data(self) -> dict:
        self.ore = None
        p = self._radar.punti()
        # all'avvio di HA la posizione puo' arrivare qualche minuto dopo
        self.update_interval = timedelta(minutes=30 if "telefono" in p else 5)
        if "telefono" not in p:
            raise UpdateFailed("posizione del telefono non disponibile")
        d = avvisi.km(p["casa"], p["telefono"])
        try:
            m = await self._previsioni.punto(*(p["casa"] if d < 5 else p["telefono"]))
        except ERRORI as e:
            raise UpdateFailed(f"previsioni non disponibili: {e or type(e).__name__}") from e
        self.ore, adesso, tz = m["ore"], time.time(), dt_util.get_default_time_zone()
        return {"vento": avvisi.vento(self.ore, adesso, self.soglia("vento_casa" if d < 1 else "vento_fuori"), tz), "temporale": avvisi.temporale(self.ore, adesso, tz)}


class Radar(DataUpdateCoordinator[dict]):
    """Ultime quattro immagini del radar e pioggia in arrivo a casa e dove si trova il telefono."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOG, config_entry=entry, name="Casa Meteo radar", update_interval=timedelta(minutes=5))
        self.quadri: list[tuple[int, object]] = []
        self.grandine: tuple[int, object] | None = None
        self._blocco = asyncio.Lock()

    def punti(self) -> dict[str, tuple[float, float]]:
        out = {"casa": (self.hass.config.latitude, self.hass.config.longitude)}
        tel = self.config_entry.options.get(CONF_TELEFONO) or self.config_entry.data.get(CONF_TELEFONO)
        s = self.hass.states.get(tel) if tel else None
        if s and s.attributes.get("latitude") is not None and s.attributes.get("longitude") is not None:
            out["telefono"] = (float(s.attributes["latitude"]), float(s.attributes["longitude"]))
        return out

    async def _ultima(self, tipo: str) -> int:
        async with async_get_clientsession(self.hass).get(f"{RADAR}/findLastProductByType", params={"type": tipo}, headers=TESTE, timeout=ATTESA) as r:
            r.raise_for_status()
            return int((await r.json(content_type=None))["lastProducts"][0]["time"]) // 1000

    async def _scarica(self, tipo: str, t: int):
        s = async_get_clientsession(self.hass)
        async with s.post(f"{RADAR}/downloadProduct", json={"productType": tipo, "productDate": t * 1000}, headers=TESTE, timeout=ATTESA) as r:
            r.raise_for_status()
            url = (await r.json(content_type=None))["url"]
        async with s.get(url, headers=AGENTE, timeout=ATTESA) as r:
            r.raise_for_status()
            return await self.hass.async_add_executor_job(radar.leggi, await r.read())

    async def aggiorna(self) -> None:
        """Porta in memoria le immagini mancanti fra le ultime quattro."""
        async with self._blocco:
            t = await self._ultima("SRI")
            ho = dict(self.quadri)
            if t not in ho:
                ho[t] = await self._scarica("SRI", t)
            for k in (3, 2, 1):
                x = t - k * PASSO
                if x not in ho:
                    try:
                        ho[x] = await self._scarica("SRI", x)
                    except ERRORI as e:
                        _LOG.debug("immagine radar %s non disponibile: %s", x, e)
            self.quadri = sorted((x, g) for x, g in ho.items() if t - 3 * PASSO <= x <= t)

    async def _async_update_data(self) -> dict:
        try:
            await self.aggiorna()
        except ERRORI as e:
            raise UpdateFailed(f"radar non disponibile: {e or type(e).__name__}") from e
        adesso = time.time()
        if adesso - self.quadri[-1][0] > 2700:
            raise UpdateFailed("immagini radar ferme da oltre 45 minuti")
        punti = self.punti()
        out, bagnato, forte = await self.hass.async_add_executor_job(self._calcola, punti, adesso)
        if forte:
            try:
                t = await self._ultima("POH")
                if not self.grandine or self.grandine[0] != t:
                    self.grandine = (t, await self._scarica("POH", t))
            except ERRORI as e:
                _LOG.debug("grandine non disponibile: %s", e)
        else:
            self.grandine = None
        for n, x in out.items():
            x["grandine"] = await self.hass.async_add_executor_job(self._poh, *punti[n], adesso)
        self.update_interval = timedelta(minutes=5 if bagnato else 15)
        return out

    def _calcola(self, punti, adesso):
        g = self.quadri[-1][1]
        out = {n: {**radar.previsione(self.quadri, *p, adesso), "lat": p[0], "lon": p[1]} for n, p in punti.items()}
        if "telefono" in punti:
            out["telefono"]["cella"] = radar.cella_forte(self.quadri, *punti["telefono"], adesso)
        return out, any(radar.vicino(g, *p, 120) for p in punti.values()), any(radar.vicino(g, *p, 60, 10.0) for p in punti.values())

    def _poh(self, lat, lon, adesso) -> int | None:
        """Probabilita' di grandine massima (%) entro 5 km dal punto nei prossimi 30 minuti."""
        if not self.grandine or adesso - self.grandine[0] > 1800:
            return None
        t, g = self.grandine
        r, c = (float(z) for z in radar.cella(lat, lon))
        mov = radar.movimento(self.quadri, r, c) or (0, 0, 0)
        q = radar.ritaglio(g, r, c, 100)
        best = 0.0
        for m in range(0, 31, 5):
            d = (adesso - t) / 60 + m
            v = radar._valori(q, -mov[0] * d, -mov[1] * d, 5)
            if v.size:
                best = max(best, float(v.max()))
        return round(min(1.0, best) * 100)  # il prodotto POH va da 0 a 1

    async def punto(self, lat: float, lon: float) -> dict:
        """Radar per un punto qualsiasi, con le mappe da sovrapporre."""
        if not self.quadri or time.time() - self.quadri[-1][0] > 900:
            await self.aggiorna()
        q, adesso = list(self.quadri), time.time()

        def fai():
            return {**radar.previsione(q, lat, lon, adesso), "grandine": self._poh(lat, lon, adesso), "mappa": radar.mappe(q, lat, lon, adesso)}

        return await self.hass.async_add_executor_job(fai)
