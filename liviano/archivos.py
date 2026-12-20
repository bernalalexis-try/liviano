import bisect
import os
import random
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from itertools import accumulate

from . import windows

BLOQUE = 1 << 20
MUESTRAS = 64


@dataclass(frozen=True)
class Archivo:
    ruta: str
    tamano: int
    modificado: int
    disco: int
    excluido: bool

    @property
    def comprimido(self):
        return self.disco < self.tamano


@dataclass
class Resumen:
    total: int = 0
    disco: int = 0
    cantidad: int = 0
    comprimidos: list = field(default_factory=list)
    pendientes: list = field(default_factory=list)

    @property
    def pendiente(self):
        return sum(a.tamano for a in self.pendientes)

    @property
    def firma(self):
        return f"{len(self.pendientes)}:{self.pendiente}"


def _entradas(carpeta):
    pila = [windows.larga(carpeta)]
    while pila:
        try:
            with os.scandir(pila.pop()) as lista:
                for entrada in lista:
                    try:
                        datos = entrada.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if datos.st_file_attributes & windows.ENLACE:
                        continue
                    if entrada.is_dir(follow_symlinks=False):
                        pila.append(entrada.path)
                    else:
                        yield entrada.path, datos
        except OSError:
            continue


def _medir(par):
    ruta, datos = par
    disco = datos.st_size
    excluido = disco <= windows.MINIMO or bool(datos.st_file_attributes & windows.EXCLUIDOS)
    disperso = datos.st_file_attributes & windows.DISPERSO
    if not excluido and not disperso:
        try:
            disco = min(disco, windows.en_disco(ruta))
        except OSError:
            pass
    return Archivo(ruta, datos.st_size, datos.st_mtime_ns, disco, excluido)


def revisar(carpeta, omitidos=None):
    omitidos = omitidos or {}
    resumen = Resumen()
    with ThreadPoolExecutor(4) as grupo:
        for archivo in grupo.map(_medir, _entradas(carpeta)):
            resumen.total += archivo.tamano
            resumen.disco += archivo.disco
            resumen.cantidad += 1
            if archivo.comprimido:
                resumen.comprimidos.append(archivo)
            elif archivo.excluido:
                continue
            elif omitidos.get(archivo.ruta) != (archivo.tamano, archivo.modificado):
                resumen.pendientes.append(archivo)
    return resumen


def estimar(archivos, temporal):
    if not archivos:
        return 0.0
    limites = list(accumulate(a.tamano for a in archivos))
    azar = random.Random(1)
    original = final = 0
    vistos = set()
    fallo = None
    with tempfile.TemporaryDirectory(dir=temporal, ignore_cleanup_errors=True) as carpeta:
        for numero in range(MUESTRAS):
            punto = azar.randrange(limites[-1])
            indice = bisect.bisect_right(limites, punto)
            inicio = limites[indice - 1] if indice else 0
            lugar = (punto - inicio) // BLOQUE * BLOQUE
            if (indice, lugar) in vistos:
                continue
            vistos.add((indice, lugar))
            try:
                with open(archivos[indice].ruta, "rb") as origen:
                    origen.seek(lugar)
                    datos = origen.read(BLOQUE)
            except OSError as error:
                fallo = error
                continue
            muestra = os.path.join(carpeta, str(numero))
            ocupa = len(datos)
            try:
                with open(muestra, "wb") as destino:
                    destino.write(datos)
                if len(datos) > windows.MINIMO:
                    windows.comprimir(muestra)
                    ocupa = windows.en_disco(muestra)
            except OSError as error:
                # Otro programa, como un antivirus, puede trabar una muestra: sirven las demás.
                fallo = error
                continue
            final += ocupa
            original += len(datos)
    if fallo and not original:
        raise fallo
    return max(0.0, 100 * (1 - final / original)) if original else 0.0
