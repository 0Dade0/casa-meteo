"""Parti comuni delle entita'."""
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import DOMAIN


def dispositivo(entry):
    return DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name="Casa Meteo", entry_type=DeviceEntryType.SERVICE)


def frase(x: dict | None) -> str | None:
    """Una riga leggibile per la notifica e la Home."""
    if not x or not x["copertura"]:
        return None
    mm = x["intensita"]
    forza = "pioggia debole" if mm < 2.5 else "pioggia" if mm < 10 else "pioggia forte" if mm < 30 else "nubifragio"
    if x["piove"]:
        s = "Sta piovendo" + (f", dovrebbe smettere fra circa {x['fine']} minuti" if x["fine"] else ", continua per almeno un'ora")
    elif x["inizio"] is not None:
        s = f"{forza.capitalize()} " + ("in arrivo adesso" if x["inizio"] == 0 else f"fra circa {x['inizio']} minuti") + (f", per circa {x['fine'] - x['inizio']} minuti" if x["fine"] else "")
    elif x["vicina"]:
        s = f"Nessuna pioggia prevista nella prossima ora. La più vicina è a {x['vicina']['km']} km verso {x['vicina']['da']}"
    else:
        s = "Nessuna pioggia entro 150 km"
    if (x.get("grandine") or 0) >= 40:
        s += f". Possibile grandine ({x['grandine']}%)"
    return s
