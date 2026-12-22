import contextlib
import ctypes
import os
from ctypes import wintypes

LZX = 1
MINIMO = 4096
DISPERSO = 0x200
ENLACE = 0x400
EXCLUIDOS = ENLACE | 0x800 | 0x4000

_FIJAR = 0x9030C
_QUITAR = 0x90314
_NO_CONVIENE = 344
_SIN_COMPRIMIR = 342
_LEER = 0x80000000
_COMPARTIR = 0x1 | 0x4
_ABRIR = 3
_INVALIDO = ctypes.c_void_p(-1).value
_ICONO_DE_ERROR = 0x10
_ICONO_DE_AVISO = 0x30
_SI_O_NO = 0x4
_SI = 6
_HASTA_AVISAR = 0x80000000
_DESPIERTA = 0x1

_k = ctypes.WinDLL("kernel32", use_last_error=True)
_p = ctypes.WinDLL("psapi", use_last_error=True)
_u = ctypes.WinDLL("user32", use_last_error=True)

_k.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
_k.CreateFileW.restype = wintypes.HANDLE
_k.DeviceIoControl.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
    wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
]
_k.DeviceIoControl.restype = wintypes.BOOL
_k.CloseHandle.argtypes = [wintypes.HANDLE]
_k.GetCompressedFileSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
_k.GetCompressedFileSizeW.restype = wintypes.DWORD
_k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k.OpenProcess.restype = wintypes.HANDLE
_k.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
]
_k.GetVolumeInformationW.argtypes = [
    wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD, wintypes.LPVOID,
    wintypes.LPVOID, wintypes.LPVOID, wintypes.LPWSTR, wintypes.DWORD,
]
_p.EnumProcesses.argtypes = [
    ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
]
_p.EnumProcesses.restype = wintypes.BOOL
_k.SetThreadExecutionState.argtypes = [wintypes.DWORD]
_k.SetThreadExecutionState.restype = wintypes.DWORD
_u.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]


class _Formato(ctypes.Structure):
    _fields_ = [
        ("version", wintypes.ULONG),
        ("proveedor", wintypes.ULONG),
        ("version_archivo", wintypes.ULONG),
        ("algoritmo", wintypes.ULONG),
        ("opciones", wintypes.ULONG),
    ]


def mostrar_error(texto):
    _u.MessageBoxW(None, texto, "Liviano", _ICONO_DE_ERROR)


def preguntar(texto):
    return _u.MessageBoxW(None, texto, "Liviano", _SI_O_NO | _ICONO_DE_AVISO) == _SI


@contextlib.contextmanager
def despierta():
    """Evita que la PC se suspenda sola. Vale para el hilo que lo usa."""
    _k.SetThreadExecutionState(_HASTA_AVISAR | _DESPIERTA)
    try:
        yield
    finally:
        _k.SetThreadExecutionState(_HASTA_AVISAR)


def larga(ruta):
    ruta = os.path.abspath(ruta)
    return ruta if ruta.startswith("\\\\") else "\\\\?\\" + ruta


def _controlar(ruta, codigo, entrada=None):
    archivo = _k.CreateFileW(larga(ruta), _LEER, _COMPARTIR, None, _ABRIR, 0, None)
    if archivo == _INVALIDO:
        return ctypes.get_last_error()
    try:
        puntero = ctypes.byref(entrada) if entrada is not None else None
        tamano = ctypes.sizeof(entrada) if entrada is not None else 0
        usado = wintypes.DWORD()
        bien = _k.DeviceIoControl(
            archivo, codigo, puntero, tamano, None, 0, ctypes.byref(usado), None
        )
        return 0 if bien else ctypes.get_last_error()
    finally:
        _k.CloseHandle(archivo)


def comprimir(ruta):
    error = _controlar(ruta, _FIJAR, _Formato(1, 2, 1, LZX, 0))
    if error == _NO_CONVIENE:
        return False
    if error:
        raise ctypes.WinError(error)
    return True


def descomprimir(ruta):
    error = _controlar(ruta, _QUITAR)
    if error and error != _SIN_COMPRIMIR:
        raise ctypes.WinError(error)


def en_disco(ruta):
    alto = wintypes.DWORD()
    ctypes.set_last_error(0)
    bajo = _k.GetCompressedFileSizeW(larga(ruta), ctypes.byref(alto))
    if bajo == 0xFFFFFFFF and ctypes.get_last_error():
        raise ctypes.WinError(ctypes.get_last_error())
    return (alto.value << 32) + bajo


def sistema_de_archivos(ruta):
    nombre = ctypes.create_unicode_buffer(32)
    # La biblioteca puede ser un enlace a otro disco: importa dónde están los archivos.
    raiz = os.path.splitdrive(os.path.realpath(ruta))[0] + "\\"
    if not _k.GetVolumeInformationW(raiz, None, 0, None, None, None, nombre, 32):
        return ""
    return nombre.value


def programas_abiertos():
    cantidad = 8192
    while True:
        lista = (wintypes.DWORD * cantidad)()
        usado = wintypes.DWORD()
        # Sin la lista no se sabe si el juego está abierto: mejor frenar que comprimirlo igual.
        if not _p.EnumProcesses(lista, ctypes.sizeof(lista), ctypes.byref(usado)):
            raise ctypes.WinError(ctypes.get_last_error())
        # Si la llenó entera, puede haber quedado afuera algún programa.
        if usado.value < ctypes.sizeof(lista):
            break
        cantidad *= 2
    rutas = []
    for pid in lista[: usado.value // ctypes.sizeof(wintypes.DWORD)]:
        proceso = _k.OpenProcess(0x1000, False, pid)
        if not proceso:
            continue
        try:
            texto = ctypes.create_unicode_buffer(32768)
            largo = wintypes.DWORD(32768)
            if _k.QueryFullProcessImageNameW(proceso, 0, texto, ctypes.byref(largo)):
                rutas.append(texto.value)
        finally:
            _k.CloseHandle(proceso)
    return rutas


def esta_abierto(carpeta):
    # Windows informa la ruta real del programa, aunque la biblioteca sea un enlace.
    base = os.path.realpath(carpeta).casefold() + "\\"
    return any(ruta.casefold().startswith(base) for ruta in programas_abiertos())
