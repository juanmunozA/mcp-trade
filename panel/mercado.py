"""Lectura en vivo de MT5 para el panel. No tiene ninguna funcion que mande ordenes."""

from __future__ import annotations

import datetime as dt
import os
import threading
import time
from collections import defaultdict
from zoneinfo import ZoneInfo

import numpy as np

from materias import sesiones as S
from materias.red import terminal as T
from materias.red import utbot as U
from materias.red import ventaja as V
from materias.red.zonas import series
from panel import estudios

NY = ZoneInfo("America/New_York")
DESFASE = 7 * 3600                       # hora NY = hora del servidor - 7 h
MARCOS = ("M5", "M15", "M30", "H1", "H4", "D1")
RAZON = {0: "Manual", 1: "Móvil", 2: "Web", 3: "EA", 4: "Stop", 5: "Objetivo", 6: "Stop out"}
MIN_PIERNA = 4.0
HORIZONTE = {"M15": 96, "H1": 120, "H4": 60}

_candado = threading.RLock()             # la libreria de MT5 no admite llamadas concurrentes
_mt5 = None
_reintento = 0.0
_error = ""
_cache: dict = {}


def _terminal():
    global _mt5, _reintento, _error
    if _mt5 is not None and _mt5.terminal_info() is not None and _mt5.account_info() is not None:
        return _mt5
    _mt5 = None
    if time.time() < _reintento:
        raise RuntimeError(_error)
    try:
        _mt5 = T.conectar()
    except Exception as exc:
        _reintento, _error = time.time() + 20, str(exc)
        raise
    return _mt5


def _guardado(clave, segundos: float, f):
    ahora = time.time()
    if clave in _cache and ahora - _cache[clave][0] < segundos:
        return _cache[clave][1]
    valor = f()
    _cache[clave] = (ahora, valor)
    return valor


def _reloj(t, tf: str = "") -> int:
    """Hora de NY escrita como si fuera UTC, que es lo que pinta el grafico."""
    return int(t) if tf == "D1" else int(t) - DESFASE


# ── cuenta ──────────────────────────────────────────────────────────────
def _historial(m) -> dict:
    deals = m.history_deals_get(dt.datetime(2000, 1, 1), dt.datetime.now() + dt.timedelta(days=3))
    if deals is None:
        raise RuntimeError(f"MT5 no devolvió el historial: {m.last_error()}")
    pos = defaultdict(lambda: ([], []))
    for d in deals:
        if d.type in (0, 1) and d.position_id:
            pos[d.position_id][0 if d.entry == 0 else 1].append(d)
    ops = []
    for pid, (ent, sal) in pos.items():
        vin, vout = sum(d.volume for d in ent), sum(d.volume for d in sal)
        if not ent or not sal or vout + 1e-9 < vin:
            continue
        a, z = min(ent, key=lambda d: d.time), max(sal, key=lambda d: d.time)
        abre = dt.datetime.fromtimestamp(_reloj(a.time), dt.UTC)
        ops.append({
            "id": int(pid), "simbolo": a.symbol, "lado": 1 if a.type == 0 else -1, "lote": round(vin, 2),
            "abre": _reloj(a.time), "cierra": _reloj(z.time), "dia": int(z.time) // 86400,
            "entrada": sum(d.price * d.volume for d in ent) / vin,
            "salida": sum(d.price * d.volume for d in sal) / vout,
            "neto": round(sum(d.profit + d.commission + d.swap + d.fee for d in ent + sal), 2),
            "razon": RAZON.get(z.reason, str(z.reason)), "hora": abre.hour,
            "sesion": next(iter(S.en_ventanas(abre, S.KILLZONES)), "fuera"),
        })
    ops.sort(key=lambda o: o["cierra"])
    # FundedNext anota el saldo de arranque como «charge» (tipo 4), no como deposito
    inicial = next((d.profit for d in deals if d.type not in (0, 1) and d.profit > 0), 0.0)
    return {"ops": ops, "inicial": inicial or float(os.getenv("FONDEO_SALDO_INICIAL") or 0)}


def _riesgo(cu, hist: dict, posiciones, dia_srv: int) -> dict:
    """Suelos de FundedNext: el del dia sale del balance al empezar el dia; el total es fijo."""
    inicial = hist["inicial"]
    declarado = float(os.getenv("FONDEO_SALDO_INICIAL") or 0)
    pdia = float(os.getenv("FONDEO_PERDIDA_DIARIA_PCT") or 5)
    ptot = float(os.getenv("FONDEO_PERDIDA_TOTAL_PCT") or 10)
    hoy = [o for o in hist["ops"] if o["dia"] == dia_srv]
    cerrado = sum(o["neto"] for o in hoy)
    inicio_dia = cu.balance - cerrado
    suelo_dia, suelo_total = inicio_dia - inicial * pdia / 100, inicial * (1 - ptot / 100)
    racha = 0
    for o in reversed(hoy):
        if o["neto"] >= 0 or o["razon"] != "Stop":
            break
        racha += 1
    riesgo_abierto, sin_stop = 0.0, 0
    for p in posiciones:
        if not p["sl"]:
            sin_stop += 1
        else:
            riesgo_abierto += max(0.0, (p["precio"] - p["sl"]) * p["lado"]) * p["lote"] * p["contrato"]
    return {
        "inicial": inicial, "declarado": declarado, "pct_dia": pdia, "pct_total": ptot,
        "inicio_dia": round(inicio_dia, 2), "cerrado_hoy": round(cerrado, 2), "ops_hoy": len(hoy),
        "suelo_dia": round(suelo_dia, 2), "suelo_total": round(suelo_total, 2),
        "margen_dia": round(cu.equity - suelo_dia, 2), "margen_total": round(cu.equity - suelo_total, 2),
        "tope_dia": round(inicial * pdia / 100, 2), "tope_total": round(inicial * ptot / 100, 2),
        "stops_seguidos": racha, "riesgo_abierto": round(riesgo_abierto, 2), "sin_stop": sin_stop,
    }


