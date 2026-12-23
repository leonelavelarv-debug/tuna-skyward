# Paso 7 · Presentación de pantalla y copias EFB en la RG35XX H

## Qué se midió en el paso 6.1

En una sesión de 19 minutos en la Mali-G31, la variante `mascara` produjo 0 en el primer canal donde se esperaba 163. La variante `color` superó la comprobación de una y dos salidas. Se procesaron 18 207 de 18 207 copias candidatas durante los períodos de EFB directo. Ninguna pudo agruparse en pareja.

Se compararon 39 ciclos de carga similar, con 4275 imágenes nuevas de control y 4299 de EFB directo. Cada ciclo contiene cuatro ventanas de unos cinco segundos.

| Medida | Control | EFB directo |
| --- | ---: | ---: |
| Imágenes nuevas por segundo | 10.87 | 10.93 |
| Cuadros grabados por segundo | 11.01 | 11.02 |
| Intervalo medio por imagen nueva | 92.02 ms | 91.48 ms |
| Render | 87.47 ms | 82.13 ms |
| Copias seleccionadas dentro del render | 23.36 ms | 17.75 ms |
| CPU de esas copias | 3.03 ms | 1.27 ms |
| Espera por un cuadro preparado | 1.59 ms | 3.77 ms |
| Presentación aproximada | 2.25 ms | 4.75 ms |
| Intercambio de búferes aproximado | 0.32 ms | 0.38 ms |
| Mediana del p95 de intervalos | 105 ms | 106.5 ms |

La tasa de imágenes nuevas se obtiene con el total de imágenes dividido entre los segundos de cada ruta. El intervalo medio usa la división inversa. En 6.1 se estiman presentación e intercambio multiplicando la media redondeada por vuelta por las presentaciones nuevas y repetidas y dividiendo entre las nuevas. Las copias ya forman parte del render. Las llamadas gráficas pueden incluir esperas por trabajo anterior de la GPU.

El render bajó 5.33 ms por imagen usando los datos sin redondear, pero la espera y la presentación subieron en conjunto unos 4.67 ms. La diferencia final fue de 0.54 ms, un 0.59 % más de FPS. Mejoraron 27 de los 39 ciclos y ninguno llegó al 5 %. El p95 mediano empeoró 1.5 ms. Para uso diario conviene mantener el perfil de 17 ajustes sin `TUNA_SS_FLUJO`.

## Qué se prueba

El paso 7 usa el mismo ejecutable para comparar cuatro combinaciones. XFB directo presenta el rectángulo visible del EFB cuando la última operación válida del cuadro es la copia de pantalla. Así puede evitar una copia intermedia. La ruta existente conserva la vista para las repeticiones y guarda la imagen si el cuadro siguiente no la sustituye. La referencia sigue siendo el perfil de uso diario con instrumentación común. Cambiar el lugar de la espera puede dejar intactos los FPS.

| Ruta | Copias de efectos | Salida de pantalla |
| --- | --- | --- |
| 0 | Habituales | Habitual |
| 10 | EFB directo | XFB directo |
| 8 | EFB directo | Habitual |
| 9 | Habituales | XFB directo |

Cada ciclo sigue el orden `0 10 8 9 9 8 10 0`. Cada ventana dura unos cinco segundos y solo avanza si se detectan copias de efectos aptas. En el menú es normal que no avance. La prueba conserva la resolución completa, el freno, el hilo GX y la reverberación. No actives XFB por separado. Con el nuevo ejecutable el único ajuste de ensayo es `TUNA_SS_FLUJO=9`.

## Cómo usarlo

Con SOUP01 instalado y la rama `perf/salida-h700` en la PC, cierra el juego, enciende Docker Desktop y conecta la consola. En PowerShell ejecuta

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/salida_h700.sh iniciar KNULLI
```

Se actualizan los tres archivos locales de GX a partir del paso 6.1. Se guarda un respaldo local en `respaldo-flujo-*` y se usa la compilación incremental. El envío comprueba el ejecutable y pide la contraseña de root por SSH. Anota el nombre del respaldo de la consola, que empieza por `.flujo-`. Si solo se interrumpe el envío, sustituye `iniciar` por `enviar`. Usa la IPv4 de la consola si el nombre KNULLI no responde.

Abre el juego en Ports y ejecuta la comprobación desde el menú.

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/salida_h700.sh medir KNULLI
```

1. Comprueba que aparezcan **Paso 7 activo** y **EFB directo validado**. Si el registro aún está incompleto vuelve a medir tras unos segundos. Con `shader=0` o `prueba=0` de EFB directo, omite la prueba larga y guarda el registro.
2. Mantén al menos cuatro minutos la cámara fija en una escena jugable con carga alta. Vigila bordes, brillos, parpadeo y color. Después mueve la cámara, prueba los controles, el sonido y una transición. Si la imagen se daña, termina la prueba.
3. Sal con Select + Start, repite `medir` y conserva `/userdata/roms/ports/tunaskyward/launcher.log` antes de abrir de nuevo el juego.

El analizador exige al menos tres ciclos completos con las ocho ventanas válidas. Comprueba que los lotes e índices varíen como máximo un 5 %, que las copias por cuadro varíen como máximo un 10 %, que las rutas pedidas tengan cobertura suficiente y que no aparezcan fallos ni negros en los cuadros con carga. La línea `[ss-salida]` incluye tiempos acumulados en milisegundos. El informe los divide entre las imágenes nuevas, incluyendo el coste de las repeticiones.

Para considerar una variante se pide una mejora de al menos el 5 % en FPS nuevos, ganar la mayoría de los ciclos y conservar el p95 mediano, el ritmo de grabación y el aprovechamiento de cuadros dentro de las tolerancias del analizador. Hay que confirmar la imagen y la respuesta en la consola. El resultado no cambia la configuración automáticamente.

## Volver al perfil diario

Con el juego cerrado, este comando retira el modo de prueba y conserva el ejecutable.

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/salida_h700.sh normal KNULLI
```

Para recuperar también el ejecutable anterior usa el identificador del respaldo que anotaste en lugar del de ejemplo.

```powershell
wsl.exe --cd /mnt/c/tuna-skyward -e bash scripts/salida_h700.sh restaurar KNULLI .flujo-ABC123
```

Restaurar también recupera el valor anterior de `TUNA_SS_FLUJO`. Si estaba activo el paso 6.1, ejecuta `normal` al terminar para desactivar los ensayos.
