"""Calendario economico y titulares, de fuentes publicas y sin clave."""

from __future__ import annotations

import datetime as dt
import json
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

CALENDARIO = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
BUSQUEDAS = ("gold price OR XAUUSD OR Fed OR treasury yields OR dollar index when:2d", "gold price Fed when:2d", "gold price")
TITULARES = "https://news.google.com/rss/search?hl=en-US&gl=US&ceid=US:en&q="

_candado = threading.Lock()
_cache: dict = {}


def _bajar(url: str) -> bytes:
    pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (MCP Trade panel)"})
    with urllib.request.urlopen(pedido, timeout=15) as r:
        return r.read(4_000_000)


def _con_cache(clave: str, segundos: int, f) -> dict:
    """Si la fuente falla se sirve lo ultimo que se leyo, con su hora y el error a la vista."""
    with _candado:
        previo = _cache.get(clave)
        if previo and time.time() - previo["probado"] < (segundos if not previo["error"] else 120):
            return previo
        try:
            nuevo = {"items": f(), "leido": time.time(), "probado": time.time(), "error": ""}
        except Exception as exc:  # noqa: BLE001
            nuevo = {"items": previo["items"] if previo else [], "leido": previo["leido"] if previo else 0,
                     "probado": time.time(), "error": f"{type(exc).__name__}: {exc}"[:160]}
        _cache[clave] = nuevo
        return nuevo


def _calendario() -> list[dict]:
    out = []
    for e in json.loads(_bajar(CALENDARIO)):
        if e.get("country") != "USD":
            continue
        out.append({"t": dt.datetime.fromisoformat(e["date"]).timestamp(), "titulo": e["title"], "impacto": e["impact"],
                    "previsto": e.get("forecast", ""), "previo": e.get("previous", "")})
    return sorted(out, key=lambda e: e["t"])


def _titulares() -> list[dict]:
    # Google News a veces responde bien pero sin ningun titular
    for q in BUSQUEDAS:
        if out := _buscar(q):
            return out
    raise RuntimeError("Google News no devolvió titulares")


def _buscar(q: str) -> list[dict]:
    vistos, out = set(), []
    for it in ET.fromstring(_bajar(TITULARES + urllib.parse.quote(q))).iter("item"):
        medio = it.findtext("source") or ""
        titulo = (it.findtext("title") or "").removesuffix(f" - {medio}").strip()
        enlace = it.findtext("link") or ""
        if not titulo or titulo.lower() in vistos or not enlace.startswith("https://"):
            continue
        vistos.add(titulo.lower())
        out.append({"t": parsedate_to_datetime(it.findtext("pubDate")).timestamp(), "titulo": titulo,
                    "medio": medio, "enlace": enlace})
    return sorted(out, key=lambda e: -e["t"])[:40]


def calendario() -> dict:
    return _con_cache("calendario", 3600, _calendario)


def titulares() -> dict:
    return _con_cache("titulares", 600, _titulares)
