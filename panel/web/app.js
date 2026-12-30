"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const fmt = (x, d = 2) => x == null || !isFinite(x) ? "—" : Number(x).toLocaleString("es-CO", { minimumFractionDigits: d, maximumFractionDigits: d });
const usd = (x, d = 0) => x == null ? "—" : `${x < 0 ? "−" : ""}$${fmt(Math.abs(x), d)}`;
const signo = (x, d = 2) => x == null ? "—" : `${x > 0 ? "+" : x < 0 ? "−" : ""}${fmt(Math.abs(x), d)}`;
const usdS = (x, d = 0) => x == null ? "—" : `${x > 0 ? "+" : x < 0 ? "−" : ""}$${fmt(Math.abs(x), d)}`;
const tono = x => x > 0 ? "sube" : x < 0 ? "baja" : "";
const LADO = { 1: "Compra", "-1": "Venta" };
const MARCOS = [["M5", "5M"], ["M15", "15M"], ["M30", "30M"], ["H1", "1H"], ["H4", "4H"], ["D1", "1D"]];
const KZ = { asian_kz: "Asia", london_kz: "Londres", ny_am_kz: "NY mañana", london_close: "Cierre de Londres", ny_pm: "NY tarde", fuera: "Fuera de killzone" };
const color = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const reloj = (t, op) => new Date(t * 1000).toLocaleString("es-CO", { timeZone: "UTC", hourCycle: "h23", ...op });
const horaNY = (t, op) => new Date(t * 1000).toLocaleString("es-CO", { timeZone: "America/New_York", hourCycle: "h23", ...op });
const HM = { hour: "2-digit", minute: "2-digit" }, DHM = { day: "2-digit", month: "short", ...HM };

const guardar = (k, v) => { try { localStorage.setItem("panel." + k, JSON.stringify(v)); } catch { /* sin almacenamiento */ } };
const leer = (k, def) => { try { return JSON.parse(localStorage.getItem("panel." + k)) ?? def; } catch { return def; } };

async function api(ruta) {
  const r = await fetch("/api/" + ruta);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || `Error ${r.status}`);
  return j;
}

/* ── globo de ayuda ─────────────────────────────────────────────── */
const globo = $("#globo");
function mostrarGlobo(e) {
  const o = e.target.closest?.("[data-g]");
  globo.hidden = !o;
  if (!o) return;
  globo.textContent = o.dataset.g;
  const r = o.getBoundingClientRect();
  const x = e.clientX ?? r.left + r.width / 2, y = e.clientY ?? r.top;
  globo.style.left = Math.min(x + 14, innerWidth - globo.offsetWidth - 8) + "px";
  globo.style.top = Math.max(8, y - globo.offsetHeight - 12) + "px";
}
addEventListener("pointermove", mostrarGlobo);
addEventListener("focusin", mostrarGlobo);

/* ── barras con cero comun ──────────────────────────────────────── */
function barras(datos, { alto = 190, valor = usdS, unico = "" } = {}) {
  const A = 640, arr = 20, n = datos.length, rotular = n <= 9, abj = rotular && datos.some(d => d.v < 0) ? 40 : 24;
  const max = Math.max(0, ...datos.map(d => d.v)), min = Math.min(0, ...datos.map(d => d.v)), esc_ = (alto - arr - abj) / ((max - min) || 1);
  const y0 = arr + max * esc_, paso = A / n, w = Math.min(24, paso - 3), cada = Math.ceil(n / 13);
  return `<svg class="barras" viewBox="0 0 ${A} ${alto}" role="img" aria-label="Gráfico de barras; los valores están en la tabla">` +
    datos.map((d, i) => {
      const h = Math.max(1, Math.abs(d.v) * esc_), x = i * paso + (paso - w) / 2, y = d.v >= 0 ? y0 - h : y0, r = Math.min(4, h, w / 2);
      const forma = d.v >= 0 ? `M${x} ${y0}V${y + r}Q${x} ${y} ${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y + r}V${y0}Z`
        : `M${x} ${y0}V${y + h - r}Q${x} ${y + h} ${x + r} ${y + h}H${x + w - r}Q${x + w} ${y + h} ${x + w} ${y + h - r}V${y0}Z`;
      const g = esc(d.g || `${d.k}: ${valor(d.v)}`);
      return `<rect class="zona" x="${i * paso}" y="0" width="${paso}" height="${alto}" fill="transparent" data-g="${g}"/>` +
        `<path class="marca-b" d="${forma}" fill="${unico || (d.v >= 0 ? "var(--sube)" : "var(--baja)")}" data-g="${g}"/>` +
        (rotular ? `<text x="${x + w / 2}" y="${d.v >= 0 ? y - 5 : y + h + 13}" text-anchor="middle" pointer-events="none">${esc(valor(d.v))}</text>` : "") +
        (i % cada === 0 ? `<text x="${x + w / 2}" y="${alto - 5}" text-anchor="middle" pointer-events="none">${esc(d.k)}</text>` : "");
    }).join("") + `<line x1="0" x2="${A}" y1="${y0}" y2="${y0}" stroke="#3a414d"/></svg>`;
}
const tabla = (cab, filas) => `<div class="tabla"><table><thead><tr>${cab.map(c => `<th class="${c[1] ? "n" : ""}">${c[0]}</th>`).join("")}</tr></thead><tbody>${filas.join("")}</tbody></table></div>`;
const td = (x, n = true, c = "") => `<td class="${n ? "n " : ""}${c}">${x}</td>`;

