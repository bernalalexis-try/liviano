# Liviano

Recuperá espacio en el disco sin borrar juegos.

![Biblioteca de Liviano con el ahorro estimado de cada juego](capturas/biblioteca.png)

## Empezar

**[Descargar Liviano.exe](https://github.com/bernalalexis-try/liviano/releases/latest/download/Liviano.exe)** para Windows 10 y 11

Abrilo con doble clic, no hace falta instalar nada. Vas a ver tus juegos de Steam y cuánto espacio podés recuperar con cada uno.

Elegí un juego y tocá **Comprimir**, o usá **Comprimir recomendados** para hacer de una vez todos los que convienen.

La primera vez, Windows puede avisar que no conoce el programa, porque no tiene firma digital. Para abrirlo, tocá **Más información** y **Ejecutar de todas formas**.

¿Preferís usar el código? Con [Python 3.12](https://www.python.org/downloads/) o más nuevo, [bajá el ZIP](https://github.com/bernalalexis-try/liviano/archive/refs/heads/main.zip), descomprimilo y abrí `Abrir Liviano.bat`.

## Cómo funciona

### ¿Qué hace?

Usa la compresión que ya trae Windows. Los archivos quedan en la misma carpeta y con el mismo nombre, pero ocupan menos.

Por ejemplo, Queen's Domain pasó de 2,1 GB a 929 MB en 39 segundos.

### ¿Tengo que descomprimir para jugar?

No. Windows descomprime en la memoria solo la parte que el juego pide.

### ¿Por qué algunos juegos no convienen?

Porque sus archivos ya vienen comprimidos. Si el ahorro estimado es menor al 10%, Liviano no los recomienda.

### ¿Qué pasa si cierro la ventana?

Si hay juegos en la cola, Liviano sigue hasta terminarlos. Si volvés a abrirlo, vas a ver el avance. Mientras trabaja, la PC no se suspende sola.

Si está en pausa, se cierra y la cola se vacía. El juego que quedó por la mitad funciona igual y lo podés terminar después.

### ¿Y si el juego se actualiza?

Los archivos nuevos vuelven a ocupar lo normal. Los encontrás en **Actualizaciones** para comprimirlos de nuevo.

### ¿Se puede volver atrás?

Sí, en **Descomprimir**. Necesitás tener libre el espacio que habías recuperado y un poco más, porque Windows copia cada archivo antes de reemplazarlo.

## Por dentro

Está hecho con Python y JavaScript, sin dependencias. Usa la compresión LZX de Windows, guarda los datos en SQLite y funciona solo dentro de tu PC.
