import contextlib
import os
import shutil
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

from . import archivos, steam, windows

CONVIENE = 10
HILOS = 4
MARGEN = 1 << 30
CONTROL = 5


class NoSePuede(Exception):
    pass


@dataclass
class Tarea:
    juego: steam.Juego
    tipo: str
    total: int = 0
    hecho: int = 0
    cantidad: int = 0
    terminados: int = 0
    cancelada: bool = False
    pausada: bool = False
    errores: list = field(default_factory=list)

    @property
    def recorrida(self):
        return self.terminados == self.cantidad


def tamano(cantidad):
    if cantidad < 1 << 30:
        return f"{cantidad / (1 << 20):.0f} MB"
    return f"{cantidad / (1 << 30):.1f} GB".replace(".", ",")


class Motor:
    def __init__(self, datos, temporal, carpeta_steam=None, extras=()):
        self.datos = datos
        self.temporal = temporal
        self.steam = carpeta_steam
        self.extras = list(extras)
        self.juegos = {}
        self.sin_ntfs = set()
        self.rutas = []
        self.cola = []
        self.por_analizar = []
        self.analizando = None
        self.pausa = False
        self.version = 0
        self._aviso = threading.Condition(threading.RLock())
        self._fin = False
        self._hilo = threading.Thread(target=self._trabajar, daemon=True)

    def empezar(self):
        self.buscar()
        self._hilo.start()

    def terminar(self):
        with self._aviso:
            self._fin = True
            self.pausa = False
            for tarea in self.cola:
                tarea.cancelada = True
            self._aviso.notify_all()
        if self._hilo.is_alive():
            self._hilo.join()

    @property
    def ocupado(self):
        with self._aviso:
            return bool(self.cola)

    def _cambio(self):
        with self._aviso:
            self.version += 1
            self._aviso.notify_all()

    def _clave(self, juego):
        return os.path.normcase(juego.carpeta)

    def buscar(self):
        rutas = steam.bibliotecas(self.steam) + self.extras
        hallados = {juego.id: juego for juego in steam.juegos(rutas)}
        # Si Windows no dice el formato, no se descarta: se vuelve a mirar antes de comprimir.
        sin_ntfs = {
            juego.id for juego in hallados.values()
            if windows.sistema_de_archivos(juego.carpeta) not in ("NTFS", "")
        }
        with self._aviso:
            self.rutas = rutas
            self.sin_ntfs = sin_ntfs
            # Un juego en la cola puede faltar si se desinstaló: la ventana todavía lo muestra.
            self.juegos = {t.juego.id: t.juego for t in self.cola} | hallados
            self.por_analizar = list(self.juegos)
            self._cambio()

    def pedir(self, tipo, ids):
        with self._aviso:
            ocupados = {tarea.juego.id for tarea in self.cola}
            nuevas = [
                Tarea(self.juegos[codigo], tipo)
                for codigo in dict.fromkeys(ids)
                if codigo in self.juegos and codigo not in ocupados
            ]
            self.cola.extend(nuevas)
            self._cambio()
            return len(nuevas)

    def pausar(self):
        with self._aviso:
            self.pausa = bool(self.cola) and not self.pausa
            if self.pausa:
                self.cola[0].pausada = True
            self._cambio()

    def cancelar(self, codigo):
        with self._aviso:
            for posicion, tarea in enumerate(self.cola):
                if tarea.juego.id != codigo:
                    continue
                if posicion:
                    self.cola.pop(posicion)
                else:
                    # La pausa sigue: cancelar un juego no tiene que arrancar el próximo.
                    tarea.cancelada = True
                break
            self._cambio()

    def vaciar(self):
        with self._aviso:
            del self.cola[1:]
            self._cambio()

    def _siguiente(self):
        with self._aviso:
            while not (self._fin or self.cola or self.por_analizar):
                self._aviso.wait()
            if self._fin:
                return None, None
            if self.cola:
                return self.cola[0], self.cola[0].juego
            self.analizando = self.juegos[self.por_analizar.pop(0)]
            self._cambio()
            return None, self.analizando

    def _anotar(self, evento, detalle, error=False):
        # Con el disco lleno no se puede anotar, pero el hilo tiene que seguir con la cola.
        with contextlib.suppress(sqlite3.Error):
            self.datos.anotar(evento, detalle, error)

    def _trabajar(self):
        while True:
            tarea, juego = self._siguiente()
            if not juego:
                return
            try:
                if tarea:
                    self._procesar(tarea)
                else:
                    self.analizar(juego)
            except NoSePuede as motivo:
                self._anotar("No se pudo", f"{juego.nombre}: {motivo}", True)
            except Exception as error:
                self._anotar("Error", f"{juego.nombre}: {error}", True)
            with self._aviso:
                if tarea:
                    self.cola.remove(tarea)
                    # Si se pausó cuando este juego ya terminaba, la pausa vale para el próximo.
                    self.pausa = self.pausa and bool(self.cola)
                    if self.pausa:
                        self.cola[0].pausada = True
                else:
                    self.analizando = None
                    if not self.por_analizar:
                        self._anotar("Análisis terminado", f"{len(self.juegos)} juegos")
                self._cambio()

    def analizar(self, juego, comprimido=None):
        clave = self._clave(juego)
        previo = self.datos.juego(clave)
        resumen = archivos.revisar(juego.carpeta, self.datos.omitidos(clave))
        firma = resumen.firma
        if previo and previo["firma"] == firma:
            porcentaje = previo["porcentaje"]
        else:
            try:
                porcentaje = archivos.estimar(resumen.pendientes, self.temporal)
            except OSError as error:
                if not previo:
                    raise
                # El tamaño nuevo se guarda igual. Sin firma, el próximo análisis vuelve a estimar.
                porcentaje, firma = previo["porcentaje"], ""
                self._anotar("No se pudo estimar", f"{juego.nombre}: {error}", True)
        if comprimido is None:
            # Si se reinstaló, puede no quedar ningún archivo comprimido.
            quedan = bool(resumen.comprimidos or not resumen.pendientes)
            comprimido = bool(previo and previo["comprimido"] and quedan)
        self.datos.guardar_juego(clave, resumen, porcentaje, firma, comprimido)
        return resumen

    def _en_uso(self, juego):
        if windows.esta_abierto(juego.carpeta):
            return "está abierto. Cerralo y probá de nuevo."
        if steam.se_actualiza(juego):
            return "Steam lo está actualizando. Esperá a que termine."
        return ""

    def _revisar_permiso(self, juego):
        motivo = self._en_uso(juego)
        if motivo:
            raise NoSePuede(motivo)
        if windows.sistema_de_archivos(juego.carpeta) != "NTFS":
            raise NoSePuede("el disco no usa NTFS.")

    def _procesar(self, tarea):
        juego = tarea.juego
        self._revisar_permiso(juego)
        antes = archivos.revisar(juego.carpeta, self.datos.omitidos(self._clave(juego)))
        libre = shutil.disk_usage(juego.carpeta).free
        if tarea.tipo == "comprimir":
            lista = antes.pendientes
            crece = 0
        else:
            lista = antes.comprimidos
            crece = antes.total - antes.disco + MARGEN
        # Hasta terminar un archivo, Windows guarda a la vez la versión vieja y la nueva.
        copias = sorted((a.disco for a in lista), reverse=True)
        necesario = crece + sum(copias[:1])
        if lista and libre < necesario:
            raise NoSePuede(f"hacen falta {tamano(necesario)} libres y hay {tamano(libre)}.")
        # Con poco lugar va de a un archivo, para no llenar el disco con varias copias.
        hilos = HILOS if libre >= crece + sum(copias[:HILOS]) else 1
        tarea.total = sum(a.tamano for a in lista)
        tarea.cantidad = len(lista)
        self._cambio()

        inicio = time.monotonic()
        detenido = self._recorrer(tarea, sorted(lista, key=lambda a: -a.tamano), hilos)
        duracion = time.monotonic() - inicio

        if tarea.recorrida and not tarea.errores:
            comprimido = tarea.tipo == "comprimir"
        elif tarea.tipo == "descomprimir" and tarea.terminados > len(tarea.errores):
            comprimido = False
        else:
            # Queda como estaba: si ya figuraba comprimido, lo que falta sigue en Actualizaciones.
            comprimido = None
        despues = self.analizar(juego, comprimido)
        # Con pausas, la duración no sirve para calcular la velocidad.
        if comprimido and not tarea.pausada and tarea.total > 200 << 20:
            self.datos.ajustar("velocidad", round(tarea.total / duracion))
        self._contar(tarea, antes, despues, detenido)

    def _recorrer(self, tarea, lista, hilos):
        omitidos = []
        detenido = ""
        # El primer control es al empezar: revisar los archivos puede haber tardado bastante.
        control = float("-inf")
        candado = threading.Lock()

        def controlar():
            nonlocal detenido, control
            # Los demás hilos esperan el resultado: si no, seguirían con el juego recién abierto.
            with candado:
                if detenido or time.monotonic() - control <= CONTROL:
                    return
                try:
                    detenido = self._en_uso(tarea.juego)
                except OSError as error:
                    detenido = f"no se pudo revisar si está abierto ({error.strerror})."
                control = time.monotonic()

        def hacer(archivo):
            with self._aviso:
                while self.pausa and not tarea.cancelada:
                    self._aviso.wait()
                if tarea.cancelada:
                    return
            controlar()
            if detenido:
                return
            try:
                # Se pide por archivo: así, en pausa, la PC se puede suspender.
                with windows.despierta():
                    if tarea.tipo == "descomprimir":
                        windows.descomprimir(archivo.ruta)
                    elif not windows.comprimir(archivo.ruta):
                        omitidos.append(archivo)
            except OSError as error:
                tarea.errores.append(error)
            with self._aviso:
                tarea.hecho += archivo.tamano
                tarea.terminados += 1

        with ThreadPoolExecutor(hilos) as grupo:
            for futuro in as_completed([grupo.submit(hacer, archivo) for archivo in lista]):
                futuro.result()
        if omitidos:
            self.datos.omitir(self._clave(tarea.juego), omitidos)
        return detenido

    def _contar(self, tarea, antes, despues, detenido):
        nombre = tarea.juego.nombre
        cambio = f"{nombre}: de {tamano(antes.disco)} a {tamano(despues.disco)}"
        accion = "Compresión" if tarea.tipo == "comprimir" else "Descompresión"
        if tarea.errores:
            self.datos.anotar(
                "Archivos sin procesar",
                f"{nombre}: {len(tarea.errores)}. Primer motivo: {tarea.errores[0].strerror}",
                True,
            )
        # Si se canceló cuando ya no quedaban archivos, la tarea terminó igual.
        if tarea.recorrida:
            self.datos.anotar(f"{accion} terminada", cambio)
        elif tarea.cancelada:
            self.datos.anotar(f"{accion} cancelada", cambio)
        else:
            self.datos.anotar(f"{accion} detenida", f"{cambio}. Motivo: {detenido}", True)

    def _ver_juego(self, juego, datos):
        apto = juego.id not in self.sin_ntfs
        base = {
            "id": juego.id,
            "nombre": juego.nombre,
            "disco": os.path.splitdrive(juego.carpeta)[0].upper(),
            "biblioteca": juego.biblioteca,
            "apto": apto,
        }
        if not datos:
            return base | {
                "tamano": 0, "ahorrado": 0, "potencial": 0, "nuevo": 0,
                "pendiente": 0, "archivos": 0, "estado": "sin", "conviene": False,
            }
        ahorrado = datos["total"] - datos["disco"]
        potencial = datos["pendiente"] * datos["porcentaje"] / 100 if apto else 0
        estado = "si" if datos["comprimido"] else "parte" if ahorrado else "no"
        return base | {
            "tamano": datos["total"],
            "ahorrado": ahorrado,
            "potencial": potencial,
            "nuevo": datos["pendiente"] if estado == "si" else 0,
            "pendiente": datos["pendiente"],
            "archivos": datos["archivos"],
            "estado": estado,
            "conviene": estado != "si" and potencial * 100 >= datos["total"] * CONVIENE > 0,
        }

    def _discos(self):
        vistos = {}
        for ruta in self.rutas:
            letra = os.path.splitdrive(ruta)[0].upper()
            if letra in vistos:
                continue
            try:
                uso = shutil.disk_usage(letra + "\\")
            except OSError:
                continue
            vistos[letra] = {"disco": letra, "total": uso.total, "libre": uso.free}
        return list(vistos.values())

    def progreso(self):
        with self._aviso:
            return {
                "version": self.version,
                "pausa": self.pausa,
                "cola": [
                    {
                        "id": t.juego.id, "tipo": t.tipo, "total": t.total, "hecho": t.hecho,
                        "cantidad": t.cantidad, "terminados": t.terminados,
                        "cancelada": t.cancelada,
                    }
                    for t in self.cola
                ],
            }

    def estado(self):
        with self._aviso:
            juegos = list(self.juegos.values())
            progreso = self.progreso()
            faltan = len(self.por_analizar) + bool(self.analizando)
            analisis = {
                "nombre": self.analizando.nombre if self.analizando else "",
                # Si se busca de nuevo durante un análisis, ese juego cuenta dos veces.
                "hechos": max(0, len(juegos) - faltan),
                "total": len(juegos),
                "activo": bool(self.analizando or self.por_analizar),
            }
        guardados = self.datos.juegos()
        return progreso | {
            "juegos": [self._ver_juego(j, guardados.get(self._clave(j))) for j in juegos],
            "analisis": analisis,
            "discos": self._discos(),
            "bibliotecas": self.rutas,
            "actividad": self.datos.actividad(),
            "velocidad": int(self.datos.ajuste("velocidad", 50_000_000)),
            "tema": self.datos.ajuste("tema", "oscuro"),
        }
