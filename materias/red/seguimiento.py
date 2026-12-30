"""
Excel de seguimiento y metas de la cuenta de fondeo (FundedNext).

Lee del MT5 portable de fondeo (por ruta, SIN login: no cambia la cuenta del
terminal) todas las operaciones cerradas y rehace el libro:

  Resumen      totales, ciclo en curso, riesgo y graficos
  Ciclos       ciclos de N dias habiles con su meta (por defecto 5 dias / 3000 USD)
  Diario       un renglon por dia FundedNext (el dia corta a las 17:00 NY)
  Operaciones  una fila por posicion cerrada (horas en NY)
  Horas        resultado por hora NY, por killzone y por lado
  Config       los datos que el usuario puede cambiar (celdas en azul)

Todo lo calculado son formulas de Excel; el script solo escribe los datos
de MT5. Las notas que el usuario escriba (columnas amarillas) y la Config se
conservan al rehacer el libro.

Pensado para el Programador de tareas, cada dia a medianoche:
    python -m materias.red.seguimiento
La ruta del libro sale de SEGUIMIENTO_XLSX (si no, el Escritorio). El libro
lleva el numero de cuenta: no va al repo.
"""

from __future__ import annotations

import datetime as dt
import os
import sys
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402
from openpyxl.chart import BarChart, LineChart, Reference  # noqa: E402
from openpyxl.comments import Comment  # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

LOG = RAIZ / "state" / "red" / "seguimiento.log"
SERVIDOR_MENOS_NY = 7                     # hora NY = hora del servidor - 7 h
CICLOS = 12                               # filas de Ciclos; Diario = CICLOS x dias por ciclo
OP0, OPN = 5, 2000                        # filas de datos de Operaciones
D0 = 5                                    # primera fila de Diario
RAZON = {0: "Manual", 1: "Movil", 2: "Web", 3: "EA", 4: "Stop (SL)", 5: "Objetivo (TP)", 6: "Stop out"}

# ── estilo ──────────────────────────────────────────────────────────────
F = "Arial"
TIT = Font(name=F, size=14, bold=True, color="1F3864")
SUB = Font(name=F, size=9, italic=True, color="595959")
CAB = Font(name=F, size=10, bold=True, color="FFFFFF")
NOR = Font(name=F, size=10)
NEG = Font(name=F, size=10, bold=True)
AZUL = Font(name=F, size=10, color="0000FF")
FCAB = PatternFill("solid", fgColor="1F3864")
FAMA = PatternFill("solid", fgColor="FFFF00")
FGRIS = PatternFill("solid", fgColor="F2F2F2")
LINEA = Border(bottom=Side(style="thin", color="D9D9D9"))
USD = '"$"#,##0.00;[Red]-"$"#,##0.00;"-"'
PCT = '0.0%;[Red]-0.0%;"-"'
FECHA = "dd/mm/yyyy"
FHORA = "dd/mm/yyyy hh:mm"
HORA = "hh:mm"


def _log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M} {msg}\n")
    print(msg, flush=True)


def ruta_libro() -> Path:
    return Path(os.getenv("SEGUIMIENTO_XLSX") or Path.home() / "Desktop" / "Seguimiento FundedNext.xlsx")


def ahora_ny() -> dt.datetime:
    from zoneinfo import ZoneInfo
    return dt.datetime.now(ZoneInfo("America/New_York")).replace(tzinfo=None)


# ── lectura de MT5 ──────────────────────────────────────────────────────
def leer_mt5() -> dict:
    """Posiciones cerradas, deposito inicial y estado de la cuenta, solo lectura."""
    from materias.red import terminal as T
    m = T.conectar()
    try:
        cuenta = m.account_info()
        deals = m.history_deals_get(dt.datetime(2000, 1, 1), dt.datetime.now() + dt.timedelta(days=3)) or ()
        abiertas = m.positions_get() or ()
    finally:
        m.shutdown()
    srv = lambda s: dt.datetime(1970, 1, 1) + dt.timedelta(seconds=int(s))           # hora del servidor
    ny = lambda s: srv(s) - dt.timedelta(hours=SERVIDOR_MENOS_NY)
    deposito, pos = 0.0, defaultdict(lambda: {"in": [], "out": []})
    for d in deals:
        if d.type == 2:                                                             # balance: deposito/retiro
            deposito += d.profit
        elif d.type in (0, 1) and d.position_id:
            pos[d.position_id]["in" if d.entry == 0 else "out"].append(d)
    ops = []
    for pid, p in pos.items():
        vin = sum(d.volume for d in p["in"])
        vout = sum(d.volume for d in p["out"])
        if not p["in"] or not p["out"] or vout + 1e-9 < vin:
            continue                                                                # sigue abierta
        dentro = min(p["in"], key=lambda d: d.time)
        ultimo = max(p["out"], key=lambda d: d.time)
        todos = p["in"] + p["out"]
        ops.append({
            "ticket": int(pid),
            "dia": srv(ultimo.time).date(),                                         # el dia FundedNext es el del servidor
            "abre": ny(dentro.time),
            "cierra": ny(ultimo.time),
            "tipo": "Compra" if dentro.type == 0 else "Venta",
            "lote": round(vin, 2),
            "entrada": round(sum(d.price * d.volume for d in p["in"]) / vin, 2),
            "salida": round(sum(d.price * d.volume for d in p["out"]) / vout, 2),
            "bruto": round(sum(d.profit for d in todos), 2),
            "costes": round(sum(d.commission + d.swap + d.fee for d in todos), 2),
            "razon": RAZON.get(ultimo.reason, str(ultimo.reason)),
        })
    ops.sort(key=lambda o: o["cierra"])
    return {
        "login": cuenta.login, "balance": cuenta.balance, "equity": cuenta.equity, "deposito": deposito,
        "abiertas": len(abiertas), "flotante": round(sum(p.profit for p in abiertas), 2), "ops": ops,
    }


