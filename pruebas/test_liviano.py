"""Pruebas rápidas, sin abrir la ventana: python -m unittest discover pruebas"""

import io
import itertools
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from liviano import archivos, inicio, motor, servidor, steam, windows
from liviano.datos import BaseDanada, Datos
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

    def llenar(self, cantidad):
        for numero in range(cantidad):
            with open(os.path.join(self.carpeta, f"{numero}.bin"), "wb") as archivo:
                archivo.truncate(100_000)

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

    def test_no_recomienda_un_juego_en_un_disco_sin_ntfs(self):
        self.motor.analizar(self.motor.juegos["1"])
        for formato, apto in (("NTFS", True), ("", True), ("exFAT", False)):
            with self.subTest(formato=formato), \
                    mock.patch.object(windows, "sistema_de_archivos", return_value=formato):
                self.motor.buscar()
                juego = self.motor.estado()["juegos"][0]
                self.assertEqual(juego["apto"], apto)
                self.assertEqual(juego["conviene"], apto)
                self.assertEqual(juego["potencial"] > 0, apto)

    def test_un_juego_nuevo_figura_sin_analizar(self):
        self.assertEqual(self.motor.estado()["juegos"][0]["estado"], "sin")
        self.motor.analizar(self.motor.juegos["1"])
        self.assertEqual(self.motor.estado()["juegos"][0]["estado"], "no")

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

    def test_mantiene_la_pc_despierta_solo_mientras_trabaja(self):
        continuo, sistema = 0x80000000, 0x1
        fijar = windows._k.SetThreadExecutionState
        estados = []

        def comprimir(ruta):
            # El análisis del final también comprime, pero solo muestras.
            if ruta.endswith("datos.bin"):
                # Windows devuelve lo que este hilo tenía pedido antes.
                estados.append(fijar(continuo | sistema))
            return True

        with mock.patch.object(windows, "comprimir", comprimir):
            self.comprimir()
        self.assertEqual(estados, [continuo | sistema])
        with self.assertRaises(OSError), windows.despierta():
            raise OSError
        self.assertEqual(fijar(continuo), continuo)

    def con_espacio(self, libre):
        uso = mock.Mock(total=1 << 40, free=libre)
        return mock.patch.object(motor.shutil, "disk_usage", lambda _: uso)

    def test_con_poco_espacio_comprime_de_a_un_archivo(self):
        for numero in range(5):
            with open(os.path.join(self.carpeta, f"{numero}.bin"), "wb") as archivo:
                archivo.truncate(100_000)
        for libre, hilos in ((400_000, motor.HILOS), (399_999, 1), (100_000, 1)):
            with self.subTest(libre=libre), self.con_espacio(libre), \
                    mock.patch.object(self.motor, "_recorrer", return_value="") as recorrer:
                self.motor._procesar(Tarea(self.motor.juegos["1"], "comprimir"))
                self.assertEqual(recorrer.call_args.args[2], hilos)
        with self.con_espacio(99_999), self.assertRaises(motor.NoSePuede):
            self.comprimir()

    def test_al_descomprimir_cuenta_la_copia_del_archivo(self):
        self.comprimir()
        juego = self.motor.juegos["1"]
        resumen = archivos.revisar(juego.carpeta)
        necesario = resumen.total - resumen.disco + motor.MARGEN + resumen.comprimidos[0].disco
        with self.con_espacio(necesario - 1), self.assertRaises(motor.NoSePuede):
            self.motor._procesar(Tarea(juego, "descomprimir"))
        with self.con_espacio(necesario):
            self.motor._procesar(Tarea(juego, "descomprimir"))
        self.assertEqual(self.motor.estado()["juegos"][0]["estado"], "no")

    def test_un_juego_en_la_cola_no_desaparece_al_buscar(self):
        self.motor.pedir("comprimir", ["1"])
        shutil.rmtree(self.carpeta)
        self.motor.buscar()
        estado = self.motor.estado()
        ids = {juego["id"] for juego in estado["juegos"]}
        self.assertIn(estado["cola"][0]["id"], ids)

    def test_se_detiene_si_steam_empieza_a_actualizar(self):
        self.llenar(20)
        hechos = []

        def comprimir(ruta):
            if ruta.startswith(windows.larga(self.carpeta)):
                hechos.append(ruta)
            return True

        with mock.patch.object(motor, "CONTROL", -1), \
                mock.patch.object(windows, "comprimir", comprimir), \
                mock.patch.object(motor.steam, "se_actualiza", lambda _: bool(hechos)):
            juego = self.comprimir()
        self.assertLess(len(hechos), 20)
        self.assertEqual(juego["estado"], "no")
        self.assertIn("Steam", self.datos.actividad()[0]["detalle"])

    def test_no_empieza_si_el_juego_se_abre_mientras_revisa_los_archivos(self):
        # La primera respuesta es el permiso; la segunda, cuando va a empezar.
        abierto = mock.Mock(side_effect=itertools.chain([False], itertools.repeat(True)))
        with mock.patch.object(windows, "esta_abierto", abierto):
            juego = self.comprimir()
        self.assertEqual(juego["ahorrado"], 0)
        self.assertEqual(self.datos.actividad()[0]["evento"], "Compresión detenida")

    def test_se_detiene_si_no_puede_ver_los_programas_abiertos(self):
        self.llenar(20)
        procesados = []

        def comprimir(ruta):
            if ruta.startswith(windows.larga(self.carpeta)):
                procesados.append(ruta)
            return True

        # La primera revisión, antes de empezar, sale bien. Las demás fallan.
        revisiones = mock.Mock(side_effect=[False] + [OSError(5, "Acceso denegado")] * 50)
        with mock.patch.object(motor, "CONTROL", -1), \
                mock.patch.object(windows, "comprimir", comprimir), \
                mock.patch.object(windows, "esta_abierto", revisiones):
            self.comprimir()
        self.assertEqual(procesados, [])
        ultima = self.datos.actividad()[0]
        self.assertEqual(ultima["evento"], "Compresión detenida")
        self.assertIn("Acceso denegado", ultima["detalle"])

    def test_ningun_hilo_sigue_mientras_otro_revisa_si_esta_abierto(self):
        self.llenar(20)
        procesados = []
        revisiones = []

        def comprimir(ruta):
            if ruta.startswith(windows.larga(self.carpeta)):
                procesados.append(ruta)
            return True

        def esta_abierto(_):
            revisiones.append(1)
            if len(revisiones) == 1:
                return False
            time.sleep(0.2)
            return True

        # El reloj salta después de las dos primeras lecturas, como al volver de una pausa larga.
        horas = itertools.chain([0, 0], itertools.repeat(100))
        with mock.patch.object(motor, "time", mock.Mock(monotonic=lambda: next(horas))), \
                mock.patch.object(windows, "comprimir", comprimir), \
                mock.patch.object(windows, "esta_abierto", esta_abierto):
            self.comprimir()
        self.assertEqual(procesados, [])

    def test_buscar_durante_el_analisis_no_cuenta_de_mas(self):
        real = self.motor.analizar
        hechos = []

        def analizar(juego):
            if not hechos:
                self.motor.buscar()
                hechos.append(self.motor.estado()["analisis"]["hechos"])
            return real(juego)

        with mock.patch.object(self.motor, "analizar", analizar):
            self.motor.empezar()
            self.addCleanup(self.motor.terminar)
            with self.motor._aviso:
                listo = self.motor._aviso.wait_for(
                    lambda: not (self.motor.analizando or self.motor.por_analizar), 10
                )
        self.assertTrue(listo)
        analisis = self.motor.estado()["analisis"]
        self.assertEqual(hechos, [0])
        self.assertEqual(analisis["hechos"], analisis["total"])

    def test_cancelar_antes_de_empezar_no_cambia_el_estado(self):
        self.assertEqual(self.comprimir()["estado"], "si")
        for tipo in ("comprimir", "descomprimir"):
            with self.subTest(tipo=tipo):
                tarea = Tarea(self.motor.juegos["1"], tipo, cancelada=True)
                self.motor._procesar(tarea)
                self.assertEqual(self.motor.estado()["juegos"][0]["estado"], "si")

    def test_un_juego_reinstalado_no_queda_como_comprimido(self):
        self.assertEqual(self.comprimir()["estado"], "si")
        os.remove(os.path.join(self.carpeta, "datos.bin"))
        self.crear_archivo(100_000)
        self.motor.analizar(self.motor.juegos["1"])
        juego = self.motor.estado()["juegos"][0]
        self.assertEqual(juego["estado"], "no")
        self.assertTrue(juego["conviene"])

    def test_un_juego_actualizado_sigue_como_comprimido(self):
        self.comprimir()
        with open(os.path.join(self.carpeta, "nuevo.bin"), "wb") as archivo:
            archivo.truncate(50_000)
        self.motor.analizar(self.motor.juegos["1"])
        juego = self.motor.estado()["juegos"][0]
        self.assertEqual(juego["estado"], "si")
        self.assertEqual(juego["nuevo"], 50_000)

    def test_recomprimir_a_medias_sigue_en_actualizaciones(self):
        self.comprimir()
        for nombre in ("bien.bin", "trabado.bin"):
            with open(os.path.join(self.carpeta, nombre), "wb") as archivo:
                archivo.truncate(50_000)
        real = windows.comprimir

        def fallar(ruta):
            if ruta.endswith("trabado.bin"):
                raise PermissionError(13, "Acceso denegado")
            return real(ruta)

        with mock.patch.object(windows, "comprimir", fallar):
            juego = self.comprimir()
        self.assertEqual(juego["estado"], "si")
        self.assertEqual(juego["nuevo"], 50_000)

    def test_descomprimir_a_medias_no_queda_como_comprimido(self):
        with open(os.path.join(self.carpeta, "trabado.bin"), "wb") as archivo:
            archivo.truncate(50_000)
        self.comprimir()
        real = windows.descomprimir

        def fallar(ruta):
            if ruta.endswith("trabado.bin"):
                raise PermissionError(13, "Acceso denegado")
            real(ruta)

        with mock.patch.object(windows, "descomprimir", fallar):
            self.motor._procesar(Tarea(self.motor.juegos["1"], "descomprimir"))
        self.assertEqual(self.motor.estado()["juegos"][0]["estado"], "parte")

    def test_si_no_descomprime_ningun_archivo_sigue_como_comprimido(self):
        self.comprimir()
        trabado = PermissionError(13, "Acceso denegado")
        with mock.patch.object(windows, "descomprimir", side_effect=trabado):
            self.motor._procesar(Tarea(self.motor.juegos["1"], "descomprimir"))
        self.assertEqual(self.motor.estado()["juegos"][0]["estado"], "si")

    def test_si_no_puede_estimar_guarda_el_resultado_y_reintenta(self):
        self.comprimir()
        juego = self.motor.juegos["1"]
        sin_lugar = OSError(28, "No hay espacio")
        with mock.patch.object(archivos, "estimar", side_effect=sin_lugar):
            self.motor._procesar(Tarea(juego, "descomprimir"))
        self.assertEqual(self.motor.estado()["juegos"][0]["estado"], "no")
        eventos = [fila["evento"] for fila in self.datos.actividad(2)]
        self.assertEqual(eventos, ["Descompresión terminada", "No se pudo estimar"])
        self.motor.analizar(juego)
        self.assertTrue(self.motor.estado()["juegos"][0]["conviene"])

    def test_cancelar_cuando_ya_termino_queda_como_terminada(self):
        real = self.motor.analizar

        def analizar(*argumentos):
            self.motor.cancelar("1")
            return real(*argumentos)

        with mock.patch.object(self.motor, "analizar", analizar):
            juego = self.comprimir()
        self.assertEqual(juego["estado"], "si")
        self.assertEqual(self.datos.actividad()[0]["evento"], "Compresión terminada")

    def test_la_pausa_sigue_en_el_proximo_juego(self):
        otro = replace(self.motor.juegos["1"], id="2")
        self.motor.juegos["2"] = otro
        self.motor.por_analizar = []
        self.motor.pedir("comprimir", ["1", "2"])
        pausas = []

        def procesar(tarea):
            if tarea.juego is not otro:
                self.motor.pausar()
            pausas.append((self.motor.pausa, tarea.pausada))

        with mock.patch.object(self.motor, "_procesar", procesar):
            self.motor._hilo.start()
            self.addCleanup(self.motor.terminar)
            with self.motor._aviso:
                listo = self.motor._aviso.wait_for(lambda: not self.motor.cola, 10)
        self.assertTrue(listo)
        self.assertEqual(pausas, [(True, True), (True, True)])
        self.assertFalse(self.motor.pausa)

    def test_cancelar_en_pausa_no_arranca_el_proximo(self):
        self.motor.juegos["2"] = replace(self.motor.juegos["1"], id="2")
        self.motor.por_analizar = []
        self.motor.pedir("comprimir", ["1", "2"])
        self.motor.pausar()
        hechos = []

        def comprimir(ruta):
            if ruta.endswith("datos.bin"):
                hechos.append(ruta)
            return True

        def esperar(condicion):
            with self.motor._aviso:
                self.assertTrue(self.motor._aviso.wait_for(condicion, 10))

        with mock.patch.object(windows, "comprimir", comprimir):
            self.motor._hilo.start()
            self.addCleanup(self.motor.terminar)
            self.motor.cancelar("1")
            # Con la cantidad puesta, el segundo juego ya está listo para empezar.
            esperar(lambda: len(self.motor.cola) == 1 and self.motor.cola[0].cantidad)
            self.assertTrue(self.motor.pausa)
            self.assertEqual(hechos, [])
            self.motor.pausar()
            esperar(lambda: not self.motor.cola)
        self.assertEqual(len(hechos), 1)

    def test_si_no_puede_anotar_sigue_con_la_cola(self):
        def fallar(*_):
            raise sqlite3.OperationalError("database or disk is full")

        self.motor.por_analizar = []
        self.motor.pedir("comprimir", ["1"])
        with mock.patch.object(self.datos, "guardar_juego", fallar), \
                mock.patch.object(self.datos, "anotar", fallar):
            self.motor._hilo.start()
            self.addCleanup(self.motor.terminar)
            with self.motor._aviso:
                listo = self.motor._aviso.wait_for(lambda: not self.motor.cola, 10)
        self.assertTrue(listo)
        self.assertTrue(self.motor._hilo.is_alive())