/* ── grafico principal ──────────────────────────────────────────── */
const LC = LightweightCharts;
const base = () => ({
  autoSize: true,
  layout: { background: { color: color("--panel") }, textColor: color("--suave"), fontFamily: "Segoe UI, sans-serif", attributionLogo: true },
  grid: { vertLines: { color: "#1c2128" }, horzLines: { color: "#1c2128" } },
  rightPriceScale: { borderColor: color("--linea") }, timeScale: { borderColor: color("--linea"), timeVisible: true, rightOffset: 8 },
  crosshair: { mode: LC.CrosshairMode.Normal }, localization: { locale: "es-CO", priceFormatter: p => fmt(p) },
});
const carta = LC.createChart($("#lienzo"), base());
const velas = carta.addSeries(LC.CandlestickSeries, { upColor: color("--sube"), downColor: color("--baja"), borderVisible: false, wickUpColor: color("--sube"), wickDownColor: color("--baja") });
const quieta = { priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, lineWidth: 2 };
const ema = carta.addSeries(LC.LineSeries, { ...quieta, color: "#7f9fd6" });
const linea = carta.addSeries(LC.LineSeries, { ...quieta, color: color("--oro") });
const marcas = LC.createSeriesMarkers(velas, []);
const CAPAS = [["ema", "EMA 200", "#7f9fd6"], ["sistema", "Sistema", "#d9a441"], ["proyeccion", "Proyección", "#b58be0"], ["niveles", "Niveles", "#7d8695"]];

let tf = MARCOS.some(m => m[0] === leer("tf")) ? leer("tf") : "M15";
let capas = { ema: true, sistema: true, proyeccion: true, niveles: false, ...leer("capas", {}) };
let G = null, V = null, CAL = null, rayas = [], rayasPos = [], pedidoG = 0, stopTocado = false, encuadrar = true;

function pintarCapas() {
  $("#marcos").innerHTML = MARCOS.map(([k, t]) => `<button data-tf="${k}" aria-pressed="${k === tf}">${t}</button>`).join("");
  $("#capas").innerHTML = CAPAS.map(([k, t, c]) => `<button data-capa="${k}" aria-pressed="${capas[k]}"><i style="background:${c}"></i>${t}</button>`).join("");
}
function pintarGrafico() {
  if (!G) return;
  velas.setData(G.velas);
  if (V && V.tf === tf && V.barra.time >= G.velas.at(-1).time) velas.update(V.barra);
  ema.setData(capas.ema ? G.ema : []);
  linea.setData(capas.sistema ? G.linea : []);
  marcas.setMarkers(!capas.sistema ? [] : G.senales.map(s => ({
    time: s.time, position: s.lado > 0 ? "belowBar" : "aboveBar", shape: s.entrada ? (s.lado > 0 ? "arrowUp" : "arrowDown") : "circle",
    color: s.entrada ? color(s.lado > 0 ? "--sube" : "--baja") : "#7d8695", text: s.entrada ? LADO[s.lado] : "Salida", size: s.entrada ? 1 : 0.6,
  })));
  rayas.forEach(r => velas.removePriceLine(r));
  rayas = [];
  const raya = (price, title, c, estilo = 2) => rayas.push(velas.createPriceLine({ price, title, color: c, lineWidth: 1, lineStyle: estilo, axisLabelVisible: true }));
  const p = G.proyeccion;
  if (capas.proyeccion && p.aplica) { raya(p.p50, "Rebote típico", "#b58be0"); raya(p.p75, "1 de cada 4 llega", "#b58be0", 1); }
  if (capas.niveles) Object.entries(G.niveles).forEach(([k, x]) => raya(x, k, "#7d8695", 1));
  if (encuadrar) { carta.timeScale().setVisibleLogicalRange({ from: G.velas.length - 150, to: G.velas.length + 8 }); encuadrar = false; }
}
async function cargarGrafico() {
  const n = ++pedidoG;
  const g = await api("grafico?tf=" + tf);
  if (n !== pedidoG) return;
  G = g;
  pintarGrafico(); pintarSistema(); pintarProyeccion(); ponerStop(); calcular();
}
$("#marcos").onclick = e => {
  const b = e.target.closest("[data-tf]");
  if (!b || b.dataset.tf === tf) return;
  tf = b.dataset.tf; guardar("tf", tf); encuadrar = true; pintarCapas();
  cargarGrafico().catch(fallo);
};
$("#capas").onclick = e => {
  const b = e.target.closest("[data-capa]");
  if (!b) return;
  capas[b.dataset.capa] = !capas[b.dataset.capa]; guardar("capas", capas); pintarCapas(); pintarGrafico();
};
carta.subscribeCrosshairMove(m => {
  const x = m.seriesData?.get(velas);
  $("#leyenda").textContent = x ? `${reloj(m.time, DHM)}  A ${fmt(x.open)}  Mx ${fmt(x.high)}  Mn ${fmt(x.low)}  C ${fmt(x.close)}` : "";
});