# ── lo que el usuario ya escribio ───────────────────────────────────────
CONFIG = [  # (fila, etiqueta, clave, formato, nota)
    (3, "Cuenta", "cuenta", "0", "Numero de la cuenta de fondeo."),
    (4, "Empresa", "firma", "@", None),
    (5, "Saldo inicial (USD)", "saldo", USD, "Deposito inicial de la cuenta, leido de MT5 la primera vez."),
    (6, "Meta por ciclo (USD)", "meta", USD, "Dato del usuario: 3000 USD por ciclo."),
    (7, "Dias habiles por ciclo", "dias", "0", "Dato del usuario: ciclos de 5 dias."),
    (8, "Inicio del ciclo 1", "inicio", FECHA, "Primer dia FundedNext operado de la cuenta (23-11-2026)."),
    (9, "Perdida diaria maxima (%)", "pdia", PCT,
     "Supuesto: 5 % del saldo inicial, medido desde el saldo al empezar el dia (17:00 NY). Confirmalo en las reglas de tu cuenta."),
    (10, "Perdida total maxima (%)", "ptot", PCT, "Supuesto: 10 % del saldo inicial. Confirmalo en las reglas de tu cuenta."),
    (18, "Reparto de ganancias para ti (%)", "reparto", PCT, "Dato del usuario: FundedNext paga el 80 % de la ganancia."),
    (19, "Meta neta mensual para ti (USD)", "meta_mes", USD,
     "Dato del usuario: 11.000 USD netos al mes. El mes cuenta desde el inicio del ciclo 1 (23-11 al 22-12, y asi)."),
]


def leer_previo(ruta: Path) -> dict:
    if not ruta.exists():
        return {"config": {}, "notas_op": {}, "notas_dia": {}}
    wb = load_workbook(ruta)
    cfg = {clave: wb["Config"][f"B{fila}"].value for fila, _, clave, _, _ in CONFIG} if "Config" in wb.sheetnames else {}
    notas_op, notas_dia = {}, {}
    if "Operaciones" in wb.sheetnames:
        ws = wb["Operaciones"]
        for r in range(OP0, ws.max_row + 1):
            if ws[f"A{r}"].value and ws[f"S{r}"].value:
                notas_op[int(ws[f"A{r}"].value)] = ws[f"S{r}"].value
    if "Diario" in wb.sheetnames:
        ws = wb["Diario"]
        for r in range(D0, ws.max_row + 1):
            if ws[f"V{r}"].value:
                notas_dia[r - D0] = ws[f"V{r}"].value                               # por posicion: el calendario sale de la Config
    return {"config": {k: v for k, v in cfg.items() if v is not None}, "notas_op": notas_op, "notas_dia": notas_dia}


# ── construccion del libro ──────────────────────────────────────────────
def _cab(ws, fila: int, nombres: list[str], anchos: list[int] | None = None) -> None:
    for i, n in enumerate(nombres, 1):
        c = ws.cell(fila, i, n)
        c.font, c.fill = CAB, FCAB
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if anchos:
            ws.column_dimensions[get_column_letter(i)].width = anchos[i - 1]
    ws.row_dimensions[fila].height = 30


def _titulo(ws, texto: str, sub: str) -> None:
    ws["A1"], ws["A2"] = texto, sub
    ws["A1"].font, ws["A2"].font = TIT, SUB


def _celda(ws, ref: str, valor, fmt: str | None = None, font=NOR, fill=None) -> None:
    c = ws[ref]
    c.value, c.font = valor, font
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    c.border = LINEA


def _grafico(chart, titulo: str, ytitulo: str | None = None):
    chart.title = titulo
    chart.roundedCorners = False
    chart.height, chart.width = 7.5, 16
    chart.legend = None
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    if ytitulo:
        chart.y_axis.title = ytitulo
    return chart


