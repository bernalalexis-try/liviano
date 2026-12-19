"""Abre Liviano.exe con un juego inventado, lo comprime y lo descomprime."""

import http.cookiejar
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

CONTENIDO = b"Liviano comprime este texto repetido. " * 200_000
MANIFIESTO = '"AppState"\n{\n"appid" "1"\n"name" "Prueba"\n"installdir" "Prueba"\n"StateFlags" "4"\n}\n'


def esperar(condicion, que, segundos=60):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        resultado = condicion()
        if resultado:
            return resultado
        time.sleep(0.2)
    raise SystemExit(f"Falló: {que}")


def crear_juego(biblioteca):
    carpeta = os.path.join(biblioteca, "steamapps", "common", "Prueba")
    os.makedirs(carpeta)
    with open(os.path.join(biblioteca, "steamapps", "appmanifest_1.acf"), "w") as archivo:
        archivo.write(MANIFIESTO)
    ruta = os.path.join(carpeta, "datos.bin")
    with open(ruta, "wb") as archivo:
        archivo.write(CONTENIDO)
    return ruta


def probar(exe, base):
    biblioteca = os.path.join(base, "biblioteca")
    datos = os.path.join(base, "datos")
    marca = os.path.join(datos, "abierto.txt")
    ruta = crear_juego(biblioteca)
    proceso = subprocess.Popen(
        [exe, "--sin-steam", "--sin-ventana", "--datos", datos, "--biblioteca", biblioteca]
    )
    try:
        def leer_marca():
            if not os.path.isfile(marca):
                return ""
            with open(marca, encoding="utf-8") as archivo:
                return archivo.read()

        direccion = esperar(leer_marca, "el programa no abrió")
        origen = direccion.split("/?")[0]
        navegador = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

        def traer(pagina):
            with navegador.open(origen + pagina, timeout=10) as respuesta:
                return respuesta.read()

        def pedir(accion):
            cuerpo = json.dumps({"accion": accion, "ids": ["1"]}).encode()
            pedido = urllib.request.Request(origen + "/", cuerpo, {"Origin": origen})
            navegador.open(pedido, timeout=10).close()

        def juego(estado):
            actual = json.loads(traer("/api/estado"))
            visto = actual["juegos"][0]
            return visto if not actual["cola"] and visto["estado"] == estado else None

        def intacto():
            with open(ruta, "rb") as archivo:
                return archivo.read() == CONTENIDO

        navegador.open(direccion, timeout=10).close()
        for pagina in ("/", "/app.js", "/estilo.css", "/icono.svg"):
            if not traer(pagina):
                raise SystemExit(f"Falló: {pagina} está vacía")
        print("Abre y entrega la página")

        esperar(lambda: juego("no"), "no analizó el juego")
        pedir("comprimir")
        ahorrado = esperar(lambda: juego("si"), "no comprimió")["ahorrado"]
        if ahorrado <= 0 or not intacto():
            raise SystemExit("Falló: no ahorró espacio o cambió el archivo")
        print(f"Comprime: recuperó {ahorrado} de {len(CONTENIDO)} bytes")

        pedir("descomprimir")
        if esperar(lambda: juego("no"), "no descomprimió")["ahorrado"] or not intacto():
            raise SystemExit("Falló: el archivo no volvió a como estaba")
        print("Descomprime y el archivo queda igual")

        pedir("cerrar")
        if proceso.wait(30):
            raise SystemExit(f"Falló: cerró con código {proceso.returncode}")
        print("Cierra bien")
    finally:
        if proceso.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proceso.pid)], check=False)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as base:
        probar(os.path.abspath(sys.argv[1]), base)
