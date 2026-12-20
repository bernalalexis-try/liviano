import hmac
import json
import os
import secrets
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import steam

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
PAGINAS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/estilo.css": ("estilo.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/icono.svg": ("icono.svg", "image/svg+xml"),
}
TEMAS = {"oscuro", "claro", "negro"}
SIN_VENTANA = 150
SALTO = 30


class Servidor(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, motor, puerto=0):
        super().__init__(("127.0.0.1", puerto), Pedido)
        self.motor = motor
        self.ventana = None
        self.clave = secrets.token_urlsafe(32)
        self.sigue()

    @property
    def lugar(self):
        return f"127.0.0.1:{self.server_address[1]}"

    @property
    def direccion(self):
        return f"http://{self.lugar}/?clave={self.clave}"

    def sigue(self, segundos=SIN_VENTANA):
        self.vence = time.monotonic() + segundos

    @property
    def _hay_trabajo(self):
        # En pausa nada avanza: sin una ventana para seguir, quedaría abierto para siempre.
        con_ventana = self.ventana is not None and self.ventana.poll() is None
        return self.motor.ocupado and (not self.motor.pausa or con_ventana)

    def vigilar(self):
        ahora = time.monotonic()
        while ahora < self.vence or self._hay_trabajo:
            time.sleep(1)
            antes, ahora = ahora, time.monotonic()
            # Un salto así es la PC que estuvo suspendida: la ventana puede seguir abierta.
            if ahora - antes > SALTO:
                self.sigue()
        self.shutdown()

    def handle_error(self, request, client_address):
        pass


class Pedido(BaseHTTPRequestHandler):
    server_version = "Liviano"
    sys_version = ""

    def log_message(self, *_):
        pass

    def _responder(self, codigo, cuerpo=b"", tipo="application/json", cabeceras=(), guardar="no-store"):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", guardar)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
        )
        for nombre, valor in cabeceras:
            self.send_header(nombre, valor)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, datos):
        self._responder(200, json.dumps(datos).encode())

    def _archivo(self, ruta, tipo, guardar="no-store"):
        with open(ruta, "rb") as archivo:
            self._responder(200, archivo.read(), tipo, guardar=guardar)

    def _es_la_clave(self, valor):
        return hmac.compare_digest(valor.encode(), self.server.clave.encode())

    def _galleta(self):
        try:
            galletas = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        return galletas["liviano"].value if "liviano" in galletas else ""

    def _lugar_correcto(self):
        return self.headers.get("Host") == self.server.lugar

    def _permitido(self):
        return self._lugar_correcto() and self._es_la_clave(self._galleta())

    def do_GET(self):
        partes = urlsplit(self.path)
        clave = parse_qs(partes.query).get("clave", [""])[0]
        if self._lugar_correcto() and self._es_la_clave(clave):
            galleta = f"liviano={clave}; HttpOnly; SameSite=Strict; Path=/"
            self._responder(303, cabeceras=[("Location", "/"), ("Set-Cookie", galleta)])
        elif not self._permitido():
            self._responder(403)
        elif partes.path in PAGINAS:
            nombre, tipo = PAGINAS[partes.path]
            self._archivo(os.path.join(WEB, nombre), tipo)
        elif partes.path == "/api/estado":
            self.server.sigue()
            self._json(self.server.motor.estado())
        elif partes.path == "/api/progreso":
            self.server.sigue()
            self._json(self.server.motor.progreso())
        elif partes.path.startswith("/tapa/"):
            ruta = steam.tapa(self.server.motor.steam, partes.path[6:])
            if ruta:
                self._archivo(ruta, "image/jpeg", "private, max-age=86400")
            else:
                self._responder(404)
        else:
            self._responder(404)

    def do_POST(self):
        if not self._permitido() or self.headers.get("Origin") != f"http://{self.server.lugar}":
            self._responder(403)
            return
        try:
            largo = int(self.headers.get("Content-Length", 0))
            if not 0 < largo <= 65536:
                raise ValueError
            datos = json.loads(self.rfile.read(largo))
            respuesta = self._accion(datos["accion"], datos)
        except (ValueError, KeyError, TypeError):
            self._responder(400)
            return
        self._json(respuesta)

    def _accion(self, nombre, datos):
        motor = self.server.motor
        ids = datos.get("ids", [])
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise ValueError
        if nombre in ("comprimir", "descomprimir"):
            return {"cantidad": motor.pedir(nombre, ids)}
        if nombre == "pausar":
            motor.pausar()
        elif nombre == "cancelar":
            for codigo in ids:
                motor.cancelar(codigo)
        elif nombre == "vaciar":
            motor.vaciar()
        elif nombre == "analizar":
            motor.buscar()
        elif nombre == "borrar":
            motor.datos.borrar_actividad()
        elif nombre == "tema" and datos.get("valor") in TEMAS:
            motor.datos.ajustar("tema", datos["valor"])
        elif nombre == "cerrar":
            self.server.sigue(5)
        else:
            raise ValueError
        return {}


def atender(servidor):
    threading.Thread(target=servidor.vigilar, daemon=True).start()
    servidor.serve_forever(poll_interval=0.2)
    servidor.server_close()
