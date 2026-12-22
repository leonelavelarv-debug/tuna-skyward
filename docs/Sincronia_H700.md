# Paso 5 · Preparación anticipada de GX en la RG35XX H

El objetivo es que el render espere menos por el siguiente cuadro. El paso 5 prueba la preparación de una parte de los comandos mientras el hilo GX graba el resto. Conserva la resolución al 100 %, el freno de un cuadro, el audio con reverberación y el orden de las copias EFB. Los índices directos del paso 4.1 permanecen desactivados en las dos variantes.

## Punto de partida

En el registro del paso 4.1 del 22 de diciembre de 2026 hubo 93 ventanas, 8 ciclos comparables y 3756 cuadros nuevos en esos ciclos. Las dos últimas parejas de mediciones tuvieron más espera pese a que el render tardó menos. La espera incluye tiempo de presentación y no identifica por sí sola al responsable.

| Medición del paso 4.1 | FPS nuevos | Render por cuadro | Espera por cuadro |
| --- | ---: | ---: | ---: |
| Control, 8 ciclos | 11.63 | 78.09 ms | 4.45 ms |
| Índices de 16 bits, 8 ciclos | 11.73 | 77.65 ms | 4.61 ms |
| Primeros 6 ciclos, combinados | 12.13 | 79.42 ms | 0.84 ms |
| Últimos 2 ciclos, combinados | 10.34 | 72.42 ms | 17.51 ms |

La diferencia global de +0.9 % con I16 no justifica activarlo por defecto. Los 70 ms de render son una meta pendiente. Los resultados de esta tabla pertenecen al paso anterior.

## Instalar y medir

Usa la rama `perf/sincronia-h700` y la instalación SOUP01 del paso 4.1. Cierra el juego, abre Docker Desktop con integración WSL y conecta la consola a la red. Sustituye `KNULLI` por la IPv4 de la consola si tu equipo no resuelve el nombre. SSH pide la contraseña de root en cada conexión.

Desde PowerShell, con la rama ya actualizada, ejecuta

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/sincronia_h700.sh iniciar KNULLI
```

El script actualiza la copia privada del runtime, guarda los originales cambiados en `respaldo-flujo-*` y usa la compilación incremental de ARM64. Comprueba las marcas de GXHILO, FRENO, reverberación y las dos líneas de diagnóstico nuevas antes de enviar. Verifica el archivo recibido y respalda el ejecutable, la configuración y el registro disponible en la consola. Anota el nombre del respaldo `.flujo-XXXXXX` que aparece al instalar.

El instalador escribe los 17 ajustes de referencia más `TUNA_SS_FLUJO=6` en `env.txt`. Elimina las comparaciones anteriores y las anulaciones incompatibles `TUNA_UPLOAD_WORKER=0`, `TUNA_CUT_AT_COPY=0` y `TUNA_SYNC=0`. Conserva los ajustes de control ajenos a la prueba.

1. Inicia el juego en Ports. Espera a que termine la carga y ve a la misma zona pesada del paso anterior.
2. Mantén la cámara y la escena estables durante cuatro minutos. Cada ciclo dura unos 40 segundos, con cuatro ventanas de unos diez segundos en orden control, anticipada, anticipada, control. La secuencia avanza si se observan las copias previstas.
3. Después de medir, mueve la cámara y prueba espada, menús, una transición y sonido. Si hay parpadeos, cuadros negros o cambios de respuesta, anota cuándo ocurren.
4. Sal con Select + Start. Conserva `/userdata/roms/ports/tunaskyward/launcher.log` antes de volver a abrir el juego. Para leerlo desde la PC, ejecuta

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/sincronia_h700.sh medir KNULLI
```

El análisis guarda una copia temporal en WSL e imprime su ruta. Lee solo la última sesión. Si el juego estaba abierto al actualizar, el instalador cancela el envío. Con el binario ya verificado se puede repetir solo la transferencia con `enviar KNULLI`.

## Interpretar la prueba

El preparador debe estar libre y sin cuadros completos pendientes. En la variante activa, el grabador intenta una entrega después de aproximadamente el 55 % de los comandos del cuadro anterior, en un límite entre dibujos. Se exige una copia XFB anterior, al menos 4096 palabras de comandos y 256 KiB de vértices en el cuadro anterior.

Se reserva espacio para un solo bloque de hasta 1 MiB de comandos, además de registros y hasta 512 referencias a mallas inmutables. Los vértices y las texturas quedan en el cuadro original. El preparador verifica el número del cuadro, el XFB, los registros, las mallas y los comandos cuando llega el cuadro completo. Ante diferencias vuelve a preparar desde cero. La subida y el dibujo siguen requiriendo el cuadro completo. El coste de copiar y verificar datos puede anular la ventaja.

| Dato del registro | Interpretación |
| --- | --- |
| `[ss-flujo-inicio] modo=6` | Comparación habilitada. La ruta 0 es el control y la 6 es la variante. |
| `[ss-sinc] intentos` y `usados` | Cuadros recibidos con preparación previa y cuadros que la aprovecharon. |
| `cmd_KiB`, `copia_ms` | Tamaño medio por intento y tiempo de copia en GX por cuadro recibido. |
| `previo_ms`, `antes_ms` | Tiempo dedicado a la parte inicial y fracción útil ya realizada antes del pedido, en ms por cuadro. |
| `cola_ms`, `pedido_listo_ms` | Del pedido al inicio de la preparación final y del pedido a la entrega lista. El segundo incluye al primero. |
| `tarde_ms` | Retraso del pedido respecto al fin del render anterior, repartido entre todos los cuadros. La espera efectiva se mide por separado en `[ss-presenta]`. |
| `[ss-flujo-cola] preparar_ms` | Tiempo del tramo final, incluida la subida cuando se hace en el preparador. Por sí solo puede parecer mejor aunque los FPS no cambien. |
| `[ss-sinc-152]` | Duración de las llamadas de enlace del FBO, invalidación, estado, uniformes, texturas y dibujo en las copias de color de 152 × 85 con formato 1 y origen (336, 224). Incluye posibles esperas del controlador. No mide el tiempo puro de GPU. |

El analizador exige al menos tres ciclos completos comparables, con diferencias de hasta 5 % en lotes e índices y 10 % en copias por cuadro. Comprueba la actividad de la agrupación y la caché EFB. Para recomendar la variante exige al menos 50 % de cuadros con adelanto utilizado, como máximo 10 % en el control, trabajo realmente adelantado y una entrega más rápida desde el pedido. También exige un aumento de al menos 5 % de FPS nuevos, mejora en la mayoría de los ciclos, mediana de p95 sin aumento, render dentro del 2 % y estabilidad de los cuadros grabados y aprovechados. Un subconjunto con esperas altas se informa por separado y no determina la decisión.

## Volver al perfil habitual

Con el juego cerrado, quita únicamente la línea de prueba y conserva el nuevo ejecutable con el adelanto desactivado.

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/sincronia_h700.sh normal KNULLI
```

Para restaurar el ejecutable y la configuración anteriores usa el identificador que imprimió **iniciar** en lugar del ejemplo.

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/sincronia_h700.sh restaurar KNULLI .flujo-ABC123
```

Si el respaldo tenía la prueba del paso 4.1, también recuperará `TUNA_SS_FLUJO=5`. En ese caso usa `normal` después de restaurar para volver a los 17 ajustes. El modo 7 queda reservado para diagnóstico con la variante fija y no participa en la decisión automática.