def vivo(tf: str) -> dict:
    with _candado:
        m = _terminal()
        cu, tk = m.account_info(), m.symbol_info_tick("XAUUSD")
        info = m.symbol_info("XAUUSD")
        barra = m.copy_rates_from_pos("XAUUSD", getattr(m, f"TIMEFRAME_{tf}"), 0, 1)
        crudas = m.positions_get()
        if cu is None or tk is None or info is None or barra is None or not len(barra) or crudas is None:
            raise RuntimeError(f"MT5 no devolvió datos: {m.last_error()}")
        posiciones = []
        for p in crudas:
            s = m.symbol_info(p.symbol)
            posiciones.append({"id": p.ticket, "simbolo": p.symbol, "lado": 1 if p.type == 0 else -1, "lote": p.volume,
                               "entrada": p.price_open, "precio": p.price_current, "sl": p.sl, "tp": p.tp,
                               "pl": round(p.profit + p.swap, 2), "contrato": s.trade_contract_size if s else 100.0})
        hist = _guardado(("hist", cu.login, cu.balance), 15, lambda: _historial(m))
    ahora = dt.datetime.now(NY)
    reloj_srv = int(ahora.replace(tzinfo=dt.UTC).timestamp()) + DESFASE
    b = barra[0]
    return {
        "bid": tk.bid, "ask": tk.ask, "edad": max(0, reloj_srv - int(tk.time)),
        "barra": {"time": _reloj(b["time"], tf), "open": float(b["open"]), "high": float(b["high"]),
                  "low": float(b["low"]), "close": float(b["close"])},
        "cuenta": {"id": f"••{str(cu.login)[-4:]}", "servidor": cu.server,
                   "real": cu.trade_mode != 0, "balance": cu.balance, "equity": cu.equity, "moneda": cu.currency},
        "contrato": info.trade_contract_size, "paso": info.volume_step, "lote_min": info.volume_min,
        "lote_max": info.volume_max, "posiciones": posiciones,
        "riesgo": _riesgo(cu, hist, posiciones, reloj_srv // 86400),
        "sesion": S.estado(ahora) | {"proxima": S.proxima_operable(ahora), "finde": ahora.weekday() >= 5},
    }


def cuenta() -> dict:
    with _candado:
        m = _terminal()
        cu = m.account_info()
        hist = _guardado(("hist", cu.login, cu.balance), 15, lambda: _historial(m))
    return {"inicial": hist["inicial"], "balance": cu.balance, "ops": hist["ops"]}


# ── grafico ─────────────────────────────────────────────────────────────
def _sistema(m5: np.ndarray) -> dict:
    """La configuracion elegida por ventaja.py: su linea, sus señales y si esta dentro o fuera."""
    e = V.datos().get("elegida")
    if not e:
        return {}
    seg = V.MARCOS[e["marco"]]
    b = U.agrupar(m5, seg)
    if (int(m5["time"][-1]) + 300) % seg:
        b = {k: x[:-1] for k, x in b.items()}
    src, st, co, ve = U.utbot(b, e["a"], e["atr"], e["heikin"])
    tend, h4 = np.sign(b["c"] - U.ema(b["c"], 200)), V._h4(m5, b, seg)
    senales = []
    for i in np.flatnonzero(co | ve):
        if i < 250:
            continue
        d = 1 if co[i] else -1
        pasa = ("ema200" not in e["filtro"] or tend[i] == d) and ("h4" not in e["filtro"] or h4[i] == d)
        senales.append({"time": _reloj(b["t"][i]), "lado": d, "entrada": bool(pasa), "precio": float(b["c"][i])})
    return {"nombre": V.nombre(e), "marco": {"15M": "M15", "30M": "M30", "1H": "H1"}[e["marco"]],
            "lado": 1 if src[-1] > st[-1] else -1, "linea": float(st[-1]), "tendencia": int(tend[-1]), "h4": int(h4[-1]),
            "ultima": senales[-1] if senales else None, "cierre": _reloj(b["t"][-1] + seg),
            "medida": e["tramos"][2], "racha": e["peor_racha_perdidas"],
            "_linea": [{"time": _reloj(t), "value": round(float(x), 2)} for t, x in zip(b["t"][250:], st[250:], strict=True)],
            "_senales": senales}


def _proyeccion(v: np.ndarray, tf: str, viva) -> dict:
    """Donde va el movimiento en curso frente a lo medido en estaciones.json."""
    med = estudios.leer("estaciones").get(tf)
    if not med:
        return {"aplica": False, "motivo": "Lo medido cubre 15M, 1H y 4H. Cambia a uno de esos marcos."}
    h, lo, c = v["high"], v["low"], v["close"]
    a = U.atr(h, lo, c, 14)
    piv = series(h, lo, a, 2.0)
    if len(piv) < 2:
        return {"aplica": False, "motivo": "No hay suficientes giros confirmados."}
    (_, _, A, _), (iB, ic, B, tipo) = piv[-2], piv[-1]
    d = -tipo
    ext = float(max(h[iB + 1:].max(initial=B), viva["high"]) if d > 0 else min(lo[iB + 1:].min(initial=B), viva["low"]))
    prof, pierna = abs(ext - B), abs(B - A)
    base = {"desde": float(B), "desde_t": _reloj(v["time"][iB]), "extremo": ext, "lado": d, "atr": float(a[-1]),
            "pierna_atr": pierna / float(a[ic]), "recorrido_atr": prof / float(a[iB])}
    if pierna / a[ic] < MIN_PIERNA:
        return base | {"aplica": False, "motivo": f"La pierna anterior midió {pierna / a[ic]:.1f} ATR y el estudio empieza en 4."}
    roto = (h[iB + 1:] > B).any() if d < 0 else (lo[iB + 1:] < B).any()
    if roto or len(v) - 1 - iB > HORIZONTE[tf]:
        return base | {"aplica": False, "motivo": "El rebote ya terminó según la definición del estudio."}
    pa = pierna / a[ic]
    banda = "4-6 ATR" if pa < 6 else "6-10 ATR" if pa < 10 else "10+ ATR"
    x = med["por_pierna"].get(banda)
    if not x:
        return base | {"aplica": False, "motivo": "No hay muestra para una pierna de este tamaño."}
    niveles = np.array([0.0] + [float(k) for k in x["llega"]])
    prob = np.array([100.0] + list(x["llega"].values()))
    va = 100 * prof / pierna
    p_va = float(np.interp(va, niveles, prob))
    return base | {
        "aplica": True, "banda": banda, "n": x["n"], "va_pct": va, "horas": med["horas_p50"],
        "p50": float(B + d * med["atr_p50"] * a[iB]), "p75": float(B + d * med["atr_p75"] * a[iB]),
        "atr_p50": med["atr_p50"], "atr_p75": med["atr_p75"],
        "niveles": [{"pct": float(n), "precio": float(B + d * n / 100 * pierna),
                     "prob": 100.0 if n <= va else round(100 * float(p) / p_va, 0), "hecho": bool(n <= va)}
                    for n, p in zip(niveles[1:], prob[1:], strict=True)],
    }


def grafico(tf: str) -> dict:
    with _candado:
        m = _terminal()
        v = T.velas(m, tf, 1500)
        viva = m.copy_rates_from_pos("XAUUSD", getattr(m, f"TIMEFRAME_{tf}"), 0, 1)[0]
        dia, sem = T.velas(m, "D1", 3), T.velas(m, "W1", 3)
        m15 = T.velas(m, "M15", 300)
        ult = int(T.velas(m, "M5", 2)["time"][-1])
        sis = _guardado(("sistema", ult), 3600, lambda: _sistema(T.velas(m, "M5", 12500)))
        for k in [k for k in _cache if k[0] == "sistema" and k[1] != ult]:
            del _cache[k]
    e = U.ema(v["close"], 200)
    corte = slice(-800, None)
    desde = _reloj(v["time"][corte][0], tf)
    propio = sis and sis["marco"] == tf
    return {
        "tf": tf,
        "velas": [{"time": _reloj(x["time"], tf), "open": float(x["open"]), "high": float(x["high"]),
                   "low": float(x["low"]), "close": float(x["close"])} for x in v[corte]],
        "ema": [{"time": _reloj(t, tf), "value": round(float(y), 2)}
                for t, y in zip(v["time"][corte], e[corte], strict=True)],
        "linea": [x for x in sis["_linea"] if x["time"] >= desde] if propio else [],
        "senales": [x for x in sis["_senales"] if x["time"] >= desde] if propio else [],
        "sistema": {k: x for k, x in sis.items() if k[0] != "_"},
        "proyeccion": _proyeccion(v, tf, viva),
        "atr15": float(U.atr(m15["high"], m15["low"], m15["close"], 14)[-1]),
        "niveles": {"Máx. ayer": float(dia["high"][-1]), "Mín. ayer": float(dia["low"][-1]),
                    "Máx. semana ant.": float(sem["high"][-1]), "Mín. semana ant.": float(sem["low"][-1])},
    }
