"""Incrocio dei modelli meteo. Solo libreria standard: si prova da solo.

Ogni modello conta con un peso: nelle prime 48 ore di piu' quelli ad alta risoluzione, dopo ECMWF.
Le varianti dello stesso centro (ICON-D2/EU/globale, AROME HD/Francia/ARPEGE) si dividono il peso,
cosi' una famiglia sola non decide il risultato.
"""
from __future__ import annotations

import math
from collections import Counter
from datetime import datetime, timezone
from statistics import median

URL = "https://api.open-meteo.com/v1/forecast"
# id Open-Meteo: (nome, famiglia, peso entro 48 ore, peso dopo)
MODELLI = {
    "ecmwf_ifs": ("ECMWF", "ecmwf", 1.5, 2.5),
    "ecmwf_aifs025_single": ("ECMWF AI", "ecmwf_ai", 0.8, 1.5),
    "icon_d2": ("ICON-D2", "icon", 2.0, 0.0),
    "icon_eu": ("ICON-EU", "icon", 1.2, 1.2),
    "icon_global": ("ICON", "icon", 0.6, 1.0),
    "italia_meteo_arpae_icon_2i": ("ICON-2I", "icon2i", 2.0, 1.0),
    "meteofrance_arome_france_hd": ("AROME HD", "arome", 2.0, 0.0),
    "meteofrance_arome_france": ("AROME Francia", "arome", 1.5, 0.0),
    "meteofrance_arpege_europe": ("ARPEGE", "arpege", 0.8, 0.8),
    "chmi_aladin_central_europe_2km": ("ALADIN", "aladin", 1.5, 1.0),
    "gfs_seamless": ("GFS", "gfs", 0.8, 1.0),
    "ukmo_seamless": ("UK Met Office", "ukmo", 1.0, 1.2),
}
ORARIE = ("temperature_2m", "relative_humidity_2m", "pressure_msl", "cloud_cover", "precipitation", "snowfall", "wind_speed_10m", "wind_gusts_10m", "wind_direction_10m", "weather_code", "cape")
PIOVE = 0.2


def parametri(lat: float, lon: float, giorni: int = 7) -> dict:
    return {
        "latitude": f"{lat:.3f}",
        "longitude": f"{lon:.3f}",
        "hourly": ",".join(ORARIE),
        "daily": "sunrise,sunset",
        "models": ",".join(MODELLI),
        "timezone": "Europe/Rome",
        "timeformat": "unixtime",
        "forecast_days": str(giorni),
    }


def _pesi(valori: dict, ore: float) -> dict:
    """Peso di ogni modello presente, diviso fra quelli della stessa famiglia."""
    presenti = Counter(MODELLI[m][1] for m in valori)
    p = {}
    for m in valori:
        _, fam, a, b = MODELLI[m]
        k = 1 if ore <= 36 else 0 if ore >= 60 else (60 - ore) / 24
        p[m] = max(0.05, a * k + b * (1 - k)) / presenti[fam] ** 0.5
    return p


def _media(v: dict, p: dict, scarto: float) -> float | None:
    """Media pesata senza i valori troppo lontani dalla mediana."""
    if not v:
        return None
    if len(v) >= 4:
        med = median(v.values())
        lim = max(scarto, 2.5 * median(abs(x - med) for x in v.values()))
        v = {m: x for m, x in v.items() if abs(x - med) <= lim}
    s = sum(p[m] for m in v)
    return sum(x * p[m] for m, x in v.items()) / s


def _r(x, n=1):
    return None if x is None else round(x, n)


def _cond(ora: dict) -> str:
    if ora["temporale"] >= 30:
        return "lightning-rainy" if ora["prob"] >= 40 else "lightning"
    if ora["prob"] >= 50 and ora["pioggia"] >= 0.1:
        if ora["neve"] >= 0.1:
            return "snowy" if (ora["t"] or 0) <= 0.5 else "snowy-rainy"
        return "pouring" if ora["pioggia"] >= 4 else "rainy"
    if ora["nebbia"] >= 50:
        return "fog"
    if (ora["vento"] or 0) >= 39 or (ora["raffica"] or 0) >= 62:
        return "windy"
    n = ora["nubi"] or 0
    if n >= 80:
        return "cloudy"
    if n >= 30:
        return "partlycloudy"
    return "sunny" if ora["giorno"] else "clear-night"


def _fiducia(ora: dict, ore: float) -> str:
    """alta / media / bassa in base a quanto i modelli sono d'accordo e a quanto e' lontana l'ora."""
    if ora["n"] < 3:
        return "bassa"
    p = 0
    p += 2 if 30 < ora["prob"] < 70 else 1 if 15 < ora["prob"] < 85 else 0
    st, sv = ora["dt"], ora["dv"]
    p += 2 if st >= 6 else 1 if st >= 3.5 else 0
    p += 2 if sv >= 20 else 1 if sv >= 12 else 0
    p += 2 if ore > 120 else 1 if ore > 72 else 0
    return "alta" if p <= 1 else "media" if p <= 3 else "bassa"


