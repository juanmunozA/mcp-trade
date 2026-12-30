"""
Panel local de MCP Trade.

    .venv\\Scripts\\python.exe -m panel [--abrir]

Solo escucha en 127.0.0.1 porque muestra la cuenta de fondeo. Todo es lectura.
"""

from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv

from panel import estudios, fuentes, mercado

WEB = Path(__file__).with_name("web")
PUERTO = int(os.getenv("PANEL_PUERTO", "8800"))
ESTATICOS = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"), "/app.js": ("app.js", "text/javascript"),
             "/charts.js": ("lightweight-charts.js", "text/javascript")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
log = logging.getLogger("panel")

_piloto: dict = {"t": 0.0, "v": None}
_candado_piloto = threading.Lock()


def piloto() -> dict:
    from materias import api
    with _candado_piloto:
        if _piloto["v"] is None or time.time() - _piloto["t"] > 120:
            _piloto.update(v=api.piloto() | {"notas": api.notas()}, t=time.time())
        return _piloto["v"]


def _tf(q: dict) -> str:
    tf = q.get("tf", ["M15"])[0]
    return tf if tf in mercado.MARCOS else "M15"


RUTAS = {
    "/api/vivo": lambda q: mercado.vivo(_tf(q)),
    "/api/grafico": lambda q: mercado.grafico(_tf(q)),
    "/api/cuenta": lambda q: mercado.cuenta(),
    "/api/evidencia": lambda q: estudios.evidencia(),
    "/api/calendario": lambda q: fuentes.calendario(),
    "/api/titulares": lambda q: fuentes.titulares(),
    "/api/piloto": lambda q: piloto(),
}


def _limpio(x):
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: _limpio(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_limpio(v) for v in x]
    return x


class Manejador(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        # sin esto, una web ajena podria leer la cuenta apuntando su dominio a 127.0.0.1
        if self.headers.get("Host") not in (f"127.0.0.1:{PUERTO}", f"localhost:{PUERTO}"):
            return self._enviar(403, "text/plain", b"host no permitido")
        url = urlparse(self.path)
        if url.path in ESTATICOS:
            archivo, tipo = ESTATICOS[url.path]
            return self._enviar(200, tipo, (WEB / archivo).read_bytes())
        if url.path not in RUTAS:
            return self._enviar(404, "text/plain", b"no existe")
        try:
            codigo, cuerpo = 200, RUTAS[url.path](parse_qs(url.query))
        except Exception as exc:  # noqa: BLE001
            log.warning("%s: %s: %s", url.path, type(exc).__name__, exc)
            codigo, cuerpo = 503, {"error": str(exc)[:240] or type(exc).__name__}
        self._enviar(codigo, "application/json", json.dumps(_limpio(cuerpo), default=str, ensure_ascii=False).encode())

    def _enviar(self, codigo: int, tipo: str, cuerpo: bytes) -> None:
        try:
            self.send_response(codigo)
            self.send_header("Content-Type", f"{tipo}; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", CSP)
            self.end_headers()
            self.wfile.write(cuerpo)
        except ConnectionError:
            pass

    def log_message(self, *_args) -> None:
        pass


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    load_dotenv(estudios.RED.parents[1] / ".env")
    url = f"http://127.0.0.1:{PUERTO}"
    try:
        srv = Servidor(("127.0.0.1", PUERTO), Manejador)
    except OSError:
        print(f"El puerto {PUERTO} ya está en uso; puede que el panel ya esté abierto en {url}")
        srv = None
    if "--abrir" in sys.argv:
        webbrowser.open(url)
    if srv:
        print(f"Panel en {url}  (Ctrl+C para cerrar)", flush=True)
        with contextlib.suppress(KeyboardInterrupt):
            srv.serve_forever()


if __name__ == "__main__":
    main()
