# Copias agrupadas en la RG35XX H

Este ensayo compara dos formas de escribir las mismas texturas de color en la
Mali-G31. Usa KNULLI, SOUP01 y el entorno WSL de Tuna Kart con la traducción
y el runtime de Skyward ya preparados con XFB. El juego se abre desde Ports.
No cambian la resolución, los controles, el audio ni las partidas.

## Inicio desde WSL

Cierra el juego, enciende Docker Desktop y entra a esta copia de Tuna Skyward.
Conserva espacio para una copia adicional del ejecutable en la tarjeta.
La orden siguiente actualiza el renderizador privado, compila con la caché
actual, solicita la contraseña de KNULLI e instala la comparación.

```bash
bash scripts/mrt_h700.sh iniciar
```

Puedes añadir la IPv4 de la consola como último argumento de `iniciar`,
`medir`, `enviar` o `z2` si el nombre KNULLI no se resuelve.
`WS` apunta por defecto a `/mnt/c/tuna-kart/third_party/wiicompiled-tuna`.
`compilar` solo compila y `enviar` reintenta el envío sin recompilar.
La compilación AArch64 existente puede regenerar el manifiesto si está
desactualizado. El instalador no limpia el volumen de Docker.

La copia local guarda los archivos cambiados en `$WS/respaldo-mrt-*`.
En la consola queda una carpeta `.mrt-XXXXXX` dentro de
`/userdata/roms/ports/tunaskyward`. Apunta el nombre que imprimió el script.
El respaldo conserva la configuración, el registro si existía y el ejecutable
cuando se sustituye. Para restablecer esa versión con el juego cerrado,
reemplaza el ejemplo por el nombre real del respaldo.

```bash
bash scripts/mrt_h700.sh restaurar KNULLI .mrt-ABC123
```

## Recorrido de prueba

1. Abre el port y deja que se caliente la caché. El perfil mantiene Z2, FILA,
   FETCH, PRESENTA y VBO en 1. XFB directo y las demás comparaciones quedan
   desactivadas. Solo MRT alterna. Si quieres medir Z2 en el binario anterior
   primero, usa `bash scripts/mrt_h700.sh z2` y guarda esa medición aparte.
2. Mantén la cámara fija de 180 a 240 segundos en la zona de unos 800 lotes
   por cuadro. Gira la cámara, abre el menú y prueba una transición.
   Comprueba ojos, sombras, niebla, colores, audio y entrada.
3. Sal con Select + Start. Antes de volver a abrir el port, ejecuta
   `bash scripts/mrt_h700.sh medir`. Descarga el registro y muestra la comparación.
   Para un archivo que ya tienes, usa `python3 tools/analizar_mrt.py launcher.log`.

Busca `[ss-mrt-inicio] modo=2 prueba=1`. Sin soporte de cuatro salidas, si falla
el shader, si los píxeles de prueba difieren o si otra ruta está en modo 2,
la optimización queda inactiva. El perfil requiere EFB de 640 × 528, vista
plana, TILES=1, MENU=3, FILA=1 y LOTES=0. Z2=1 admite también la secuencia de
31 copias de color, 13 regiones de 32 × 32 y dos de profundidad.

`[ss-mrt]` publica los cuadros aptos, las filas, los destinos candidatos tras la
caché, las salidas realmente agrupadas, los dibujos de copia con varias salidas
y los grupos que requirieron respaldo. Los tiempos de `render_ms` son de pared.
El costo conjunto se incluye en el total de color, sin asignarlo a una textura
individual del ranking `[ss-copia]`.

El modo 2 recorre las rutas 0, 1, 1, 0. Cada paso dura unos diez segundos y
avanza al detectar trabajo apto. Se requieren al menos tres ciclos completos.
Cada ventana debe tener al menos un 90 % de cuadros aptos, VSync, espera de
cuadros nuevos y ninguna pantalla negra. El máximo de lotes e índices de un
ciclo no puede superar en más de un 5 % el mínimo respectivo. El analizador
usa los cuadros nuevos y los segundos de `[ss-presenta]`. El criterio propuesto
es ganar un 5 % agregado, mejorar en la mayoría de los ciclos y conservar o
reducir la mediana de los p95. Descarta cualquier mejora con fallos visuales,
de audio o de controles. No dejes activo el modo de comparación para jugar.

Para dejar la ruta verificada fija, cambia `TUNA_SS_MRT=2` a `TUNA_SS_MRT=1`
en `env.txt` con el juego cerrado y conserva el resto de los ajustes.
El valor 0 restablece el método individual con los demás ajustes del ensayo.

## Implementación y límites

El planificador de filas comprueba dependencias y destinos antes de reordenar.
Solo se agrupan las escrituras pendientes de la misma fila. Cada textura
RGBA8 tiene su propia salida del fragment shader. El shader lee los texeles
del EFB en orden vertical inverso y fuerza el alfa a uno en RGB8. Las
texturas ya reutilizadas quedan fuera y se conservan los borrados originales.
Una sola escritura, un FBO incompleto o una colisión de destinos usan el
camino anterior. Las lecturas a CPU para validar el controlador ocurren al
iniciar el ensayo. El modo 0 no crea el programa MRT ni su framebuffer.

En las pruebas sintéticas se contrastan las 12 texturas de 32 × 32
(12,288 píxeles) contra el shader habitual y se verifican dos copias Z,
borrados, dependencias y fallos de FBO. Doce escrituras sin aciertos caben en
tres dibujos. Esa relación no predice la tasa de imágenes en la Mali-G31.
Los efectos de 152 × 85 siguen en su ruta anterior hasta comprobar las
dependencias de sus consumidores.