def incrocia(dati: dict, adesso: float) -> dict:
    """Risposta Open-Meteo con piu' modelli -> previsione unica con il disaccordo fra i modelli."""
    h = dati["hourly"]
    tempi = h["time"]
    col = {}
    for v in ORARIE:
        for m in MODELLI:
            c = h.get(f"{v}_{m}")
            if c and any(x is not None for x in c):
                col[(v, m)] = c
    g = dati.get("daily") or {}
    albe = [x for k, c in sorted(g.items()) if k.startswith("sunrise") for x in c if x]
    tram = [x for k, c in sorted(g.items()) if k.startswith("sunset") for x in c if x]
    sole = sorted(set(zip(albe, tram)))
    usati: dict[str, int] = {}
    ore_out = []
    for i, t in enumerate(tempi):
        if t < adesso - 3600:
            continue
        ore = max(0.0, (t - adesso) / 3600)
        V = {v: {m: c[i] for m in MODELLI if (c := col.get((v, m))) and i < len(c) and c[i] is not None} for v in ORARIE}
        if len(V["temperature_2m"]) < 2:
            continue
        P = {v: _pesi(x, ore) for v, x in V.items()}
        for m in V["temperature_2m"]:
            usati[m] = int(ore)

        def quota(var, f):
            s = sum(P[var].values())
            return 100 * sum(P[var][m] for m, x in V[var].items() if f(x)) / s if s else 0.0

        W = [(V["wind_speed_10m"][m], V["wind_direction_10m"][m], P["wind_speed_10m"][m]) for m in V["wind_speed_10m"] if m in V["wind_direction_10m"]]
        sx = sum(s * p * math.sin(math.radians(d)) for s, d, p in W)
        cx = sum(s * p * math.cos(math.radians(d)) for s, d, p in W)
        ps = sum(P["precipitation"].values())
        T, S = V["temperature_2m"].values(), V["wind_speed_10m"].values()
        o = {
            "ts": t,
            "t": _r(_media(V["temperature_2m"], P["temperature_2m"], 2.0)),
            "um": _r(_media(V["relative_humidity_2m"], P["relative_humidity_2m"], 12), 0),
            "p": _r(_media(V["pressure_msl"], P["pressure_msl"], 1.5)),
            "nubi": _r(_media(V["cloud_cover"], P["cloud_cover"], 100), 0),
            "vento": _r(_media(V["wind_speed_10m"], P["wind_speed_10m"], 6), 0),
            "raffica": _r(_media(V["wind_gusts_10m"], P["wind_gusts_10m"], 12), 0),
            "rafmax": _r(max(V["wind_gusts_10m"].values(), default=None), 0),
            "dir": round(math.degrees(math.atan2(sx, cx)) % 360) if W and (sx or cx) else None,
            "prob": round(quota("precipitation", lambda x: x >= PIOVE)),
            "pioggia": _r(sum(x * P["precipitation"][m] for m, x in V["precipitation"].items()) / ps, 1) if ps else 0.0,
            "piomax": _r(max(V["precipitation"].values(), default=0.0)),
            "neve": _r(_media(V["snowfall"], P["snowfall"], 99) or 0.0),
            "temporale": round(quota("weather_code", lambda x: x >= 95)),
            "cape": _r(median(V["cape"].values()) if V["cape"] else None, 0),
            "nebbia": round(quota("weather_code", lambda x: x in (45, 48))),
            "n": len(V["temperature_2m"]),
            "npio": sum(x >= PIOVE for x in V["precipitation"].values()),
            "ntot": len(V["precipitation"]),
            "dt": _r(max(T) - min(T)),
            "dv": _r(max(S) - min(S), 0) if S else 0,
            "giorno": any(a <= t < b for a, b in sole) if sole else 7 <= datetime.fromtimestamp(t, timezone.utc).hour < 18,
        }
        o["cond"] = _cond(o)
        o["fid"] = _fiducia(o, ore)
        o["mod"] = {
            m: [_r(V["temperature_2m"].get(m)), _r(V["precipitation"].get(m)), _r(V["wind_speed_10m"].get(m), 0), _r(V["wind_gusts_10m"].get(m), 0), V["wind_direction_10m"].get(m)]
            for m in V["temperature_2m"]
        }
        ore_out.append(o)
    if not ore_out:
        raise ValueError("nessun modello disponibile per questo punto")
    return {"ore": ore_out, "modelli": [{"id": m, "nome": MODELLI[m][0], "ore": usati[m]} for m in MODELLI if m in usati], "sole": sole}


_GRAVITA = ["sunny", "clear-night", "partlycloudy", "cloudy", "windy", "fog", "rainy", "snowy-rainy", "snowy", "pouring", "lightning", "lightning-rainy"]


def giorni(ore: list[dict], tz) -> list[dict]:
    """Riassunto per giorno locale."""
    per: dict = {}
    for o in ore:
        per.setdefault(datetime.fromtimestamp(o["ts"], tz).date(), []).append(o)
    out = []
    for d, L in per.items():
        diurne = [o for o in L if o["giorno"]] or L
        gravi = [o["cond"] for o in L if _GRAVITA.index(o["cond"]) >= 6]
        if len(gravi) >= 2 or (gravi and len(L) < 6):
            cond = max(gravi, key=_GRAVITA.index)
        else:
            cond = Counter(o["cond"] for o in diurne).most_common(1)[0][0]
        T = [o["t"] for o in L if o["t"] is not None]
        forte = max(L, key=lambda o: o["raffica"] or 0)
        out.append(
            {
                "data": d.isoformat(),
                "ts": L[0]["ts"],
                "cond": "sunny" if cond == "clear-night" else cond,
                "max": max(T),
                "min": min(T),
                "pioggia": round(sum(o["pioggia"] for o in L), 1),
                "neve": round(sum(o["neve"] for o in L), 1),
                "prob": max(o["prob"] for o in L),
                "vento": max((o["vento"] or 0) for o in L),
                "raffica": forte["raffica"],
                "dir": forte["dir"],
                "temporale": max(o["temporale"] for o in L),
                "fid": min((o["fid"] for o in diurne), key=["bassa", "media", "alta"].index) if len(diurne) < 4 else Counter(o["fid"] for o in diurne).most_common(1)[0][0],
                "ore": len(L),
            }
        )
    return out