/* ── paneles de la mesa ─────────────────────────────────────────── */
const util = r => Math.min(r.margen_dia, r.margen_total);
function medidor(nombre, margen, tope, suelo) {
  const p = Math.max(0, Math.min(100, 100 * margen / tope));
  return `<div class="medidor"><div class="fila"><span>${nombre}</span><b>${usd(margen)}</b></div>
    <div class="pista ${p < 25 ? "bajo" : p < 50 ? "medio" : ""}"><i style="width:${p}%"></i></div>
    <div class="nota" style="margin-top:4px">Se rompe si el equity baja de ${usd(suelo)}</div></div>`;
}
function pintarRiesgo() {
  const { cuenta: c, riesgo: r } = V, m = util(r), libre = m - r.riesgo_abierto, hoy = r.cerrado_hoy + V.posiciones.reduce((s, p) => s + p.pl, 0);
  const avisos = [];
  if (m <= 0) avisos.push(["peligro", "El equity está por debajo de un suelo de pérdida."]);
  else if (libre < 0) avisos.push(["peligro", "Si saltan todos los stops abiertos, se rompe un límite."]);
  if (r.sin_stop) avisos.push(["peligro", `${r.sin_stop} ${r.sin_stop === 1 ? "posición abierta" : "posiciones abiertas"} sin stop.`]);
  if (r.stops_seguidos >= 2) avisos.push(["alerta", `${r.stops_seguidos} stops seguidos hoy. Tu regla dice parar hasta mañana.`]);
  $("#p-riesgo").innerHTML = `<div class="cab"><h2>Lo que puedes perder</h2><span>${esc(c.servidor)} ${esc(c.id)}</span></div>
    <div class="grande">${usd(Math.max(0, m))}</div>
    <div class="suave">Manda el límite ${r.margen_total <= r.margen_dia ? "total" : "del día"}</div>
    ${avisos.map(a => `<div class="caja ${a[0]}">${a[1]}</div>`).join("")}
    ${medidor("Límite del día", r.margen_dia, r.tope_dia, r.suelo_dia)}
    ${medidor("Límite total", r.margen_total, r.tope_total, r.suelo_total)}
    <div style="margin-top:12px">
      <div class="fila"><span>Equity</span><b>${usd(c.equity, 2)}</b></div>
      <div class="fila"><span>Hoy</span><b class="${tono(hoy)}">${usdS(hoy, 2)}</b></div>
      <div class="fila"><span>Operaciones hoy</span><b>${r.ops_hoy}</b></div>
    </div>`;
}
function pintarPosiciones() {
  const ps = V.posiciones;
  $("#p-posiciones").innerHTML = `<div class="cab"><h2>Posiciones abiertas</h2><span>Se gestionan en MT5</span></div>` + (!ps.length ? `<p class="suave">No hay posiciones abiertas.</p>` :
    tabla([["Lado"], ["Símbolo"], ["Lote", 1], ["Entrada", 1], ["Precio", 1], ["Stop", 1], ["Objetivo", 1], ["Resultado", 1]], ps.map(p => `<tr>${td(LADO[p.lado], false)}${td(esc(p.simbolo), false)}${td(fmt(p.lote))}${td(fmt(p.entrada))}${td(fmt(p.precio))}${td(p.sl ? fmt(p.sl) : "Sin stop", true, p.sl ? "" : "baja")}${td(p.tp ? fmt(p.tp) : "—")}${td(usdS(p.pl, 2), true, tono(p.pl))}</tr>`)));
  rayasPos.forEach(r => velas.removePriceLine(r));
  rayasPos = ps.filter(p => p.simbolo === "XAUUSD").flatMap(p => [[p.entrada, `${LADO[p.lado]} ${fmt(p.lote)}`, "#e6e9ee"], [p.sl, "Stop", color("--baja")], [p.tp, "Objetivo", color("--sube")]]
    .filter(x => x[0]).map(([price, title, c]) => velas.createPriceLine({ price, title, color: c, lineWidth: 1, lineStyle: 0, axisLabelVisible: true })));
}
function pintarSistema() {
  const s = G.sistema, u = s.ultima;
  if (!u) { $("#p-sistema").innerHTML = `<h2>Sistema medido</h2><p class="nota">No hay ninguna configuración aprobada.</p>`; return; }
  const m = s.medida;
  $("#p-sistema").innerHTML = `<div class="cab"><h2>Sistema medido, 30M</h2><span>${reloj(s.cierre, HM)} NY</span></div>
    <div class="grande ${u.entrada ? tono(u.lado) : ""}">${u.entrada ? "En " + LADO[u.lado].toLowerCase() : "Fuera"}</div>
    <div class="suave">${u.entrada ? `Desde ${fmt(u.precio)}, ${reloj(u.time, DHM)}` : `La última señal (${LADO[u.lado].toLowerCase()}) no pasó el filtro`}</div>
    <div style="margin-top:10px">
      <div class="fila"><span>Línea del bot</span><b>${fmt(s.linea)}</b></div>
      <div class="fila"><span>Tendencia EMA 200</span><b>${s.tendencia > 0 ? "Alcista" : "Bajista"}</b></div>
      <div class="fila"><span>Tendencia 4H</span><b>${s.h4 > 0 ? "Alcista" : "Bajista"}</b></div>
    </div>
    <p class="nota">En 2025-2026 ganó el ${fmt(m.ganan_pct, 0)} % de ${m.n} operaciones, con factor de beneficio ${fmt(m.pf)}. Tuvo rachas de hasta ${s.racha} pérdidas. Entrar tarde no es lo que se midió.</p>`;
}
function pintarProyeccion() {
  const p = G.proyeccion, t = MARCOS.find(m => m[0] === tf)[1];
  let h = `<div class="cab"><h2>Hasta dónde puede llegar</h2><span>${t}</span></div>`;
  if (p.desde) h += `<div class="fila"><span>${p.lado > 0 ? "Sube" : "Baja"} desde</span><b>${fmt(p.desde)}</b></div>
    <div class="fila"><span>Lleva recorrido</span><b>${fmt(p.recorrido_atr, 1)} ATR</b></div>`;
  if (!p.aplica) h += `<p class="nota">Sin proyección. ${esc(p.motivo)}</p>`;
  else h += `<div class="fila"><span>Rebote típico</span><b>${fmt(p.p50)}</b></div>
    ${tabla([["Retroceso"], ["Precio", 1], ["Probabilidad", 1]], p.niveles.map(n => `<tr>${td(`${fmt(n.pct, 1)} %`, false)}${td(fmt(n.precio))}${td(n.hecho ? "Ya llegó" : n.prob >= 100 ? "Más del 99 %" : fmt(n.prob, 0) + " %")}</tr>`))}
    <p class="nota">Frecuencia histórica en ${p.n} casos con una pierna de ${p.banda}. No predice la dirección.</p>`;
  $("#p-proyeccion").innerHTML = h;
}
function ponerStop() {
  if (!stopTocado && G) $("#c-stop").value = (2 * G.atr15).toFixed(1);
}
function calcular() {
  if (!V) return;
  const riesgo = +$("#c-riesgo").value, stop = +$("#c-stop").value, out = $("#c-salida");
  if (!(riesgo > 0 && stop > 0)) { out.innerHTML = `<p class="nota">Escribe el riesgo y la distancia del stop.</p>`; return; }
  const porLote = stop * V.contrato, libre = util(V.riesgo) - V.riesgo.riesgo_abierto;
  const lote = Math.min(V.lote_max, Math.floor(riesgo / porLote / V.paso + 1e-9) * V.paso), pierde = lote * porLote;
  if (lote < V.lote_min) { out.innerHTML = `<div class="caja alerta">Con ese stop, el lote mínimo (${fmt(V.lote_min)}) arriesga ${usd(V.lote_min * porLote, 2)}.</div>`; return; }
  out.innerHTML = `<div class="grande">${fmt(lote)} lotes</div>
    <div class="fila"><span>Pierdes si salta el stop</span><b>${usd(pierde, 2)}</b></div>
    <div class="fila"><span>Del margen que te queda</span><b>${libre > 0 ? fmt(100 * pierde / libre, 0) + " %" : "—"}</b></div>
    ${pierde >= libre ? `<div class="caja peligro">Ese stop rompería un límite de la cuenta.</div>` : pierde > libre / 3 ? `<div class="caja alerta">Tres pérdidas así te dejan sin margen.</div>` : ""}
    <p class="nota">No incluye comisión ni deslizamiento.${stopTocado || !G ? "" : ` El stop sugerido son 2 ATR de 15M.`}</p>`;
}
$("#c-riesgo").value = leer("riesgo", 100);
$("#c-riesgo").oninput = e => { guardar("riesgo", +e.target.value); calcular(); };
$("#c-stop").oninput = () => { stopTocado = true; calcular(); };