def construir(datos: dict, previo: dict, hoy_fn: dt.date, corte_ny: dt.datetime) -> Workbook:
    pdia = float(os.getenv("FONDEO_PERDIDA_DIARIA_PCT", "5")) / 100
    ptot = float(os.getenv("FONDEO_PERDIDA_TOTAL_PCT", "10")) / 100
    primero = min((o["dia"] for o in datos["ops"]), default=hoy_fn)
    cfg = {"cuenta": datos["login"], "firma": "FundedNext", "saldo": datos["deposito"] or 50000.0, "meta": 3000,
           "dias": 5, "inicio": dt.datetime.combine(primero, dt.time()), "pdia": pdia, "ptot": ptot,
           "reparto": 0.8, "meta_mes": 11000}
    cfg.update(previo["config"])
    dias = int(cfg["dias"])
    ND = CICLOS * dias
    OP = lambda col: f"Operaciones!${col}${OP0}:${col}${OPN}"
    DI = lambda col: f"Diario!${col}${D0}:${col}${D0 + ND - 1}"

    wb = Workbook()
    res = wb.active
    res.title = "Resumen"
    mes, cic, dia, ope, hor, con = (wb.create_sheet(n) for n in ("Meses", "Ciclos", "Diario", "Operaciones", "Horas", "Config"))
    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = False

    # Config
    _titulo(con, "Configuracion", "Celdas en azul: cambialas si hace falta; el resto del libro se recalcula solo.")
    con.column_dimensions["A"].width, con.column_dimensions["B"].width, con.column_dimensions["C"].width = 30, 20, 90
    for fila, etiqueta, clave, fmt, nota in CONFIG:
        _celda(con, f"A{fila}", etiqueta, font=NEG)
        _celda(con, f"B{fila}", cfg[clave], fmt, font=AZUL)
        if nota:
            con[f"C{fila}"], con[f"C{fila}"].font = nota, SUB
    _celda(con, "A11", "Meta diaria (USD)", font=NEG)
    _celda(con, "B11", "=B6/B7", USD)
    datos_mt5 = [
        (12, "Dia FundedNext actual", dt.datetime.combine(hoy_fn, dt.time()), FECHA,
         "Dia del servidor al hacer el corte (el dia empieza a las 17:00 NY)."),
        (13, "Ultimo corte (hora NY)", corte_ny, FHORA, "Cuando el script leyo MT5 por ultima vez."),
        (14, "Saldo MT5 al corte", datos["balance"], USD, "Incluye la comision de las posiciones abiertas."),
        (15, "Equity MT5 al corte", datos["equity"], USD, None),
        (16, "Posiciones abiertas al corte", datos["abiertas"], "0", None),
        (17, "Flotante al corte", datos["flotante"], USD, None),
    ]
    for fila, etiqueta, valor, fmt, nota in datos_mt5:
        _celda(con, f"A{fila}", etiqueta, font=NEG)
        _celda(con, f"B{fila}", valor, fmt, fill=FGRIS)
        if nota:
            con[f"C{fila}"], con[f"C{fila}"].font = nota, SUB
    _celda(con, "A20", "Meta bruta mensual (USD)", font=NEG)
    _celda(con, "B20", "=B19/B18", USD)
    con["C20"], con["C20"].font = "Lo que hay que ganar en la cuenta para que te queden 11.000 tras el reparto.", SUB
    leyenda = [
        "COMO SE USA",
        "- Lo llena solo el script materias/red/seguimiento.py todos los dias a medianoche (tarea de Windows), leyendo MT5 sin login.",
        "- Celdas AZULES (esta hoja): datos que puedes cambiar. Celdas GRISES: las escribe el script desde MT5.",
        "- Columnas AMARILLAS 'Notas' (Diario y Operaciones): escribe ahi lo que quieras; se conservan al rehacer el libro.",
        "- Todo lo demas son formulas. Horas en Nueva York. El dia FundedNext corta a las 17:00 NY: una operacion cuenta en el dia en que se cerro.",
        "- Si el libro esta abierto en Excel a medianoche, el script guarda una copia con la hora en el nombre.",
    ]
    for i, t in enumerate(leyenda):
        con[f"A{23 + i}"], con[f"A{23 + i}"].font = t, (NEG if i == 0 else NOR)

    # Meses: ventanas de un mes desde el inicio del ciclo 1
    _titulo(mes, "Meta mensual", "Cada mes va del dia de inicio (Config) al dia anterior del mes siguiente. "
                                 "Para ti = ganancia x reparto (Config).")
    _cab(mes, 4, ["Mes", "Desde", "Hasta", "Dias habiles", "Ganancia cuenta USD", "Para ti USD", "Meta para ti",
                  "% meta", "Falta para ti", "Falta en la cuenta", "Dias que quedan", "Necesario por dia (cuenta)",
                  "Necesario por ciclo (cuenta)", "Operaciones", "% acierto", "Estado"],
         [7, 11, 11, 9, 13, 12, 12, 9, 12, 13, 9, 14, 14, 11, 9, 20])
    mes.freeze_panes = "A5"
    rango = lambda r: f'{OP("B")},">="&B{r},{OP("B")},"<="&C{r}'
    for k in range(12):
        r = 5 + k
        filas = {
            "A": (k + 1, "0"),
            "B": (f"=EDATE(Config!$B$8,{k})", FECHA),
            "C": (f"=EDATE(Config!$B$8,{k + 1})-1", FECHA),
            "D": (f"=NETWORKDAYS(B{r},C{r})", "0"),
            "E": (f'=SUMIFS({OP("K")},{rango(r)})', USD),
            "F": (f"=MAX(0,E{r})*Config!$B$18", USD),
            "G": ("=Config!$B$19", USD),
            "H": (f'=IF(G{r}=0,"",F{r}/G{r})', PCT),
            "I": (f"=MAX(0,G{r}-F{r})", USD),
            "J": (f"=I{r}/Config!$B$18", USD),
            "K": (f"=IF(Config!$B$12>C{r},0,NETWORKDAYS(MAX(B{r},Config!$B$12),C{r}))", "0"),
            "L": (f'=IF(OR(K{r}=0,J{r}=0),"",J{r}/K{r})', USD),
            "M": (f'=IF(L{r}="","",L{r}*Config!$B$7)', USD),
            "N": (f"=COUNTIFS({rango(r)})", "0"),
            "O": (f'=IF(N{r}=0,"",COUNTIFS({rango(r)},{OP("L")},"Ganada")/N{r})', PCT),
            "P": (f'=IF(Config!$B$12<B{r},"Pendiente",IF(Config!$B$12<=C{r},IF(F{r}>=G{r},"En curso: meta cumplida",'
                  f'"En curso"),IF(F{r}>=G{r},"Cumplida","No cumplida")))', None),
        }
        for col, (f_, fmt) in filas.items():
            _celda(mes, f"{col}{r}", f_, fmt, font=NEG if col in "FP" else NOR)

    # Operaciones
    _titulo(ope, "Operaciones cerradas", "Una fila por posicion. Horas en NY. Neto = bruto + comision + swap.")
    _cab(ope, 4, ["Ticket", "Dia FN", "Apertura (NY)", "Cierre (NY)", "Tipo", "Lote", "Entrada", "Salida", "Bruto USD",
                  "Comision y swap", "Neto USD", "Resultado", "Movimiento USD/oz", "Duracion (min)", "Hora NY",
                  "Sesion", "Cerrada por", "Ciclo", "Notas"],
         [12, 12, 17, 17, 9, 7, 10, 10, 12, 12, 12, 11, 12, 11, 9, 16, 13, 7, 40])
    ope.freeze_panes = "A5"
    for k, o in enumerate(datos["ops"]):
        r = OP0 + k
        vals = [(o["ticket"], "0"), (dt.datetime.combine(o["dia"], dt.time()), FECHA), (o["abre"], FHORA),
                (o["cierra"], FHORA), (o["tipo"], None), (o["lote"], "0.00"), (o["entrada"], "#,##0.00"),
                (o["salida"], "#,##0.00"), (o["bruto"], USD), (o["costes"], USD)]
        for i, (v, fmt) in enumerate(vals, 1):
            _celda(ope, f"{get_column_letter(i)}{r}", v, fmt)
        _celda(ope, f"K{r}", f"=I{r}+J{r}", USD, font=NEG)
        _celda(ope, f"L{r}", f'=IF(K{r}>0,"Ganada",IF(K{r}<0,"Perdida","Cero"))')
        _celda(ope, f"M{r}", f'=IF(E{r}="Compra",H{r}-G{r},G{r}-H{r})', "#,##0.00;[Red]-#,##0.00")
        _celda(ope, f"N{r}", f"=(D{r}-C{r})*1440", "0")
        _celda(ope, f"O{r}", f"=HOUR(C{r})", "0")
        _celda(ope, f"P{r}", f'=IF(O{r}>=20,"Asia",IF(AND(O{r}>=2,O{r}<5),"Londres",IF(AND(O{r}>=7,O{r}<10),"NY AM",'
                             f'IF(AND(O{r}>=10,O{r}<12),"Cierre Londres",IF(AND(C{r}-INT(C{r})>=TIME(13,30,0),'
                             f'C{r}-INT(C{r})<TIME(16,0,0)),"NY PM","Fuera de killzone")))))')
        _celda(ope, f"Q{r}", o["razon"])
        _celda(ope, f"R{r}", f'=IFERROR(INDEX({DI("C")},MATCH(B{r},{DI("A")},0)),"")', "0")
        _celda(ope, f"S{r}", previo["notas_op"].get(o["ticket"]), fill=FAMA)
    if not datos["ops"]:
        ope[f"A{OP0}"], ope[f"A{OP0}"].font = "Aun no hay operaciones cerradas.", SUB

    # Diario
    _titulo(dia, "Diario", "Un renglon por dia FundedNext (de 17:00 a 17:00 NY). Los dias futuros quedan en blanco.")
    _cab(dia, 4, ["Fecha", "Dia", "Ciclo", "Dia del ciclo", "Operaciones", "Ganadas", "Perdidas", "% acierto",
                  "Neto USD", "Meta dia", "% meta dia", "Acumulado ciclo", "Saldo al cierre", "Saldo al empezar",
                  "Equity minima permitida", "Peor operacion", "Mejor operacion", "Lotes", "Primera entrada (NY)",
                  "Ultimo cierre (NY)", "Horas operando", "Notas"],
         [11, 11, 7, 8, 11, 9, 9, 9, 12, 11, 10, 13, 13, 13, 14, 12, 12, 7, 11, 11, 9, 40])
    dia.freeze_panes = "A5"
    for i in range(ND):
        r = D0 + i
        fut = f"$A{r}>Config!$B$12"
        vacio = f"OR({fut},$E{r}=0)"
        filas = {
            "A": (f"=WORKDAY(Config!$B$8,{i})", FECHA),
            "B": (f'=CHOOSE(WEEKDAY(A{r},2),"Lunes","Martes","Miercoles","Jueves","Viernes","Sabado","Domingo")', None),
            "C": (f"=INT({i}/Config!$B$7)+1", "0"),
            "D": (f"=MOD({i},Config!$B$7)+1", "0"),
            "E": (f'=IF({fut},"",COUNTIFS({OP("B")},$A{r}))', "0"),
            "F": (f'=IF({fut},"",COUNTIFS({OP("B")},$A{r},{OP("L")},"Ganada"))', "0"),
            "G": (f'=IF({fut},"",COUNTIFS({OP("B")},$A{r},{OP("L")},"Perdida"))', "0"),
            "H": (f'=IF({vacio},"",F{r}/E{r})', PCT),
            "I": (f'=IF({fut},"",SUMIFS({OP("K")},{OP("B")},$A{r}))', USD),
            "J": ("=Config!$B$11", USD),
            "K": (f'=IF({vacio},"",I{r}/J{r})', PCT),
            "L": (f'=IF({fut},"",SUMIFS({DI("I")},{DI("C")},C{r},{DI("A")},"<="&A{r}))', USD),
            "M": (f'=IF({fut},"",Config!$B$5+SUMIFS({DI("I")},{DI("A")},"<="&A{r}))', USD),
            "N": (f'=IF({fut},"",M{r}-I{r})', USD),
            "O": (f'=IF({fut},"",N{r}-Config!$B$9*Config!$B$5)', USD),
            "P": (f'=IF({vacio},"",_xlfn.MINIFS({OP("K")},{OP("B")},$A{r}))', USD),
            "Q": (f'=IF({vacio},"",_xlfn.MAXIFS({OP("K")},{OP("B")},$A{r}))', USD),
            "R": (f'=IF({vacio},"",SUMIFS({OP("F")},{OP("B")},$A{r}))', "0.00"),
            "S": (f'=IF({vacio},"",_xlfn.MINIFS({OP("C")},{OP("B")},$A{r}))', HORA),
            "T": (f'=IF({vacio},"",_xlfn.MAXIFS({OP("D")},{OP("B")},$A{r}))', HORA),
            "U": (f'=IF({vacio},"",(T{r}-S{r})*24)', "0.0"),
        }
        for col, (f_, fmt) in filas.items():
            _celda(dia, f"{col}{r}", f_, fmt, font=NEG if col == "I" else NOR)
        _celda(dia, f"V{r}", previo["notas_dia"].get(i), fill=FAMA)
    dia["O4"].comment = Comment("Saldo al empezar el dia menos la perdida diaria maxima (Config). "
                                "Si la equity baja de aqui, se rompe la regla del dia. Supuesto: confirmalo en tus reglas.", "seguimiento")

    # Ciclos
    _titulo(cic, "Ciclos y metas", "Cada ciclo son N dias habiles (Config). La meta sale de la Config.")
    _cab(cic, 4, ["Ciclo", "Inicio", "Fin", "Meta USD", "Neto USD", "% meta", "Falta USD", "Dias operados",
                  "Operaciones", "Ganadas", "% acierto", "Mejor dia", "Peor dia", "Dias que quedan",
                  "Necesario por dia", "Estado", "Saldo al cierre", "Para ti USD"],
         [7, 11, 11, 11, 12, 9, 11, 9, 11, 9, 9, 11, 11, 9, 12, 20, 13, 12])
    cic.freeze_panes = "A5"
    for n in range(1, CICLOS + 1):
        r = 4 + n
        filas = {
            "A": (n, "0"),
            "B": (f"=WORKDAY(Config!$B$8,(A{r}-1)*Config!$B$7)", FECHA),
            "C": (f"=WORKDAY(B{r},Config!$B$7-1)", FECHA),
            "D": ("=Config!$B$6", USD),
            "E": (f'=SUMIFS({DI("I")},{DI("C")},A{r})', USD),
            "F": (f'=IF(D{r}=0,"",E{r}/D{r})', PCT),
            "G": (f"=MAX(0,D{r}-E{r})", USD),
            "H": (f'=COUNTIFS({DI("C")},A{r},{DI("E")},">0")', "0"),
            "I": (f'=SUMIFS({DI("E")},{DI("C")},A{r})', "0"),
            "J": (f'=SUMIFS({DI("F")},{DI("C")},A{r})', "0"),
            "K": (f'=IF(I{r}=0,"",J{r}/I{r})', PCT),
            "L": (f'=IF(H{r}=0,"",_xlfn.MAXIFS({DI("I")},{DI("C")},A{r},{DI("E")},">0"))', USD),
            "M": (f'=IF(H{r}=0,"",_xlfn.MINIFS({DI("I")},{DI("C")},A{r},{DI("E")},">0"))', USD),
            "N": (f'=IF(Config!$B$12>C{r},0,COUNTIFS({DI("C")},A{r},{DI("A")},">="&MAX(B{r},Config!$B$12)))', "0"),
            "O": (f'=IF(OR(N{r}=0,G{r}=0),"",G{r}/N{r})', USD),
            "P": (f'=IF(Config!$B$12<B{r},"Pendiente",IF(Config!$B$12<=C{r},IF(E{r}>=D{r},"En curso: meta cumplida",'
                  f'"En curso"),IF(E{r}>=D{r},"Cumplida","No cumplida")))', None),
            "Q": (f'=IF(Config!$B$12<B{r},"",Config!$B$5+SUMIFS({DI("I")},{DI("A")},"<="&C{r}))', USD),
            "R": (f"=MAX(0,E{r})*Config!$B$18", USD),
        }
        for col, (f_, fmt) in filas.items():
            _celda(cic, f"{col}{r}", f_, fmt, font=NEG if col in "EP" else NOR)

    # Horas
    _titulo(hor, "Por hora, sesion y lado", "Hora de APERTURA en NY. Sesiones: Asia 20-24, Londres 2-5, NY AM 7-10, "
                                           "Cierre Londres 10-12, NY PM 13:30-16.")
    tablas = [(4, "Hora NY", [(h, '00":00"') for h in range(24)], "O"),
              (31, "Sesion", [(s, None) for s in ("Asia", "Londres", "NY AM", "Cierre Londres", "NY PM", "Fuera de killzone")], "P"),
              (40, "Lado", [(s, None) for s in ("Compra", "Venta")], "E")]
    for fila, nombre, claves, col in tablas:
        _cab(hor, fila, [nombre, "Operaciones", "Ganadas", "% acierto", "Neto USD", "Neto medio"], [18, 12, 10, 10, 12, 12])
        for k, (clave, fmt) in enumerate(claves):
            r = fila + 1 + k
            _celda(hor, f"A{r}", clave, fmt, font=NEG)
            _celda(hor, f"B{r}", f"=COUNTIFS({OP(col)},A{r})", "0")
            _celda(hor, f"C{r}", f'=COUNTIFS({OP(col)},A{r},{OP("L")},"Ganada")', "0")
            _celda(hor, f"D{r}", f'=IF(B{r}=0,"",C{r}/B{r})', PCT)
            _celda(hor, f"E{r}", f'=SUMIFS({OP("K")},{OP(col)},A{r})', USD)
            _celda(hor, f"F{r}", f'=IF(B{r}=0,"",E{r}/B{r})', USD)

    # Resumen
    _titulo(res, "Seguimiento de la cuenta de fondeo", "Se actualiza solo cada medianoche desde MT5. Horas en NY.")
    for col, w in zip("ABCDEFGH", (30, 16, 3, 30, 16, 3, 30, 16)):
        res.column_dimensions[col].width = w
    ciclo = "$B$13"
    ops_n = "$E$4"
    bloques = {
        ("A", "B"): [
            ("CUENTA", None, None),
            ("Cuenta", "=Config!B3", "0"),
            ("Saldo inicial", "=Config!B5", USD),
            ("Ganancia cerrada", f'=SUM({OP("K")})', USD),
            ("Saldo cerrado (Excel)", "=B5+B6", USD),
            ("Rentabilidad", "=IF(B5=0,\"\",B6/B5)", PCT),
            ("Saldo MT5 al corte", "=Config!B14", USD),
            ("Equity MT5 al corte", "=Config!B15", USD),
            ("Abiertas al corte / flotante", '=Config!B16&" abiertas, "&TEXT(Config!B17,"0.00")&" USD"', None),
            ("CICLO EN CURSO", None, None),
            ("Ciclo", f'=IFERROR(INDEX({DI("C")},MATCH(Config!$B$12,{DI("A")},1)),"Antes del inicio")', "0"),
            ("Neto del ciclo", f'=IFERROR(INDEX(Ciclos!$E$5:$E${4 + CICLOS},{ciclo}),"")', USD),
            ("Meta del ciclo", "=Config!B6", USD),
            ("% de la meta", '=IFERROR(B14/B15,"")', PCT),
            ("Falta", f'=IFERROR(INDEX(Ciclos!$G$5:$G${4 + CICLOS},{ciclo}),"")', USD),
            ("Dias que quedan (con hoy)", f'=IFERROR(INDEX(Ciclos!$N$5:$N${4 + CICLOS},{ciclo}),"")', "0"),
            ("Necesario por dia", f'=IFERROR(INDEX(Ciclos!$O$5:$O${4 + CICLOS},{ciclo}),"")', USD),
            ("Estado", f'=IFERROR(INDEX(Ciclos!$P$5:$P${4 + CICLOS},{ciclo}),"")', None),
            ("MES EN CURSO (META PARA TI)", None, None),
            ("Mes", f'=IF((YEAR(Config!$B$12)-YEAR(Config!$B$8))*12+MONTH(Config!$B$12)-MONTH(Config!$B$8)+IF(DAY(Config!$B$12)>=DAY(Config!$B$8),1,0)<1,"Antes del inicio",(YEAR(Config!$B$12)-YEAR(Config!$B$8))*12+MONTH(Config!$B$12)-MONTH(Config!$B$8)+IF(DAY(Config!$B$12)>=DAY(Config!$B$8),1,0))', "0"),
            ("Periodo", '=IFERROR(TEXT(INDEX(Meses!$B$5:$B$16,B22),"dd/mm")&" al "&TEXT(INDEX(Meses!$C$5:$C$16,B22),"dd/mm"),"")', None),
            ("Ganancia de la cuenta en el mes", '=IFERROR(INDEX(Meses!$E$5:$E$16,B22),"")', USD),
            ("Para ti (reparto)", '=IFERROR(INDEX(Meses!$F$5:$F$16,B22),"")', USD),
            ("Meta para ti", "=Config!B19", USD),
            ("% de la meta", '=IFERROR(B25/B26,"")', PCT),
            ("Falta para ti", '=IFERROR(INDEX(Meses!$I$5:$I$16,B22),"")', USD),
            ("Falta en la cuenta", '=IFERROR(INDEX(Meses!$J$5:$J$16,B22),"")', USD),
            ("Dias que quedan (con hoy)", '=IFERROR(INDEX(Meses!$K$5:$K$16,B22),"")', "0"),
            ("Necesario por dia (cuenta)", '=IFERROR(INDEX(Meses!$L$5:$L$16,B22),"")', USD),
            ("Necesario por ciclo (cuenta)", '=IFERROR(INDEX(Meses!$M$5:$M$16,B22),"")', USD),
        ],
        ("D", "E"): [
            ("OPERACIONES", None, None),
            ("Operaciones cerradas", f'=COUNT({OP("A")})', "0"),
            ("Ganadas", f'=COUNTIF({OP("L")},"Ganada")', "0"),
            ("Perdidas", f'=COUNTIF({OP("L")},"Perdida")', "0"),
            ("% de acierto", f'=IF({ops_n}=0,"",E5/{ops_n})', PCT),
            ("Ganancia media", f'=IFERROR(AVERAGEIF({OP("K")},">0"),"")', USD),
            ("Perdida media", f'=IFERROR(AVERAGEIF({OP("K")},"<0"),"")', USD),
            ("Factor de beneficio", f'=IFERROR(SUMIF({OP("K")},">0")/-SUMIF({OP("K")},"<0"),"Sin perdidas")', "0.00"),
            ("Esperanza por operacion", f'=IF({ops_n}=0,"",SUM({OP("K")})/{ops_n})', USD),
            ("Mejor operacion", f'=IF({ops_n}=0,"",MAX({OP("K")}))', USD),
            ("Peor operacion", f'=IF({ops_n}=0,"",MIN({OP("K")}))', USD),
            ("Lote medio", f'=IF({ops_n}=0,"",AVERAGE({OP("F")}))', "0.00"),
            ("Duracion media (min)", f'=IF({ops_n}=0,"",AVERAGE({OP("N")}))', "0"),
            ("Dias operados", f'=COUNTIF({DI("E")},">0")', "0"),
            ("Mejor dia", f'=IF(E16=0,"",MAX({DI("I")}))', USD),
            ("Peor dia", f'=IF(E16=0,"",MIN({DI("I")}))', USD),
        ],
        ("G", "H"): [
            ("HORARIOS", None, None),
            ("Mejor hora NY (neto)", f'=IF({ops_n}=0,"",INDEX(Horas!$A$5:$A$28,MATCH(_xlfn.MAXIFS(Horas!$E$5:$E$28,Horas!$B$5:$B$28,">0"),Horas!$E$5:$E$28,0)))', '00":00"'),
            ("Peor hora NY (neto)", f'=IF({ops_n}=0,"",INDEX(Horas!$A$5:$A$28,MATCH(_xlfn.MINIFS(Horas!$E$5:$E$28,Horas!$B$5:$B$28,">0"),Horas!$E$5:$E$28,0)))', '00":00"'),
            ("Mejor sesion (neto)", f'=IF({ops_n}=0,"",INDEX(Horas!$A$32:$A$37,MATCH(_xlfn.MAXIFS(Horas!$E$32:$E$37,Horas!$B$32:$B$37,">0"),Horas!$E$32:$E$37,0)))', None),
            ("Hora con mas operaciones", f'=IF({ops_n}=0,"",INDEX(Horas!$A$5:$A$28,MATCH(MAX(Horas!$B$5:$B$28),Horas!$B$5:$B$28,0)))', '00":00"'),
            ("RIESGO (supuestos en Config)", None, None),
            ("Perdida diaria maxima", "=Config!B9*Config!B5", USD),
            ("Equity minima de hoy", f'=IFERROR(INDEX({DI("O")},MATCH(Config!$B$12,{DI("A")},0)),"")', USD),
            ("Equity minima total", "=Config!B5*(1-Config!B10)", USD),
            ("Margen hasta el limite total", "=Config!B15-H11", USD),
            ("ACTUALIZACION", None, None),
            ("Dia FundedNext", "=Config!B12", FECHA),
            ("Ultimo corte (NY)", "=Config!B13", FHORA),
            ("REPARTO", None, None),
            ("Total ganado para ti", "=MAX(0,B6)*Config!B18", USD),
            ("Reparto", "=Config!B18", PCT),
        ],
    }
    for (ce, cv), filas in bloques.items():
        for k, (etq, f_, fmt) in enumerate(filas):
            r = 3 + k
            if f_ is None:
                c = res[f"{ce}{r}"]
                c.value, c.font, c.fill = etq, CAB, FCAB
                res[f"{cv}{r}"].fill = FCAB
                continue
            _celda(res, f"{ce}{r}", etq)
            _celda(res, f"{cv}{r}", f_, fmt, font=NEG)

    # graficos: solo hasta el dia de hoy
    hechos = sum(1 for i in range(ND) if _habil(cfg["inicio"], i) <= hoy_fn)
    if hechos:
        cats = Reference(dia, min_col=1, min_row=D0, max_row=D0 + hechos - 1)
        g = _grafico(LineChart(), "Saldo al cierre de cada dia", "USD")
        g.add_data(Reference(dia, min_col=13, min_row=D0 - 1, max_row=D0 + hechos - 1), titles_from_data=True)
        g.set_categories(cats)
        g.x_axis.number_format = "dd/mm"
        res.add_chart(g, "A36")
        b = _grafico(BarChart(), "Neto por dia", "USD")
        b.add_data(Reference(dia, min_col=9, min_row=D0 - 1, max_row=D0 + hechos - 1), titles_from_data=True)
        b.set_categories(cats)
        b.x_axis.number_format = "dd/mm"
        res.add_chart(b, "E36")
        ciclos_hechos = min(CICLOS, (hechos - 1) // dias + 1)
        c = _grafico(BarChart(), "Neto de cada ciclo frente a la meta", "USD")
        c.add_data(Reference(cic, min_col=4, max_col=5, min_row=4, max_row=4 + ciclos_hechos), titles_from_data=True)
        c.set_categories(Reference(cic, min_col=1, min_row=5, max_row=4 + ciclos_hechos))
        from openpyxl.chart.legend import Legend
        c.legend = Legend()
        c.legend.position = "b"
        c.legend.overlay = False
        res.add_chart(c, "A52")
    h = _grafico(BarChart(), "Neto por hora de apertura (NY)", "USD")
    h.add_data(Reference(hor, min_col=5, min_row=4, max_row=28), titles_from_data=True)
    h.set_categories(Reference(hor, min_col=1, min_row=5, max_row=28))
    res.add_chart(h, "E52")
    return wb


def _habil(inicio, i: int) -> dt.date:
    """Lo mismo que WORKDAY(inicio, i) de Excel, sin festivos."""
    d = inicio.date() if isinstance(inicio, dt.datetime) else inicio
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    k = 0
    while k < i:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            k += 1
    return d


def guardar(wb: Workbook, ruta: Path) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(ruta.stem + ".tmp.xlsx")
    wb.save(tmp)
    try:
        os.replace(tmp, ruta)
        return ruta
    except PermissionError:                     # el libro esta abierto en Excel
        alterna = ruta.with_name(f"{ruta.stem} ({dt.datetime.now():%Y-%m-%d %H-%M}).xlsx")
        os.replace(tmp, alterna)
        return alterna


def main() -> None:
    load_dotenv(RAIZ / ".env")
    ruta = ruta_libro()
    datos = leer_mt5()
    corte = ahora_ny()
    hoy_fn = (corte + dt.timedelta(hours=SERVIDOR_MENOS_NY)).date()
    previo = leer_previo(ruta)
    cuenta = previo["config"].get("cuenta")
    if cuenta and int(cuenta) != int(datos["login"]):
        # el terminal de fondeo tiene otra cuenta abierta: no pisar el libro con operaciones ajenas
        raise RuntimeError(f"el MT5 de fondeo tiene la cuenta {datos['login']} y el libro es de la {cuenta}; no se actualiza")
    wb = construir(datos, previo, hoy_fn, corte)
    final = guardar(wb, ruta)
    neto = sum(o["bruto"] + o["costes"] for o in datos["ops"])
    _log(f"seguimiento: {len(datos['ops'])} operaciones, neto {neto:+.2f}, saldo MT5 {datos['balance']:.2f} -> {final}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        _log(f"ERROR {type(exc).__name__}: {exc}")
        raise
