"""Radar: lettura delle immagini SRI, movimento della pioggia, previsione a 60 minuti.

Solo numpy e Pillow, nessuna dipendenza da Home Assistant: si prova da solo.
Griglia Radar-DPC: 1200 x 1400 celle da 1 km, Mercatore trasversa WGS84, centro 42 N 12,5 E.
"""
from __future__ import annotations

import base64
import io
import math

import numpy as np
from PIL import Image

NX, NY, X0, Y0 = 1200, 1400, -600_000.0, 650_000.0
LAT0, LON0 = math.radians(42.0), math.radians(12.5)
A, F = 6378137.0, 1 / 298.257223563
E2 = F * (2 - F)
EP2 = E2 / (1 - E2)
SOGLIA = 0.2  # mm/h: sotto e' rumore o qualche goccia


def _arco(phi):
    e2, e4, e6 = E2, E2**2, E2**3
    return A * (
        (1 - e2 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * phi
        - (3 * e2 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * np.sin(2 * phi)
        + (15 * e4 / 256 + 45 * e6 / 1024) * np.sin(4 * phi)
        - (35 * e6 / 3072) * np.sin(6 * phi)
    )


def cella(lat, lon):
    """(riga, colonna) con decimali; il centro della cella 0 e' 0."""
    phi, lam = np.radians(lat), np.radians(lon)
    s, c, t = np.sin(phi), np.cos(phi), np.tan(phi) ** 2
    n = A / np.sqrt(1 - E2 * s * s)
    cc = EP2 * c * c
    a = (lam - LON0) * c
    x = n * (a + (1 - t + cc) * a**3 / 6 + (5 - 18 * t + t * t + 72 * cc - 58 * EP2) * a**5 / 120)
    y = (
        _arco(phi)
        - _arco(LAT0)
        + n
        * np.tan(phi)
        * (a * a / 2 + (5 - t + 9 * cc + 4 * cc * cc) * a**4 / 24 + (61 - 58 * t + t * t + 600 * cc - 330 * EP2) * a**6 / 720)
    )
    return (Y0 - y) / 1000 - 0.5, (x - X0) / 1000 - 0.5


def leggi(dati: bytes) -> np.ndarray:
    """GeoTIFF -> mm/h in uint16 centesimi; 65535 = nessun dato."""
    with Image.open(io.BytesIO(dati)) as im:
        if im.size != (NX, NY):
            raise ValueError(f"griglia radar inattesa: {im.size}")
        v = np.asarray(im, dtype=np.float32)
    ok = np.isfinite(v) & (v >= 0)
    out = np.full(v.shape, 65535, np.uint16)
    out[ok] = np.minimum(v[ok] * 100, 65000).astype(np.uint16)
    return out


def ritaglio(g: np.ndarray, r: float, c: float, m: int) -> np.ndarray:
    """Quadrato di lato 2m+1 centrato sulla cella, in mm/h, NaN fuori copertura."""
    r, c = round(r), round(c)
    out = np.full((2 * m + 1, 2 * m + 1), np.nan, np.float32)
    r0, r1, c0, c1 = max(0, r - m), min(NY, r + m + 1), max(0, c - m), min(NX, c + m + 1)
    if r0 < r1 and c0 < c1:
        p = g[r0:r1, c0:c1]
        out[r0 - r + m : r1 - r + m, c0 - c + m : c1 - c + m] = np.where(p == 65535, np.nan, p / 100.0)
    return out


def _spostamento(a: np.ndarray, b: np.ndarray, maxs: int):
    """Spostamento (righe, colonne) fra due immagini, dove a e' piu' larga di b di maxs celle per lato.

    Cerca b dentro a con la correlazione normalizzata: il ritaglio non frena le celle vicine al bordo.
    """
    a, b = (np.log1p(np.nan_to_num(x) * 5) for x in (a, b))
    if (a > 0.7).sum() < 40 or (b > 0.7).sum() < 40:
        return None
    b = b - b.mean()
    n, w = a.shape[0], b.shape[0]
    k = np.fft.irfft2(np.fft.rfft2(a) * np.conj(np.fft.rfft2(b, (n, n))), (n, n))[: 2 * maxs + 1, : 2 * maxs + 1]

    def somme(x):
        s = np.pad(x.astype(np.float64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        return s[w:, w:] - s[:-w, w:] - s[w:, :-w] + s[:-w, :-w]

    var = somme(a * a) - somme(a) ** 2 / (w * w)
    k = k / np.sqrt(np.maximum(var, 1e-3 * w * w) * (b * b).sum())
    i, j = np.unravel_index(int(k.argmax()), k.shape)
    q = float(k[i, j])

    def fine(m, z, p):
        d = m - 2 * z + p
        return 0.0 if d >= 0 else max(-0.5, min(0.5, 0.5 * (m - p) / d))

    di = fine(k[i - 1, j], k[i, j], k[i + 1, j]) if 0 < i < 2 * maxs else 0.0
    dj = fine(k[i, j - 1], k[i, j], k[i, j + 1]) if 0 < j < 2 * maxs else 0.0
    # il pezzo trovato in a alla riga i era in quella posizione prima: si e' mosso di maxs - i
    return maxs - i - di, maxs - j - dj, q


def movimento(quadri: list[tuple[int, np.ndarray]], r: float, c: float):
    """Movimento in celle al minuto attorno al punto. quadri: (epoch s, griglia) dal piu' vecchio al piu' nuovo."""
    t1, g1 = quadri[-1]
    stime = []
    for m in (60, 120):
        b = ritaglio(g1, r, c, m)
        for t0, g0 in quadri[:-1]:
            dt = (t1 - t0) / 60
            if not 9 <= dt <= 21:
                continue
            k = int(min(m / 2, 2.2 * dt))
            s = _spostamento(ritaglio(g0, r, c, m + k), b, k)
            if s and s[2] >= 0.35:
                stime.append((s[0] / dt, s[1] / dt, s[2]))
        if stime:
            break
    if not stime:
        return None
    p = np.array([s[2] for s in stime])
    return (
        float(np.average([s[0] for s in stime], weights=p)),
        float(np.average([s[1] for s in stime], weights=p)),
        float(p.mean()),
    )


def _valori(q: np.ndarray, r: float, c: float, raggio: float) -> np.ndarray:
    m = q.shape[0] // 2
    k = int(math.ceil(raggio))
    ri, ci = round(r), round(c)
    if not (k <= ri + m < q.shape[0] - k and k <= ci + m < q.shape[0] - k):
        return np.array([], np.float32)
    w = q[ri + m - k : ri + m + k + 1, ci + m - k : ci + m + k + 1]
    yy, xx = np.mgrid[-k : k + 1, -k : k + 1]
    v = w[(yy * yy + xx * xx) <= raggio * raggio + 0.01]
    return v[np.isfinite(v)]


def previsione(quadri, lat: float, lon: float, adesso: float, minuti: int = 60) -> dict:
    """Pioggia sul punto da adesso a +60 minuti, spostando l'ultima immagine lungo il movimento misurato."""
    r, c = (float(z) for z in cella(lat, lon))
    t1, g1 = quadri[-1]
    eta = max(0.0, (adesso - t1) / 60)
    q = ritaglio(g1, r, c, 150)
    copertura = 0 <= r < NY and 0 <= c < NX and _valori(q, 0, 0, 3).size > 0
    mov = movimento(quadri, r, c)
    vr, vc = (mov[0], mov[1]) if mov else (0.0, 0.0)
    linea = []
    for m in range(0, minuti + 1, 5):
        d = eta + m
        v = _valori(q, -vr * d, -vc * d, min(6.0, 1.5 + d * 0.06))
        if v.size:
            linea.append({"min": m, "mm": round(float(v.mean()), 2), "max": round(float(np.percentile(v, 90)), 1), "area": round(float((v >= SOGLIA).mean()) * 100)})
    bagnato = [x["area"] >= 50 for x in linea]
    qui = _valori(q, -vr * eta, -vc * eta, 1.5)
    piove = bool(qui.size and (qui >= SOGLIA).mean() >= 0.5)
    inizio = fine = None
    if not piove:
        for i, b in enumerate(bagnato):
            if b and (i + 1 >= len(bagnato) or bagnato[i + 1]):
                inizio = linea[i]["min"]
                break
    if piove or inizio is not None:
        da = 0 if piove else next(i for i, x in enumerate(linea) if x["min"] == inizio)
        for i in range(da + 1, len(linea)):
            if not bagnato[i] and (i + 1 >= len(linea) or not bagnato[i + 1]):
                fine = linea[i]["min"]
                break
    # pioggia piu' vicina, anche se non viene verso il punto
    yy, xx = np.mgrid[-150:151, -150:151]
    dist = np.hypot(yy, xx)
    dist = np.where(np.nan_to_num(q) >= SOGLIA, dist, np.inf)
    k = np.unravel_index(int(dist.argmin()), dist.shape)
    vicina = None
    if np.isfinite(dist[k]):
        vicina = {"km": round(float(dist[k])), "da": bussola(math.degrees(math.atan2(xx[k], -yy[k])))}
    vel = math.hypot(vr, vc) * 60
    return {
        "copertura": bool(copertura),
        "immagine": int(t1),
        "ritardo": round(eta),
        "piove": piove,
        "inizio": inizio,
        "fine": fine,
        "intensita": max((x["max"] for x, b in zip(linea, bagnato) if b), default=0.0),
        "linea": linea,
        "vicina": vicina,
        "velocita": round(vel) if mov else None,
        "verso": bussola(math.degrees(math.atan2(vc, -vr))) if mov and vel >= 5 else None,
        "qualita": round(mov[2], 2) if mov else None,
    }


def cella_forte(quadri, lat: float, lon: float, adesso: float, minuti: int = 45, raggio: float = 8.0, soglia: float = 20.0) -> dict | None:
    """Primo rovescio forte (almeno 3 celle da 1 km) che passa entro 8 km dal punto nei prossimi minuti."""
    r, c = (float(z) for z in cella(lat, lon))
    t1, g1 = quadri[-1]
    q, mov = ritaglio(g1, r, c, 150), movimento(quadri, r, c) or (0.0, 0.0, 0.0)
    primo, picco = None, 0.0
    for m in range(0, minuti + 1, 5):
        d = max(0.0, (adesso - t1) / 60) + m
        v = np.sort(_valori(q, -mov[0] * d, -mov[1] * d, raggio))
        if v.size >= 3 and v[-3] >= soglia:
            primo = m if primo is None else primo
            picco = max(picco, float(v[-3]))
    return None if primo is None else {"min": primo, "mm": round(picco)}


def bussola(g: float) -> str:
    return ["nord", "nord-est", "est", "sud-est", "sud", "sud-ovest", "ovest", "nord-ovest"][round((g % 360) / 45) % 8]


SCALA = [(0.2, (120, 190, 255, 150)), (1, (60, 140, 255, 185)), (2.5, (40, 200, 120, 200)), (5, (250, 220, 60, 215)), (10, (255, 150, 40, 225)), (20, (240, 60, 60, 235)), (50, (200, 60, 220, 240))]


def _colora(v: np.ndarray) -> str:
    img = np.zeros((*v.shape, 4), np.uint8)
    x = np.nan_to_num(v)
    for s, col in SCALA:
        img[x >= s] = col
    b = io.BytesIO()
    Image.fromarray(img, "RGBA").quantize(16).save(b, "PNG", optimize=True)
    return base64.b64encode(b.getvalue()).decode()


def mappe(quadri, lat: float, lon: float, adesso: float, km: float = 220, px: int = 300) -> dict:
    """Immagini in Mercatore web pronte da sovrapporre alla mappa: passato e previsione a 60 minuti."""
    dl = math.degrees(km / 2 / 6371.0) / math.cos(math.radians(lat))
    mx = lambda la: math.log(math.tan(math.pi / 4 + math.radians(la) / 2))
    y = mx(lat)
    dy = math.radians(dl)
    lo = np.linspace(lon - dl, lon + dl, px)
    la = np.degrees(2 * np.arctan(np.exp(np.linspace(y + dy, y - dy, px))) - math.pi / 2)
    LO, LA = np.meshgrid(lo, la)
    R, C = cella(LA, LO)
    r0, c0 = (float(z) for z in cella(lat, lon))
    mov = movimento(quadri, r0, c0)

    def campiona(g, dr=0.0, dc=0.0):
        ri, ci = np.rint(R - dr).astype(int), np.rint(C - dc).astype(int)
        ok = (ri >= 0) & (ri < NY) & (ci >= 0) & (ci < NX)
        v = np.zeros(R.shape, np.float32)
        p = g[ri[ok], ci[ok]]
        v[ok] = np.where(p == 65535, 0, p / 100.0)
        return v

    out = [{"t": int(t), "prev": False, "png": _colora(campiona(g))} for t, g in quadri]
    t1, g1 = quadri[-1]
    if mov:
        for m in range(10, 61, 10):
            t = adesso + m * 60
            d = (t - t1) / 60
            out.append({"t": int(t), "prev": True, "png": _colora(campiona(g1, mov[0] * d, mov[1] * d))})
    return {"lat": lat, "lon": lon, "dl": dl, "quadri": out}


def vicino(g: np.ndarray, lat: float, lon: float, km: int, soglia: float = 0.5) -> bool:
    r, c = cella(lat, lon)
    return bool((np.nan_to_num(ritaglio(g, float(r), float(c), km)) >= soglia).sum() >= 5)
