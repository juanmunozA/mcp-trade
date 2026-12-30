from types import SimpleNamespace as N

import numpy as np
import pytest

from panel import mercado as M


@pytest.fixture(autouse=True)
def reglas(monkeypatch):
    monkeypatch.setenv("FONDEO_SALDO_INICIAL", "100000")
    monkeypatch.setenv("FONDEO_PERDIDA_DIARIA_PCT", "5")
    monkeypatch.setenv("FONDEO_PERDIDA_TOTAL_PCT", "10")


def op(neto, razon="Stop", dia=10):
    return {"neto": neto, "razon": razon, "dia": dia}


def test_suelos_salen_del_saldo_real_y_no_del_env():
    r = M._riesgo(N(balance=47466.0, equity=47400.0), {"inicial": 50000.0, "ops": [op(-34.0), op(-500.0, dia=9)]}, [], 10)
    assert r["inicio_dia"] == 47500.0
    assert (r["suelo_dia"], r["suelo_total"]) == (45000.0, 45000.0)
    assert (r["margen_dia"], r["margen_total"]) == (2400.0, 2400.0)
    assert (r["inicial"], r["declarado"]) == (50000.0, 100000.0)


@pytest.mark.parametrize("ops,racha", [
    ([op(-10), op(-10)], 2),
    ([op(-10), op(5, "Stop"), op(-10)], 1),
    ([op(-10), op(-10, "Manual")], 0),
    ([op(-10, dia=9), op(-10)], 1),
])
def test_stops_seguidos_solo_cuentan_hoy(ops, racha):
    assert M._riesgo(N(balance=50000.0, equity=50000.0), {"inicial": 50000.0, "ops": ops}, [], 10)["stops_seguidos"] == racha


def test_riesgo_abierto_y_posiciones_sin_stop():
    p = {"lote": 0.1, "contrato": 100.0}
    pos = [p | {"lado": 1, "precio": 3500.0, "sl": 3490.0}, p | {"lado": -1, "precio": 3500.0, "sl": 3520.0},
           p | {"lado": 1, "precio": 3500.0, "sl": 0.0}]
    r = M._riesgo(N(balance=50000.0, equity=50000.0), {"inicial": 50000.0, "ops": []}, pos, 10)
    assert (r["riesgo_abierto"], r["sin_stop"]) == (300.0, 1)


def test_historial_lee_el_saldo_de_arranque_anotado_como_charge():
    d = dict(commission=0.0, swap=0.0, fee=0.0, position_id=0, entry=0)
    trade = d | dict(position_id=7, symbol="XAUUSD", volume=0.1, reason=4)
    deals = [N(**d, type=4, profit=50000.0, time=0), N(**trade, type=1, profit=0.0, price=3500.0, time=86400),
             N(**(trade | {"entry": 1, "commission": -1.0}), type=0, profit=-50.0, price=3505.0, time=86400 + 600)]
    h = M._historial(N(history_deals_get=lambda *_: deals))
    assert h["inicial"] == 50000.0
    assert [(o["lado"], o["neto"], o["razon"]) for o in h["ops"]] == [(-1, -51.0, "Stop")]


def test_proyeccion_no_inventa_fuera_de_los_marcos_medidos():
    assert M._proyeccion(np.empty(0), "M5", None)["aplica"] is False
