# Paso 6 · Copias directas desde el EFB en la RG35XX H

## Qué se está probando

El registro del paso 5 del 22 de diciembre de 2026 dejó siete ciclos completos sin carga suficientemente parecida. En las 2700 copias de 152 × 85 con formato de píxel 1 de los seis ciclos posteriores a la carga inicial, el tramo que incluía la invalidación del destino promedió 7.81 ms por copia. La espera del controlador puede trasladarse a otra llamada. Esa cifra no predice el ahorro.

El paso 6 intenta escribir las texturas desde el framebuffer de origen mediante lectura del color del fragmento y `imageStore`. Se conservan el tamaño, el formato RGBA8, la inversión vertical de GX y el alfa opaco cuando corresponde. En la ruta directa no hay que enlazar e invalidar cada framebuffer de destino. El trabajo de escritura y las barreras de memoria también cuestan tiempo en la GPU. Hay que medir el cuadro completo.

La prueba solo cubre las regiones de 152 × 85 y 42 × 76 en (336, 224), sobre un EFB de 640 × 528, sin reducción y con formato de copia GX 6. Se reutilizan texturas ya preparadas. Se excluyen las capturas, las direcciones protegidas, los formatos de profundidad, las copias de pantalla, las filas de 32 × 32 y los destinos sin almacenamiento compatible.

Dos copias se pueden enviar en un dibujo si son consecutivas, comparten formato, sus destinos son distintos y no se solapan. Un dibujo, marcador, cambio de formato o borrado intermedio impide agruparlas. Un borrado final se ejecuta tras las escrituras. El beneficio de la ruta individual se puede medir incluso con cero parejas.

## Instalación con PowerShell

Usa la rama `perf/efb-directo-h700`, la instalación SOUP01 del paso 5, Docker Desktop con WSL y el juego cerrado. Si el equipo no resuelve el nombre `KNULLI`, usa la IPv4 de la consola en su lugar.

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/efb_directo_h700.sh iniciar KNULLI
```

El instalador valida primero la copia local, guarda los originales que cambian en `respaldo-flujo-*`, compila de forma incremental y comprueba las marcas del paso 6 antes de enviar. SSH pide la contraseña de root. Anota el nombre del respaldo de la consola que imprime al terminar, en el formato `.flujo-XXXXXX`. Si se interrumpe solo el envío, usa `enviar` en lugar de `iniciar`.

Mantiene los 17 valores del perfil medido, incluyendo resolución 100 %, FETCH, GXHILO, FRENO y reverberación. Sustituye la prueba anterior por una sola línea en `env.txt`.

```ini
TUNA_SS_FLUJO=8
```

El modo 8 deja desactivados el adelanto del paso 5, los índices directos del paso 4.1 y los demás experimentos. No hace falta cambiar el archivo a mano.

## Medición

1. Abre el juego desde Ports. Al arrancar se comprueban los canales, la orientación y el color de origen en texturas temporales. Si falla la prueba de una salida se usa la ruta habitual. Si solo falla la de dos salidas se mantienen las copias individuales.
2. Espera a que termine la carga. Mantén cuatro minutos la misma cámara en la zona pesada. Evita abrir el menú durante este intervalo.
3. Al terminar, gira la cámara, revisa brillo, transparencias, desenfoque y sombras. Prueba espada, sonido y una transición.
4. Sal con Select + Start. Guarda `/userdata/roms/ports/tunaskyward/launcher.log` antes de otra sesión y lee el resultado en PowerShell.

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/efb_directo_h700.sh medir KNULLI
```

El programa imprime la ruta del registro temporal en WSL. En el registro, `[ss-flujo-inicio] modo=8` identifica el ensayo. Verifica también `[ss-directo-inicio]`.

| Campo | Interpretación |
| --- | --- |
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