function pintarDato() {
  const p = $("#p-dato"), ahora = Date.now() / 1000;
  let h = `<div class="cab"><h2>Próximo dato fuerte</h2><span>USD, impacto alto</span></div>`;
  if (!CAL) h += `<p class="nota">Cargando el calendario…</p>`;
  else if (!CAL.items.length) h += `<div class="caja alerta">El calendario no cargó. Revísalo aparte antes de operar.</div>`;
  else {
    const altos = CAL.items.filter(e => e.impacto === "High"), enVentana = altos.find(e => ahora > e.t - 900 && ahora < e.t + 1800), e = enVentana || altos.find(x => x.t > ahora);
    if (!e) h += `<p class="nota">No queda ninguno esta semana.</p>`;
    else {
      const min = Math.round((e.t - ahora) / 60);
      h += `<b>${esc(e.titulo)}</b><div class="suave">${horaNY(e.t, { weekday: "short", ...DHM })} NY${min > 0 ? `, en ${min >= 60 ? Math.floor(min / 60) + " h " : ""}${min % 60} min` : ""}</div>`;
      if (enVentana) h += `<div class="caja peligro">Ventana de noticia: no abras hasta 30 min después.</div>`;
    }
    if (CAL.error) h += `<p class="nota">Datos leídos a las ${horaNY(CAL.leido, HM)}; la última actualización falló.</p>`;
  }
  p.innerHTML = h;
}