class PruebaEstimar(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.temporal = base.name
        ruta = os.path.join(base.name, "datos.bin")
        with open(ruta, "wb") as archivo:
            archivo.truncate(8 << 20)
        self.archivos = [archivos.Archivo(ruta, 8 << 20, 0, 8 << 20, False)]

    def test_saltea_una_muestra_que_falla(self):
        real = windows.comprimir
        intentos = []

        def fallar_la_primera(ruta):
            intentos.append(ruta)
            if len(intentos) == 1:
                raise PermissionError(13, "Acceso denegado")
            return real(ruta)

        with mock.patch.object(windows, "comprimir", fallar_la_primera):
            self.assertGreater(archivos.estimar(self.archivos, self.temporal), 50)

    def test_avisa_si_fallan_todas_las_muestras(self):
        fallar = mock.Mock(side_effect=OSError(28, "No hay espacio"))
        with mock.patch.object(windows, "comprimir", fallar), self.assertRaises(OSError):
            archivos.estimar(self.archivos, self.temporal)

    def test_avisa_si_no_puede_leer_ningun_archivo(self):
        perdido = replace(self.archivos[0], ruta=os.path.join(self.temporal, "no-existe.bin"))
        with self.assertRaises(OSError):
            archivos.estimar([perdido], self.temporal)


class PruebaWindows(unittest.TestCase):
    def test_encuentra_un_juego_abierto_desde_un_enlace(self):
        with tempfile.TemporaryDirectory() as base:
            real = os.path.join(os.path.realpath(base), "real")
            enlace = os.path.join(base, "enlace")
            os.mkdir(real)
            subprocess.run(
                ["cmd", "/c", "mklink", "/J", enlace, real], check=True, capture_output=True
            )
            self.addCleanup(lambda: os.path.lexists(enlace) and os.rmdir(enlace))
            programas = [os.path.join(real, "juego.exe")]
            with mock.patch.object(windows, "programas_abiertos", lambda: programas):
                self.assertTrue(windows.esta_abierto(enlace))

    def test_mira_el_disco_real_de_un_enlace(self):
        pedidos = []

        def anotar(raiz, *_):
            pedidos.append(raiz)
            return False

        with mock.patch.object(windows.os.path, "realpath", lambda _: r"X:\Juegos\Prueba"), \
                mock.patch.object(windows._k, "GetVolumeInformationW", anotar):
            windows.sistema_de_archivos(r"C:\enlace\Prueba")
        self.assertEqual(pedidos, ["X:\\"])

    def test_sin_la_lista_de_programas_no_dice_que_esta_cerrado(self):
        with mock.patch.object(windows._p, "EnumProcesses", lambda *_: False), \
                self.assertRaises(OSError):
            windows.programas_abiertos()

    def test_si_la_lista_se_llena_pide_una_mas_grande(self):
        real = windows._p.EnumProcesses
        tamanos = []

        def llenar_la_primera(lista, tamano, usado):
            tamanos.append(tamano)
            if len(tamanos) == 1:
                usado._obj.value = tamano
                return True
            return real(lista, tamano, usado)

        with mock.patch.object(windows._p, "EnumProcesses", llenar_la_primera):
            rutas = windows.programas_abiertos()
        self.assertEqual(tamanos[1], 2 * tamanos[0])
        self.assertIn(os.path.normcase(sys.executable), map(os.path.normcase, rutas))


class PruebaSteam(unittest.TestCase):
    def test_un_manifiesto_con_numeros_raros_no_rompe(self):
        # "²" cuenta como dígito para isdigit(), pero int() no lo puede leer.
        with tempfile.TemporaryDirectory() as base:
            manifiesto = os.path.join(base, "appmanifest_10.acf")
            with open(manifiesto, "w", encoding="utf-8") as archivo:
                archivo.write('"AppState"\n{\n\t"StateFlags"\t\t"²"\n}\n')
            juego = steam.Juego("10", "Juego", base, base, manifiesto)
            self.assertFalse(steam.se_actualiza(juego))
            self.assertIsNone(steam.tapa(base, "²"))


class PruebaServidor(unittest.TestCase):
    def test_sigue_abierto_al_volver_de_la_suspension(self):
        reloj = mock.Mock(ahora=0)
        reloj.monotonic = lambda: reloj.ahora

        def dormir(segundos):
            reloj.ahora += segundos if reloj.ahora else 3600

        reloj.sleep = dormir
        with mock.patch.object(servidor, "time", reloj):
            prueba = servidor.Servidor(mock.Mock(ocupado=False))
            self.addCleanup(prueba.server_close)
            with mock.patch.object(prueba, "shutdown") as cerrar:
                prueba.vigilar()
        cerrar.assert_called_once()
        self.assertGreaterEqual(reloj.ahora, 3600 + servidor.SIN_VENTANA)

    def test_en_pausa_y_sin_ventana_se_cierra(self):
        abierta = mock.Mock(**{"poll.return_value": None})
        cerrada = mock.Mock(**{"poll.return_value": 0})
        casos = (
            (False, None, True), (True, None, False), (True, cerrada, False), (True, abierta, True),
        )
        for pausa, ventana, sigue in casos:
            with self.subTest(pausa=pausa, ventana=ventana):
                prueba = servidor.Servidor(mock.Mock(ocupado=True, pausa=pausa))
                self.addCleanup(prueba.server_close)
                prueba.ventana = ventana
                prueba.sigue(0)

                def terminar(_, cola=prueba.motor):
                    cola.ocupado = False

                with mock.patch.object(servidor.time, "sleep", side_effect=terminar) as espera, \
                        mock.patch.object(prueba, "shutdown") as cerrar:
                    prueba.vigilar()
                cerrar.assert_called_once()
                self.assertEqual(espera.called, sigue)


class PruebaInicio(unittest.TestCase):
    def danar_base(self, carpeta):
        ruta = os.path.join(carpeta, "liviano.db")
        with open(ruta, "wb") as archivo:
            archivo.write(b"esto no es una base" * 100)
        return ruta

    def test_ofrece_una_base_nueva_si_esta_danada(self):
        with tempfile.TemporaryDirectory() as base:
            ruta = self.danar_base(base)
            with open(ruta, "rb") as archivo:
                danada = archivo.read()
            with mock.patch.object(windows, "preguntar", return_value=False):
                self.assertIsNone(inicio.abrir_datos(ruta, True))
            self.assertEqual(os.listdir(base), ["liviano.db"])
            with mock.patch.object(windows, "preguntar", return_value=True):
                datos = inicio.abrir_datos(ruta, True)
            self.assertEqual(datos.actividad(), [])
            datos.cerrar()
            (copia,) = set(os.listdir(base)) - {"liviano.db"}
            with open(os.path.join(base, copia), "rb") as archivo:
                self.assertEqual(archivo.read(), danada)

    def test_sin_ventana_no_pregunta_por_la_base_danada(self):
        with tempfile.TemporaryDirectory() as base, \
                mock.patch.object(windows, "preguntar") as preguntar:
            with self.assertRaises(BaseDanada):
                inicio.abrir_datos(self.danar_base(base), False)
        preguntar.assert_not_called()

    def test_una_base_ocupada_no_se_toma_por_danada(self):
        with tempfile.TemporaryDirectory() as base:
            ruta = os.path.join(base, "liviano.db")
            otro = sqlite3.connect(ruta)
            self.addCleanup(otro.close)
            otro.execute("BEGIN EXCLUSIVE")
            conectar = sqlite3.connect
            with mock.patch.object(
                sqlite3, "connect", lambda *a, **k: conectar(*a, timeout=0, **k)
            ), mock.patch.object(windows, "preguntar") as preguntar, \
                    self.assertRaises(sqlite3.OperationalError):
                inicio.abrir_datos(ruta, True)
            otro.close()
        preguntar.assert_not_called()

    def test_detecta_una_base_danada_por_dentro(self):
        with tempfile.TemporaryDirectory() as base:
            ruta = os.path.join(base, "liviano.db")
            datos = Datos(ruta)
            for numero in range(100):
                datos.anotar("Prueba", f"{numero} " * 200)
            datos.cerrar()
            with open(ruta, "r+b") as archivo:
                archivo.seek(os.path.getsize(ruta) // 2 // 4096 * 4096)
                archivo.write(b"\xff" * 4096)
            with self.assertRaises(BaseDanada):
                Datos(ruta)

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

    def test_encuentra_el_que_ya_esta_abierto_aunque_haya_un_proxy(self):
        abierto = servidor.Servidor(mock.Mock(ocupado=False))
        self.addCleanup(abierto.server_close)
        abierto.timeout = 5
        threading.Thread(target=abierto.handle_request, daemon=True).start()
        # Nadie atiende en el puerto 9: si el pedido va por el proxy, falla.
        proxy = {"http_proxy": "http://127.0.0.1:9", "no_proxy": ""}
        with tempfile.TemporaryDirectory() as base, mock.patch.dict(os.environ, proxy):
            marca = os.path.join(base, "abierto.txt")
            with open(marca, "w", encoding="utf-8") as archivo:
                archivo.write(abierto.direccion)
            self.assertEqual(inicio.ya_abierto(marca), abierto.direccion)

    def test_al_cerrar_no_borra_la_marca_de_otro(self):
        with tempfile.TemporaryDirectory() as base:
            marca = os.path.join(base, "abierto.txt")

            def atender(servidor):
                servidor.server_close()
                with open(marca, "w", encoding="utf-8") as archivo:
                    archivo.write("http://127.0.0.1:1/?clave=otra")

            argumentos = ["liviano", "--sin-steam", "--sin-ventana", "--datos", base]
            with mock.patch.object(sys, "argv", argumentos), \
                    mock.patch.object(inicio, "atender", atender):
                inicio.principal()
            self.assertTrue(os.path.exists(marca))

    def test_si_un_navegador_no_abre_prueba_con_el_siguiente(self):
        bloqueado = PermissionError(13, "Acceso denegado")
        ventana = mock.Mock()
        with mock.patch.object(inicio, "NAVEGADORES", (sys.executable, sys.executable)), \
                mock.patch.object(inicio.webbrowser, "open") as comun, \
                mock.patch.object(inicio.subprocess, "Popen") as abrir:
            abrir.side_effect = [bloqueado, ventana]
            self.assertIs(inicio.abrir_ventana("direccion", "perfil", "oscuro"), ventana)
            comun.assert_not_called()
            abrir.side_effect = bloqueado
            self.assertIsNone(inicio.abrir_ventana("direccion", "perfil", "oscuro"))
            comun.assert_called_once_with("direccion")

    def test_al_volver_a_abrir_respeta_el_tema(self):
        with tempfile.TemporaryDirectory() as base:
            datos = Datos(os.path.join(base, "liviano.db"))
            datos.ajustar("tema", "claro")
            datos.cerrar()
            with mock.patch.object(sys, "argv", ["liviano", "--datos", base]), \
                    mock.patch.object(inicio, "ya_abierto", lambda _: "http://127.0.0.1/"), \
                    mock.patch.object(inicio, "abrir_ventana") as abrir:
                inicio.principal()
        self.assertEqual(abrir.call_args.args[2], "claro")

    def test_sin_ventana_no_abre_la_del_que_ya_esta_abierto(self):
        with tempfile.TemporaryDirectory() as base:
            argumentos = ["liviano", "--sin-ventana", "--datos", base]
            with mock.patch.object(sys, "argv", argumentos), \
                    mock.patch.object(inicio, "ya_abierto", lambda _: "http://127.0.0.1/"), \
                    mock.patch.object(inicio, "abrir_ventana") as abrir:
                inicio.principal()
        abrir.assert_not_called()

    def test_la_actividad_no_crece_para_siempre(self):
        with tempfile.TemporaryDirectory() as base, \
                mock.patch("liviano.datos.GUARDADOS", 5):
            datos = Datos(os.path.join(base, "liviano.db"))
            for numero in range(12):
                datos.anotar("Prueba", str(numero))
            detalles = [fila["detalle"] for fila in datos.actividad()]
            datos.cerrar()
        self.assertEqual(detalles, ["11", "10", "9", "8", "7"])

    def test_muestra_el_error_si_no_puede_abrir(self):
        for extra, carteles in (([], 1), (["--sin-ventana"], 0)):
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as base, \
                    mock.patch.object(sys, "argv", ["liviano", "--datos", base, *extra]), \
                    mock.patch.object(sys, "stderr", io.StringIO()), \
                    mock.patch.object(inicio, "Datos", side_effect=sqlite3.DatabaseError("dañada")), \
                    mock.patch.object(windows, "mostrar_error") as mostrar, \
                    self.assertRaises(SystemExit):
                inicio.abrir()
            self.assertEqual(mostrar.call_count, carteles)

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
