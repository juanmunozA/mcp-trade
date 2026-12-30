"""Los estudios ya medidos de materias/red, en la forma que pinta el panel. No recalcula nada."""

from __future__ import annotations

import json
from pathlib import Path

RED = Path(__file__).resolve().parents[1] / "materias" / "red"


def leer(nombre: str) -> dict:
    try:
        return json.loads((RED / f"{nombre}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def evidencia() -> dict:
    v, est, h, pips = leer("ventaja"), leer("estaciones"), leer("hallazgos"), leer("tabla_pips")
    retro: dict = {}
    for clave, x in leer("retroceso").items():
        partes = clave.split("|")
        if len(partes) == 3 and "a_2R" in x:
            retro.setdefault((partes[0], partes[1]), {})[partes[2]] = x["a_2R"]
    filas = [{"lado": k[0], "regla": k[1], "tramos": t, "peor": min(x["r_medio"] for x in t.values())}
             for k, t in retro.items() if len(t) == 2]
    return {
        "ventaja": {k: v.get(k) for k in ("medido", "tramos", "probadas", "pasan", "criterio", "elegida")},
        "rebotes": {tf: {k: est[tf][k] for k in ("n", "prof_p50", "atr_p50", "atr_p75", "horas_p50", "llega", "por_pierna")}
                    | {"tramo_p50": est[tf]["fin_de_tramo"]["largo_atr_p50"]} for tf in ("M15", "H1", "H4") if tf in est},
        "retroceso": sorted(filas, key=lambda f: -f["peor"]),
        "investigador": {k: h.get(k) for k in ("medido", "probadas", "candidatos")} | {"reglas": len(h.get("reglas") or [])},
        "horas": {"medido": pips.get("medido"), "dias": pips.get("dias"),
                  "filas": [{"hora": int(k), "rango": f["rango_p50"] * pips["pip"]}
                            for k, f in pips.get("horizontes", {}).get("1h", {}).get("por_hora", {}).items()]},
    }
