import glob
import os
import re
import winreg
from dataclasses import dataclass

SIN_JUEGO = {"228980"}
ACTUALIZANDO = 0x100 | 0x200 | 0x400
TAPAS = ("library_600x900*.jpg", "library_capsule*.jpg", "header*.jpg", "library_header*.jpg")


@dataclass(frozen=True)
class Juego:
    id: str
    nombre: str
    carpeta: str
    biblioteca: str
    manifiesto: str


def carpeta_de_steam():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as clave:
            return os.path.realpath(winreg.QueryValueEx(clave, "SteamPath")[0])
    except OSError:
        return None


def _leer(ruta):
    with open(ruta, encoding="utf-8", errors="replace") as archivo:
        return archivo.read()


def _limpiar(texto):
    return re.sub(r"\\(.)", r"\1", texto)


def _valor(texto, nombre):
    hallado = re.search(rf'"{nombre}"\s+"((?:[^"\\]|\\.)*)"', texto, re.IGNORECASE)
    return _limpiar(hallado.group(1)) if hallado else ""


def bibliotecas(steam):
    if not steam:
        return []
    rutas = [steam]
    try:
        texto = _leer(os.path.join(steam, "steamapps", "libraryfolders.vdf"))
    except OSError:
        texto = ""
    for ruta in re.findall(r'"path"\s+"((?:[^"\\]|\\.)*)"', texto):
        rutas.append(os.path.normpath(_limpiar(ruta)))
    unicas = {}
    for ruta in rutas:
        unicas.setdefault(ruta.casefold(), ruta)
    return list(unicas.values())


def juegos(rutas):
    encontrados = []
    for biblioteca in rutas:
        patron = os.path.join(glob.escape(biblioteca), "steamapps", "appmanifest_*.acf")
        for manifiesto in glob.glob(patron):
            try:
                texto = _leer(manifiesto)
            except OSError:
                continue
            codigo = _valor(texto, "appid")
            instalado = _valor(texto, "installdir")
            if not codigo.isdecimal() or codigo in SIN_JUEGO:
                continue
            if not instalado or instalado in (".", "..") or re.search(r"[\\/:]", instalado):
                continue
            carpeta = os.path.join(biblioteca, "steamapps", "common", instalado)
            if os.path.isdir(carpeta):
                nombre = _valor(texto, "name") or instalado
                encontrados.append(Juego(codigo, nombre, carpeta, biblioteca, manifiesto))
    return encontrados


def se_actualiza(juego):
    try:
        estado = _valor(_leer(juego.manifiesto), "StateFlags")
    except OSError:
        return False
    return estado.isdecimal() and bool(int(estado) & ACTUALIZANDO)


def tapa(steam, codigo):
    if not steam or not codigo.isdecimal():
        return None
    base = glob.escape(os.path.join(steam, "appcache", "librarycache", codigo))
    for nombre in TAPAS:
        hallados = glob.glob(os.path.join(base, "**", nombre), recursive=True)
        if hallados:
            return hallados[0]
    return None