/* ── ciclo en vivo ──────────────────────────────────────────────── */
function fallo(e) {
  $("#estado").className = "estado caido"; $("#estado").textContent = "Sin conexión";
  $("#aviso").hidden = false;
  $("#aviso").textContent = (e instanceof TypeError ? "El panel no responde. Ábrelo de nuevo con panel.cmd." : `MT5 no responde: ${e.message}`) + (V ? " Lo que ves es lo último que se leyó." : "");
}
async function latido() {
  try {
    const pedido = tf, v = await api("vivo?tf=" + pedido), antes = V?.bid;
    v.tf = pedido; V = v;
    $("#bid").textContent = fmt(v.bid);
    $("#bid").className = antes == null || v.bid === antes ? "" : v.bid > antes ? "sube" : "baja";
    $("#spread").textContent = `spread ${fmt(v.ask - v.bid)}`;
    document.title = `${fmt(v.bid)} · MCP Trade`;
    const quieto = v.edad > 120, s = v.sesion;
    $("#estado").className = "estado " + (quieto ? "quieto" : "vivo");
    $("#estado").textContent = quieto ? `Sin precios hace ${v.edad > 5400 ? Math.round(v.edad / 3600) + " h" : Math.round(v.edad / 60) + " min"}` : "En vivo";
    $("#sesion").textContent = `${s.hora_ny} NY · ${s.killzones.map(k => KZ[k]).join(", ") || "Fuera de killzone"}`;
    const ini = v.riesgo;
    $("#aviso").hidden = !(ini.declarado && ini.inicial && ini.declarado !== ini.inicial);
    $("#aviso").textContent = `El .env dice que la cuenta empezó con ${usd(ini.declarado)}, pero MT5 registra ${usd(ini.inicial)}. Los límites de aquí usan el dato de MT5.`;
    pintarRiesgo(); pintarPosiciones(); calcular();
    if (pedido === tf && G?.tf === tf && v.barra.time >= G.velas.at(-1).time) velas.update(v.barra);
    if (pedido === tf && (G?.tf !== tf || v.barra.time !== latido.barra)) { latido.barra = v.barra.time; await cargarGrafico(); }
  } catch (e) { fallo(e); }
  setTimeout(latido, document.hidden ? 10000 : 2000);
}
async function cargarCalendario() {
  try { CAL = await api("calendario"); } catch (e) { CAL = { items: [], error: e.message }; }
  pintarDato();
}

