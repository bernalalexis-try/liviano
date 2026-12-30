import sqlite3
import threading
import time

ESQUEMA = """
CREATE TABLE IF NOT EXISTS juegos (
    clave TEXT PRIMARY KEY,
    total INTEGER NOT NULL,
    disco INTEGER NOT NULL,
    pendiente INTEGER NOT NULL,
    archivos INTEGER NOT NULL,
    porcentaje REAL NOT NULL,
    firma TEXT NOT NULL,
    comprimido INTEGER NOT NULL DEFAULT 0,
    cuando REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS omitidos (
    clave TEXT NOT NULL,
    ruta TEXT NOT NULL,
    tamano INTEGER NOT NULL,
    modificado INTEGER NOT NULL,
    PRIMARY KEY (clave, ruta)
);
CREATE TABLE IF NOT EXISTS actividad (
    id INTEGER PRIMARY KEY,
    cuando REAL NOT NULL,
    evento TEXT NOT NULL,
    detalle TEXT NOT NULL,
    error INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ajustes (
    nombre TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
"""


DANADA = {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}
GUARDADOS = 1000


class BaseDanada(Exception):
    pass


class Datos:
    def __init__(self, ruta):
        self._candado = threading.Lock()
        self._db = sqlite3.connect(ruta, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        try:
            self._preparar()
        except Exception:
            # Si queda abierta, Windows no deja mover el archivo.
            self._db.close()
            raise

    def _preparar(self):
        try:
            self._db.executescript(ESQUEMA)
            revision = self._db.execute("PRAGMA quick_check(1)").fetchone()[0]
        except sqlite3.DatabaseError as error:
            # El motivo general está en los primeros 8 bits del código.
            if error.sqlite_errorcode & 0xFF in DANADA:
                raise BaseDanada(str(error)) from error
            raise
        if revision != "ok":
            raise BaseDanada(revision)

    def _hacer(self, consulta, valores=()):
        with self._candado, self._db:
            return self._db.execute(consulta, valores).fetchall()

    def cerrar(self):
        with self._candado:
            self._db.close()

    def juego(self, clave):
        filas = self._hacer("SELECT * FROM juegos WHERE clave = ?", (clave,))
        return dict(filas[0]) if filas else None

    def juegos(self):
        return {fila["clave"]: dict(fila) for fila in self._hacer("SELECT * FROM juegos")}

    def guardar_juego(self, clave, resumen, porcentaje, firma, comprimido):
        self._hacer(
            "INSERT OR REPLACE INTO juegos VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clave, resumen.total, resumen.disco, resumen.pendiente, resumen.cantidad,
                porcentaje, firma, int(comprimido), time.time(),
            ),
        )

    def omitidos(self, clave):
        filas = self._hacer(
            "SELECT ruta, tamano, modificado FROM omitidos WHERE clave = ?", (clave,)
        )
        return {fila["ruta"]: (fila["tamano"], fila["modificado"]) for fila in filas}

    def omitir(self, clave, archivos):
        with self._candado, self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO omitidos VALUES (?, ?, ?, ?)",
                [(clave, a.ruta, a.tamano, a.modificado) for a in archivos],
            )

    def anotar(self, evento, detalle, error=False):
        with self._candado, self._db:
            nuevo = self._db.execute(
                "INSERT INTO actividad (cuando, evento, detalle, error) VALUES (?, ?, ?, ?)",
                (time.time(), evento, detalle, int(error)),
            ).lastrowid
            # Solo se muestran las últimas: sin esto, la base crece para siempre.
            self._db.execute("DELETE FROM actividad WHERE id <= ?", (nuevo - GUARDADOS,))

    def actividad(self, cantidad=100):
        filas = self._hacer("SELECT * FROM actividad ORDER BY id DESC LIMIT ?", (cantidad,))
        return [dict(fila) for fila in filas]

    def borrar_actividad(self):
        self._hacer("DELETE FROM actividad")

    def ajuste(self, nombre, defecto):
        filas = self._hacer("SELECT valor FROM ajustes WHERE nombre = ?", (nombre,))
        return filas[0]["valor"] if filas else defecto

    def ajustar(self, nombre, valor):
        self._hacer("INSERT OR REPLACE INTO ajustes VALUES (?, ?)", (nombre, str(valor)))
