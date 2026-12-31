"""Quando avvisare: vento forte e temporali. Solo libreria standard, si prova da solo."""
from __future__ import annotations

import math
from datetime import datetime

ORE_VENTO = 12
ORE_TEMPORALE = 6
SETTORI = ["nord", "nord-est", "est", "sud-est", "sud", "sud-ovest", "ovest", "nord-ovest"]
GIORNI = ["luned\u00ec", "marted\u00ec", "mercoled\u00ec", "gioved\u00ec", "venerd\u00ec", "sabato", "domenica"]


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distanza fra due punti vicini."""
    return math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(math.radians((a[0] + b[0]) / 2))) * 111.2


def _quando(ts: int, adesso: float, tz) -> str:
    d, o = datetime.fromtimestamp(ts, tz), datetime.fromtimestamp(adesso, tz)
    return f"verso le {d.hour}" + ("" if d.date() == o.date() else f" di {GIORNI[d.weekday()]}")


def vento(ore: list[dict], adesso: float, soglia: float, tz) -> dict | None:
    """Raffica piu' forte nelle prossime 12 ore, con quanti modelli superano la soglia nell'ora peggiore."""
    L = [o for o in ore if adesso - 3600 < o["ts"] <= adesso + ORE_VENTO * 3600 and o["raffica"] is not None]
    if not L:
        return None
    p = max(L, key=lambda o: o["raffica"])
    v = [m[3] for m in p["mod"].values() if m[3] is not None]
    sopra = sum(x >= soglia for x in v)
    accordo = "basso" if len(v) < 3 or sopra < 0.7 * len(v) or max(v) - min(v) > 0.6 * p["raffica"] else "buono"
    testo = f"Raffiche fino a {p['raffica']:.0f} km/h"
    if p["dir"] is not None:
        testo += f" da {SETTORI[round(p['dir'] / 45) % 8]}"
    testo += f" {_quando(p['ts'], adesso, tz)}"
    if v:
        testo += f". {sopra} modelli su {len(v)} superano i {soglia:.0f} km/h"
        if accordo == "basso":
            testo += f", ma sono poco d'accordo (da {min(v):.0f} a {max(v):.0f}): ricontrolla pi\u00f9 tardi"
    return {"raffica": p["raffica"], "ora": p["ts"], "accordo": accordo, "soglia": soglia, "testo": testo + "."}


def temporale(ore: list[dict], adesso: float, tz) -> dict | None:
    """Ora con piu' modelli che vedono temporali, nelle prossime 6 ore."""
    L = [o for o in ore if adesso - 3600 < o["ts"] <= adesso + ORE_TEMPORALE * 3600]
    if not L:
        return None
    p = max(L, key=lambda o: o["temporale"])
    return {"prob": p["temporale"], "ora": p["ts"], "testo": f"Temporale previsto dai modelli {_quando(p['ts'], adesso, tz)} ({p['temporale']}% dei modelli). È una previsione, non un temporale visto sul radar."}


def instabile(ore: list[dict] | None, adesso: float) -> bool:
    """I modelli ammettono temporali adesso? Serve a non scambiare una pioggia forte invernale per un temporale."""
    return any(adesso - 3600 < o["ts"] <= adesso + 7200 and (o["temporale"] >= 10 or (o["cape"] or 0) >= 300) for o in ore or [])


def in_arrivo(cella: dict | None, inst: bool) -> bool:
    return bool(cella and (inst or cella["mm"] >= 50))


def frase_cella(c: dict) -> str:
    q = "gi\u00e0 vicino a te" if c["min"] == 0 else f"vicino a te fra circa {c['min']} minuti"
    return f"Probabile temporale sul radar: rovescio da {c['mm']:.0f} mm/h {q}. I fulmini non si vedono: se sei in pesca chiudi le canne e allontanati dall'acqua."
