# Liviano

Recuperá espacio en el disco sin borrar juegos.

![Biblioteca de Liviano con el ahorro estimado de cada juego](capturas/biblioteca.png)

## Cómo se usa

1. Instalá [Python 3.12](https://www.python.org/downloads/) o más nuevo. Funciona en Windows 10 y 11.
2. Descargá el proyecto desde **Code → Download ZIP** y descomprimilo.
3. Abrí `Abrir Liviano.bat`. Tus juegos de Steam aparecen solos.
4. Elegí un juego y tocá **Comprimir**.

## Cómo funciona

### ¿Qué hace?

Usa la compresión que ya trae Windows. Los archivos quedan en la misma carpeta y con el mismo nombre, pero ocupan menos.

Por ejemplo, Queen's Domain pasó de 2,1 GB a 929 MB en 39 segundos.

### ¿Tengo que descomprimir para jugar?

No. Windows descomprime en la memoria solo la parte que el juego pide.

### ¿Por qué algunos juegos no convienen?

Porque sus archivos ya vienen comprimidos. Si el ahorro estimado es menor al 10%, Liviano no los recomienda.

### ¿Qué pasa si cierro la ventana?

Si hay juegos en la cola, Liviano sigue hasta terminarlos. Si volvés a abrirlo, vas a ver el avance.

### ¿Y si el juego se actualiza?

Los archivos nuevos vuelven a ocupar lo normal. Los encontrás en **Actualizaciones** para comprimirlos de nuevo.

### ¿Se puede volver atrás?

Sí, en **Descomprimir**. Necesitás tener libre el espacio que habías recuperado.

## Por dentro

Está hecho con Python y JavaScript, sin dependencias. Usa la compresión LZX de Windows, guarda los datos en SQLite y funciona solo dentro de tu PC.