/* ── cuenta ─────────────────────────────────────────────────────── */
let C = null, filtro = "todo", curva = null;
const agrupa = (ops, f) => ops.reduce((m, o) => { const k = f(o), x = m.get(k) || { n: 0, g: 0, v: 0 }; x.n++; x.g += o.neto > 0; x.v += o.neto; return m.set(k, x); }, new Map());
const tablaGrupo = (nombre, filas) => `<details><summary>Ver tabla</summary>${tabla([[nombre], ["Operaciones", 1], ["Ganadas", 1], ["Neto", 1]], filas.map(([k, x]) => `<tr>${td(esc(k), false)}${td(x.n)}${td(fmt(100 * x.g / x.n, 0) + " %")}${td(usdS(x.v), true, tono(x.v))}</tr>`))}</details>`;
const ayudaG = (k, x) => `${k}\n${usdS(x.v)} en ${x.n} operaciones\n${fmt(100 * x.g / x.n, 0)} % ganadas`;
async function verCuenta() { C = await api("cuenta"); pintarCuenta(); }
function pintarCuenta() {
  const v = $("#v-cuenta"), desde = { todo: 0, 30: 30, 7: 7 }[filtro];
  const corte = desde ? Date.now() / 1000 - desde * 86400 : 0, ops = C.ops.filter(o => o.cierra >= corte);
  const gan = ops.filter(o => o.neto > 0), per = ops.filter(o => o.neto < 0), sum = a => a.reduce((s, o) => s + o.neto, 0);
  const neto = sum(ops), pf = per.length ? sum(gan) / -sum(per) : null;
  const dias = [...agrupa(ops, o => o.dia)], horas = agrupa(ops, o => o.hora), ses = [...agrupa(ops, o => o.sesion)].map(([k, x]) => [KZ[k] || k, x]).sort((a, b) => b[1].v - a[1].v), lados = [...agrupa(ops, o => o.lado)].map(([k, x]) => [LADO[k], x]);
  const listaH = [...horas].sort((a, b) => a[0] - b[0]).map(([k, x]) => [k + " h", x]);
  const peor = ses.at(-1);
  curva?.remove(); curva = null;
  v.innerHTML = `<div class="titular"><h1>${!ops.length ? "No hay operaciones en este periodo" : `La cuenta ${neto >= 0 ? "gana" : "pierde"} ${usd(Math.abs(neto))} en ${ops.length} operaciones`}</h1>
    ${peor && peor[1].v < 0 ? `<p>Donde más se pierde: ${esc(peor[0])}, con ${usdS(peor[1].v)} en ${peor[1].n} operaciones.</p>` : ""}</div>
    <div class="filtros" role="group" aria-label="Periodo">${[["todo", "Todo"], ["30", "30 días"], ["7", "7 días"]].map(([k, t]) => `<button data-f="${k}" aria-pressed="${filtro === k}">${t}</button>`).join("")}</div>` + (!ops.length ? "" : `
    <div class="rejilla">
    <div class="panel c12 cifras">
      <div><span>Ganadas</span><b>${fmt(100 * gan.length / ops.length, 0)} %</b></div>
      <div><span>Factor de beneficio</span><b>${fmt(pf)}</b></div>
      <div><span>Ganancia media</span><b>${usd(gan.length ? sum(gan) / gan.length : null)}</b></div>
      <div><span>Pérdida media</span><b>${usd(per.length ? sum(per) / per.length : null)}</b></div>
      <div><span>Mejor día</span><b>${usdS(Math.max(...dias.map(d => d[1].v)))}</b></div>
      <div><span>Peor día</span><b>${usdS(Math.min(...dias.map(d => d[1].v)))}</b></div>
    </div>
    <div class="panel c12"><div class="cab"><h2>Balance tras cada cierre</h2><span>Empezó con ${usd(C.inicial)}</span></div><div id="curva" style="height:260px"></div></div>
    <div class="panel c8"><div class="cab"><h2>Neto por hora de entrada</h2><span>Hora de Nueva York</span></div>${barras(listaH.map(([k, x]) => ({ k, v: x.v, g: ayudaG(k, x) })))}${tablaGrupo("Hora", listaH)}</div>
    <div class="panel c4"><div class="cab"><h2>Compras y ventas</h2></div>${lados.map(([k, x]) => `<div class="medidor"><div class="suave">${k}</div><div class="grande ${tono(x.v)}">${usdS(x.v)}</div><div class="nota" style="margin-top:2px">${x.n} operaciones, ${fmt(100 * x.g / x.n, 0)} % ganadas</div></div>`).join("")}</div>
    <div class="panel c12"><div class="cab"><h2>Neto por sesión</h2></div>${tabla([["Sesión"], ["Operaciones", 1], ["Ganadas", 1], ["Neto", 1], ["Por operación", 1]], ses.map(([k, x]) => `<tr>${td(esc(k), false)}${td(x.n)}${td(fmt(100 * x.g / x.n, 0) + " %")}${td(usdS(x.v), true, tono(x.v))}${td(usdS(x.v / x.n, 2), true, tono(x.v))}</tr>`))}</div>
    <div class="panel c12"><div class="cab"><h2>Últimas operaciones</h2><span>Hora de Nueva York</span></div>${tabla([["Cierre"], ["Símbolo"], ["Lado"], ["Lote", 1], ["Entrada", 1], ["Salida", 1], ["Duración", 1], ["Cerró por"], ["Neto", 1]], ops.slice(-60).reverse().map(o => { const m = Math.round((o.cierra - o.abre) / 60); return `<tr>${td(reloj(o.cierra, DHM), false)}${td(esc(o.simbolo), false)}${td(LADO[o.lado], false)}${td(fmt(o.lote))}${td(fmt(o.entrada))}${td(fmt(o.salida))}${td(m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`)}${td(esc(o.razon), false)}${td(usdS(o.neto, 2), true, tono(o.neto))}</tr>`; }))}</div>
    </div>`);
  if (!ops.length) return;
  let b = C.inicial;
  const pts = new Map();
  C.ops.forEach(o => { b += o.neto; if (o.cierra >= corte) pts.set(o.cierra, b); });
  curva = LC.createChart($("#curva"), base());
  const s = curva.addSeries(LC.LineSeries, { color: color("--oro"), lineWidth: 2, priceLineVisible: false });
  s.setData([...pts].map(([time, value]) => ({ time, value })));
  s.createPriceLine({ price: C.inicial, color: "#7d8695", lineWidth: 1, lineStyle: 2, title: "Inicial", axisLabelVisible: true });
  curva.timeScale().fitContent();
}
$("#v-cuenta").onclick = e => { const b = e.target.closest("[data-f]"); if (b) { filtro = b.dataset.f; pintarCuenta(); } };

/* ── evidencia ──────────────────────────────────────────────────── */
async function verEvidencia() {
  const d = await api("evidencia"), e = d.ventaja.elegida, R = d.rebotes, r2 = x => signo(x, 3) + " R", buena = f => f.peor > 0.02;
  const anos = e ? Object.entries(e.por_ano) : [];
  const horas = d.horas.filas.sort((a, b) => a.hora - b.hora);
  $("#v-evidencia").innerHTML = `<div class="titular"><h1>Lo que sobrevivió a las pruebas y lo que no</h1>
    <p>Son resultados sobre datos históricos, no una promesa. R es el riesgo de una operación: +0,2 R significa ganar 20 centavos por cada dólar arriesgado.</p></div>
  <div class="rejilla">
  ${!e ? "" : `<div class="panel c12"><div class="cab"><h2>Sistema de tendencia en 30M</h2><span>Medido el ${esc(d.ventaja.medido)}</span></div>
    <p class="suave">Pasaron ${d.ventaja.pasan} de ${d.ventaja.probadas} configuraciones. Esta gana en los tres periodos, pero acierta menos de la mitad de las veces.</p>
    ${tabla([["Periodo"], ["Operaciones", 1], ["Ganadas", 1], ["Factor de beneficio", 1], ["Por operación", 1]], [...e.tramos.map((t, i) => [d.ventaja.tramos[i], t]), ["Solo compras", e.compras], ["Solo ventas", e.ventas]].map(([k, t]) => `<tr>${td(esc(k), false)}${td(t.n)}${td(fmt(t.ganan_pct, 0) + " %")}${td(fmt(t.pf))}${td(r2(t.r), true, tono(t.r))}</tr>`))}
    <p class="nota">Peor racha: ${e.peor_racha_perdidas} pérdidas seguidas. Peor caída: ${fmt(e.peor_caida_r, 1)} R. Da ${fmt(e.ops_por_semana, 1)} operaciones por semana.</p></div>
  <div class="panel c6"><div class="cab"><h2>Resultado por año</h2><span>En R</span></div>${barras(anos.map(([k, x]) => ({ k, v: x.r, g: `${k}\n${signo(x.r, 1)} R en ${x.n} operaciones` })), { valor: x => signo(x, 1) })}</div>`}
  <div class="panel c6"><div class="cab"><h2>Cuánto se mueve el oro en una hora</h2><span>USD, mediana por hora NY</span></div>${barras(horas.map(h => ({ k: h.hora + " h", v: h.rango, g: `${h.hora}:00 NY\n${fmt(h.rango, 1)} USD` })), { valor: x => fmt(x, 1), unico: "#7f9fd6" })}
    <details><summary>Ver tabla</summary>${tabla([["Hora NY"], ["USD", 1]], horas.map(h => `<tr>${td(h.hora + ":00", false)}${td(fmt(h.rango, 1))}</tr>`))}</details></div>
  <div class="panel c12"><div class="cab"><h2>Entrar en el retroceso</h2><span>Objetivo de 2 R</span></div>
    <p class="suave">${d.retroceso.filter(buena).length === 1 ? "Solo una regla gana en los dos periodos. Las demás empatan o pierden." : `${d.retroceso.filter(buena).length} reglas ganan con claridad en los dos periodos.`}</p>
    ${tabla([["Lado"], ["Regla"], ["2022-2024", 1], ["2025-2026", 1], ["Operaciones", 1]], d.retroceso.map(f => { const t = f.tramos; return `<tr class="${buena(f) ? "marcada" : ""}">${td(f.lado === "venta" ? "Venta" : "Compra", false)}${td(esc(f.regla), false)}${["2022-2024", "2025-2026"].map(k => td(r2(t[k]?.r_medio), true, tono(t[k]?.r_medio))).join("")}${td(Object.values(t).reduce((s, x) => s + x.n, 0))}</tr>`; }))}</div>
  <div class="panel c12"><div class="cab"><h2>Tamaño de los rebotes</h2><span>Desde 2022</span></div>
    ${tabla([["Marco"], ["Casos", 1], ["Rebote típico", 1], ["1 de cada 4 pasa de", 1], ["Llega al 50 %", 1], ["Llega al 61,8 %", 1], ["Llega al 100 %", 1]], Object.entries(R).map(([k, x]) => `<tr>${td(MARCOS.find(m => m[0] === k)[1], false)}${td(x.n)}${td(fmt(x.atr_p50, 1) + " ATR")}${td(fmt(x.atr_p75, 1) + " ATR")}${["50", "61.8", "100"].map(n => td(fmt(x.llega[n], 0) + " %")).join("")}</tr>`))}
    <p class="nota">Order blocks, vacíos, pivotes, números redondos y Fibonacci no frenan el rebote más que el azar. Se probaron ${fmt(d.investigador.probadas, 0)} reglas para anticipar un rebote y pasaron ${d.investigador.reglas}.</p></div>
  </div>`;
}

/* ── noticias ───────────────────────────────────────────────────── */
async function verNoticias() {
  const [t] = await Promise.all([api("titulares"), cargarCalendario()]), ahora = Date.now() / 1000;
  const IMP = { High: "Alto", Medium: "Medio", Low: "Bajo", Holiday: "Festivo" };
  let dia = "";
  const cal = CAL.items.map(e => {
    const d = horaNY(e.t, { weekday: "long", day: "numeric", month: "long" }), cab = d !== dia ? `<div class="dia">${d}</div>` : "";
    dia = d;
    return `${cab}<div class="evento ${e.t < ahora ? "pasado" : ""}"><span class="n">${horaNY(e.t, HM)}</span><span class="impacto ${esc(e.impacto)}">${esc(IMP[e.impacto] || e.impacto)}</span><span>${esc(e.titulo)}</span><span class="n suave">${e.previsto ? "Prev. " + esc(e.previsto) : ""}</span></div>`;
  }).join("");
  const hace = s => { const m = Math.max(0, Math.round((ahora - s) / 60)); return m < 60 ? `hace ${m} min` : m < 1440 ? `hace ${Math.round(m / 60)} h` : `hace ${Math.round(m / 1440)} d`; };
  $("#v-noticias").innerHTML = `<div class="titular"><h1>Qué puede mover el oro</h1><p>Datos de Estados Unidos y titulares de los últimos dos días.</p></div><div class="rejilla">
    <div class="panel c6"><div class="cab"><h2>Calendario de la semana</h2><span>Hora de Nueva York</span></div>${cal || `<p class="vacio">El calendario no cargó. Revísalo aparte antes de operar.</p>`}</div>
    <div class="panel c6"><div class="cab"><h2>Titulares</h2><span>Google News</span></div>${t.items.length ? `<ul class="lista">${t.items.slice(0, 25).map(x => `<li><a href="${esc(x.enlace)}" target="_blank" rel="noopener noreferrer">${esc(x.titulo)}</a><small>${esc(x.medio)}, ${hace(x.t)}</small></li>`).join("")}</ul>` : `<p class="vacio">Los titulares no cargaron. Se reintenta en dos minutos.</p>`}</div></div>`;
}

/* ── piloto ─────────────────────────────────────────────────────── */
async function verPiloto() {
  const p = await api("piloto"), m = p.metricas, d = p.direccion, es = p.entradas_detalle || [], ult = es.find(e => e.entrada != null)?.ts, sinEnviar = es.filter(e => e.entrada == null).length;
  const f = s => new Date(s).toLocaleString("es-CO", { timeZone: "America/New_York", hourCycle: "h23", dateStyle: "medium", timeStyle: "short" });
  const dias = ult ? Math.floor((Date.now() - new Date(ult)) / 864e5) : 0;
  $("#v-piloto").innerHTML = `<div class="titular"><h1>${!es.length ? "El piloto no tiene entradas" : dias > 1 ? `El piloto lleva ${dias} días sin entrar` : "El piloto está activo"}</h1>
    <p>Es un experimento: el agente toma posición cada ${fmt(p.cada_horas, 0)} horas para medir si acierta la dirección.${p.cerradas < 100 ? ` Con ${p.cerradas} entradas cerradas todavía no se puede concluir nada.` : ""}</p></div><div class="rejilla">
    <div class="panel c12 cifras"><div><span>Símbolo</span><b>${esc(p.simbolo || "—")}</b></div><div><span>Entradas</span><b>${p.entradas ?? 0}</b></div><div><span>Cerradas</span><b>${p.cerradas ?? 0}</b></div>
      <div><span>Acierta la dirección</span><b>${d?.n ? fmt(d.acierto_pct, 0) + " %" : "—"}</b></div><div><span>Resultado</span><b>${m ? signo(m.r_total) + " R" : "—"}</b></div></div>
    <div class="panel c12"><div class="cab"><h2>Entradas</h2><span>Hora de Nueva York</span></div>${sinEnviar ? `<p class="nota">${sinEnviar} de las últimas ${es.length} no se llegaron a enviar y no aparecen aquí.</p>` : ""}${es.filter(e => e.entrada != null).map(e => `<div class="entrada"><div class="cab"><b>${e.lado === "compra" ? "Compra" : "Venta"} en ${fmt(e.entrada)}</b><span>${f(e.ts)}</span></div>
      <div class="suave">Stop ${fmt(e.sl)}, objetivo ${fmt(e.tp)}. Estado: ${esc(e.estado)}${e.r != null ? `, <span class="${tono(e.r)}">${signo(e.r)} R</span>` : ""}${e.confianza ? `. Confianza ${esc(e.confianza)}` : ""}</div>
      ${e.razonamiento ? `<details><summary>Por qué entró</summary><p>${esc(e.razonamiento)}</p>${e.riesgos ? `<p>Riesgos: ${esc(e.riesgos)}</p>` : ""}</details>` : ""}</div>`).join("") || `<p class="vacio">Sin entradas.</p>`}</div>
    ${p.notas?.cuerpo ? `<div class="panel c12"><h2>Lo que aprendió</h2><p class="nota" style="white-space:pre-wrap">${esc(p.notas.cuerpo)}</p></div>` : ""}</div>`;
}

/* ── navegacion ─────────────────────────────────────────────────── */
const VISTAS = { mesa: null, cuenta: verCuenta, evidencia: verEvidencia, noticias: verNoticias, piloto: verPiloto };
async function navegar() {
  const v = location.hash.slice(1) in VISTAS ? location.hash.slice(1) : "mesa", caja = $("#v-" + v);
  document.querySelectorAll(".vista").forEach(x => { x.hidden = x !== caja; });
  document.querySelectorAll("#nav a").forEach(a => a.hash === "#" + v ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  scrollTo(0, 0);
  if (!VISTAS[v]) return;
  if (!caja.innerHTML) caja.innerHTML = `<p class="vacio">Cargando…</p>`;
  try { await VISTAS[v](); } catch (e) { caja.innerHTML = `<div class="titular"><h1>No se pudo cargar</h1><p>${esc(e.message)}</p></div>`; }
}
addEventListener("hashchange", navegar);
pintarCapas(); pintarDato(); navegar(); latido(); cargarCalendario();
setInterval(cargarCalendario, 600000);
setInterval(pintarDato, 30000);
