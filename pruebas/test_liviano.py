"""Pruebas rápidas, sin abrir la ventana: python -m unittest discover pruebas"""

import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from liviano import inicio, windows
from liviano.datos import Datos
from liviano.motor import Motor, Tarea

MANIFIESTO = '"AppState"\n{\n"appid" "1"\n"name" "Prueba"\n"installdir" "Prueba"\n"StateFlags" "4"\n}\n'


class PruebaMotor(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.carpeta = os.path.join(base.name, "steamapps", "common", "Prueba")
        os.makedirs(self.carpeta)
        with open(os.path.join(base.name, "steamapps", "appmanifest_1.acf"), "w") as archivo:
            archivo.write(MANIFIESTO)
        self.crear_archivo(100_000)
        self.datos = Datos(os.path.join(base.name, "liviano.db"))
        self.addCleanup(self.datos.cerrar)
        self.motor = Motor(self.datos, base.name, extras=[base.name])
        self.motor.buscar()

    def crear_archivo(self, tamano):
        with open(os.path.join(self.carpeta, "datos.bin"), "wb") as archivo:
            archivo.truncate(tamano)

    def comprimir(self, pausar=False):
        tarea = Tarea(self.motor.juegos["1"], "comprimir")
        self.motor.cola = [tarea]
        if pausar:
            self.motor.pausar()
            self.motor.pausar()
        self.motor._procesar(tarea)
        self.motor.cola = []
        return self.motor.estado()["juegos"][0]

    def test_comprime(self):
        juego = self.comprimir()
        self.assertEqual(juego["estado"], "si")
        self.assertGreater(juego["ahorrado"], 0)

    def test_con_errores_no_queda_como_comprimido(self):
        real = windows.comprimir

        def fallar(ruta):
            if ruta.endswith("datos.bin"):
                raise PermissionError(13, "Acceso denegado")
            return real(ruta)

        with mock.patch.object(windows, "comprimir", fallar):
            juego = self.comprimir()
        self.assertEqual(juego["estado"], "no")
        self.assertEqual(juego["nuevo"], 0)

    def test_la_pausa_no_cambia_la_velocidad(self):
        self.crear_archivo(201 << 20)

        def tardar(_):
            time.sleep(0.05)
            return True

        with mock.patch.object(windows, "comprimir", tardar):
            self.comprimir(pausar=True)
            self.assertIsNone(self.datos.ajuste("velocidad", None))
            self.comprimir()
            self.assertIsNotNone(self.datos.ajuste("velocidad", None))

    def test_un_juego_en_la_cola_no_desaparece_al_buscar(self):
        self.motor.pedir("comprimir", ["1"])
        shutil.rmtree(self.carpeta)
        self.motor.buscar()
        estado = self.motor.estado()
        ids = {juego["id"] for juego in estado["juegos"]}
        self.assertIn(estado["cola"][0]["id"], ids)


class PruebaInicio(unittest.TestCase):
    def test_otro_programa_en_el_mismo_puerto(self):
        with socket.create_server(("127.0.0.1", 0)) as ajeno, tempfile.TemporaryDirectory() as base:
            def responder():
                conexion, _ = ajeno.accept()
                with conexion:
                    conexion.recv(4096)
                    conexion.sendall(b"esto no es HTTP\r\n")

            hilo = threading.Thread(target=responder, daemon=True)
            hilo.start()
            marca = os.path.join(base, "abierto.txt")
            with open(marca, "w", encoding="utf-8") as archivo:
                archivo.write(f"http://127.0.0.1:{ajeno.getsockname()[1]}/?clave=vieja")
            self.assertIsNone(inicio.ya_abierto(marca))
            hilo.join(5)

    def test_cierra_bien_si_falta_la_marca(self):
        with tempfile.TemporaryDirectory() as base:
            def atender(servidor):
                servidor.server_close()
                os.remove(os.path.join(base, "abierto.txt"))

            argumentos = ["liviano", "--sin-steam", "--sin-ventana", "--datos", base]
            with mock.patch.object(sys, "argv", argumentos), \
                    mock.patch.object(inicio, "atender", atender):
                inicio.principal()


if __name__ == "__main__":
    unittest.main()
