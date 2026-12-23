# Paso 6.1 · Copias directas desde el EFB en la RG35XX H

## Qué cambió

En la sesión del 22 de diciembre con la Mali-G31, la lectura del framebuffer pasó su prueba, pero la copia directa dio `prueba=0`. El paso 6 volvió a la copia habitual y produjo cero ciclos de comparación. Ese registro no permite identificar la causa ni medir una mejora.

La revisión 6.1 distingue los errores de OpenGL anteriores a la prueba de los que ocurren durante ella. Primero ensaya `mascara`, con las escrituras de color al EFB desactivadas. Si el programa no compila, no enlaza o los píxeles difieren, puede probar `color`. Esta segunda variante vuelve a escribir en el EFB sus cuatro canales originales, sin tramado. Añade trabajo y puede ser más lenta. Un error de OpenGL durante la prueba invalida esa ruta.

Ambas variantes se comprueban en texturas temporales de los dos tamaños de destino con y sin alfa opaco. La prueba lee también el origen para descartar cambios. Las líneas `[ss-directo61]` indican la etapa y, cuando hay una diferencia, la primera coordenada, el canal RGBA (0 a 3), el valor esperado y el obtenido. Un error marcado `etapa=previo` se produjo antes de la prueba. La decisión final figura en `[ss-directo-inicio]`.

## Qué se está probando

El registro del paso 5 del 22 de diciembre de 2026 dejó siete ciclos completos sin carga suficientemente parecida. En las 2700 copias de 152 × 85 con formato de píxel 1 de los seis ciclos posteriores a la carga inicial, el tramo que incluía la invalidación del destino promedió 7.81 ms por copia. La espera del controlador puede trasladarse a otra llamada. Esa cifra no predice el ahorro.

El paso 6 intenta escribir las texturas desde el framebuffer de origen mediante lectura del color del fragmento y `imageStore`. Se conservan el tamaño, el formato RGBA8, la inversión vertical de GX y el alfa opaco cuando corresponde. En la ruta directa no hay que enlazar e invalidar cada framebuffer de destino. El trabajo de escritura y las barreras de memoria también cuestan tiempo en la GPU. Hay que medir el cuadro completo.

La prueba solo cubre las regiones de 152 × 85 y 42 × 76 en (336, 224), sobre un EFB de 640 × 528, sin reducción y con formato de copia GX 6. Se reutilizan texturas ya preparadas. Se excluyen las capturas, las direcciones protegidas, los formatos de profundidad, las copias de pantalla, las filas de 32 × 32 y los destinos sin almacenamiento compatible.

Dos copias se pueden enviar en un dibujo si son consecutivas, comparten formato, sus destinos son distintos y no se solapan. Un dibujo, marcador, cambio de formato o borrado intermedio impide agruparlas. Un borrado final se ejecuta tras las escrituras. El beneficio de la ruta individual se puede medir incluso con cero parejas.

## Instalación con PowerShell

Usa la rama `perf/efb-arm-h700`, la instalación SOUP01 del paso 6, Docker Desktop con WSL y el juego cerrado. Si el equipo no resuelve el nombre `KNULLI`, usa la IPv4 de la consola en su lugar.

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/efb_directo_h700.sh iniciar KNULLI
```

El instalador valida primero la copia local, guarda los originales que cambian en `respaldo-flujo-*`, compila de forma incremental y comprueba las marcas del paso 6.1 antes de enviar. SSH pide la contraseña de root. Anota el nombre del respaldo de la consola que imprime al terminar, en el formato `.flujo-XXXXXX`. Si se interrumpe solo el envío, usa `enviar` en lugar de `iniciar`.

Mantiene los 17 valores del perfil medido, incluyendo resolución 100 %, FETCH, GXHILO, FRENO y reverberación. Sustituye la prueba anterior por una sola línea en `env.txt`.

```ini
TUNA_SS_FLUJO=8
```

El modo 8 deja desactivados el adelanto del paso 5, los índices directos del paso 4.1 y los demás experimentos. No hace falta cambiar el archivo a mano.

## Medición

Abre el juego desde Ports. Espera a que aparezca el menú y ejecuta este comando en PowerShell con el juego abierto.

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/efb_directo_h700.sh medir KNULLI
```

1. Si aparece **EFB directo desactivado**, omite la prueba larga. Sal con Select + Start y guarda el registro. Si aún falta la línea de arranque, vuelve a medir en unos segundos.
2. Si aparece **EFB directo validado**, mantén cuatro minutos la misma cámara en la zona pesada. Evita abrir el menú durante este intervalo. La validación confirma los píxeles. El rendimiento queda por medir.
3. Gira la cámara, revisa brillo, transparencias, desenfoque y sombras. Prueba espada, sonido y una transición.
4. Sal con Select + Start, repite el comando y guarda `/userdata/roms/ports/tunaskyward/launcher.log` antes de abrir el juego de nuevo.

El programa imprime la ruta del registro temporal en WSL. En el registro, `[ss-flujo-inicio] modo=8` identifica el ensayo. Verifica también `[ss-directo-inicio]`.

| Campo | Interpretación |
| --- | --- |
| `rev=61` | Se inició el binario con el diagnóstico nuevo. |
| `variante` y `doble` | Programa elegido para una y dos salidas. Si solo falla el segundo, siguen disponibles las copias individuales. |
| `api=ARM` o `api=EXT` | Variante de lectura del framebuffer seleccionada por el controlador. |
| `prueba=1` | La ruta de una salida superó el control de píxeles en esta consola. |
| `par=1` | La ruta de dos salidas también superó la prueba. |
| `[ss-directo] ruta=0` | Control con copia habitual. |
| `[ss-directo] ruta=8` | Prueba activa. Comprueba que haya copias directas. |
| `candidatas`, `directas`, `pares`, `frias` | Copias seleccionadas, realizadas por la ruta nueva, parejas en un dibujo y destinos que requirieron la ruta habitual por su almacenamiento. |

Las ventanas duran unos cinco segundos. La secuencia control, directa, directa, control avanza cuando hay copias aptas. Se necesitan al menos tres ciclos completos comparables. Los lotes e índices pueden variar hasta 5 % y las copias por cuadro hasta 10 %. Se comprueban la cobertura de la ruta nueva, la caché, las filas EFB, los fallos y los cuadros negros. El análisis de pares adyacentes es exploratorio.

La decisión requiere al menos 5 % más FPS nuevos, mejora en la mayoría de los ciclos, p95 mediano sin aumento, render dentro del 2 % y estabilidad de los cuadros grabados y aprovechados. Las copias seleccionadas ya están incluidas en el tiempo de copias de color y en el render. Evita sumar esos tiempos. El resultado numérico requiere además comprobar la imagen y la respuesta de la consola.

## Desactivar o restaurar

Con el juego cerrado, vuelve al perfil de uso diario sin recompilar.

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/efb_directo_h700.sh normal KNULLI
```

Para recuperar el ejecutable y la configuración anteriores usa el respaldo de la instalación inicial. Sustituye el identificador de ejemplo por el tuyo.

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/efb_directo_h700.sh restaurar KNULLI .flujo-ABC123
```

Si ese respaldo tenía una prueba activa, también se recuperará su valor de `TUNA_SS_FLUJO`. Usa `normal` después para desactivar las comparaciones.
