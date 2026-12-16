# Presupuesto de texturas HD en la RG35XX H

El [medidor](../scripts/tuna-hd-memoria.sh) registra la memoria durante una partida con el paquete habitual. La [calculadora local](tuna-hd-presupuesto.html) estima el coste **adicional** de los reemplazos. Ambas herramientas funcionan sin recompilar el port. Esta entrega deja intactos el motor, las partidas y `recursos/texturas.tgx`.

## Medir desde Windows

Abre el juego en KNULLI y activa SSH. En PowerShell, desde la raíz del repositorio, ejecuta lo siguiente. Si tu equipo no reconoce KNULLI, sustituye el nombre por la IP de la consola.

```powershell
cmd.exe /c 'ssh root@KNULLI sh -s < scripts\tuna-hd-memoria.sh > "%TEMP%\tuna-hd.csv"'
Start-Process .\docs\tuna-hd-presupuesto.html
```

En la calculadora selecciona el CSV de la carpeta temporal de Windows. Puedes abrir esa carpeta escribiendo `%TEMP%` en la barra de direcciones. En Linux o WSL puedes generar el archivo con este comando.

```bash
ssh root@KNULLI sh -s < scripts/tuna-hd-memoria.sh > "$HOME/tuna-hd.csv"
```

El script busca un solo proceso `tunaskyward`. Para elegir manualmente un PID y una duración, usa por ejemplo `ssh root@KNULLI sh -s -- 300 1234` con la misma redirección y sustituye 1234 por el PID del juego. El CSV se guarda en la PC. Evita publicar mediciones personales junto con el código.

1. Durante cinco minutos pasa de interiores a exteriores, gira la cámara, abre menús y cruza varias zonas sin cerrar el juego.
2. Repite la ruta tres veces. Conserva el menor margen de las pruebas válidas. Si aparece intercambio, investiga la presión de memoria antes de probar HD.
3. En la calculadora reemplaza los grupos de ejemplo por las imágenes únicas que coexistirían al cambiar de zona, incluidas las anteriores que aún estén en uso por la GPU.
4. Valida por separado el tiempo de cuadro con el mismo recorrido. La muestra por segundo puede omitir picos breves y el CSV no registra tiempos de cuadro.

## Cómo interpretar el CSV

`headroom_KiB` toma el mínimo entre `MemAvailable` y el margen de las cuotas duras visibles de cgroup v2. El juego ya está en ejecución. Restar de nuevo su RSS, el sistema o las superficies de render contaría esos recursos dos veces. El contador acumulado `GPU=` del registro de texturas tampoco equivale a memoria residente.

Si M es el mínimo de esa columna en MiB, el tope propuesto es `min(24, floor((M - 144) / 1.25))` MiB. Se dejan 128 MiB para picos y 16 MiB para colas y transferencias. Se estima un 25 % de sobrecoste. Un tope inferior a 8 MiB, menos de 120 muestras o cambios en los contadores globales de intercambio anulan la recomendación. Son límites de prueba. No garantizan evitar un cierre por falta de memoria.

## Criterios para un futuro paquete opcional

| Grupo | Escala máxima | Lado mayor | Formato propuesto |
|---|---|---|---|
| Fuentes de intensidad | 2× | 1024 px | R8 con los canales GX correctos |
| Iconos | 2× | 512 px | ASTC 4×4 o ETC2 con alfa |
| Rostros cercanos | 2× | 1024 px | ASTC 5×5 |
| Ropa, suelos y paredes | 1.5× | 768 px | ASTC 5×5 o 6×6, ETC2 RGB si son opacos |
| Fondos, vegetación, copias EFB y efectos dinámicos | 1× | Original | Conservar |

La calculadora aplica el límite global de 1024 px. Ajusta la escala por grupo según la tabla. Prepara los mipmaps 3D hasta 1×1 en PC. Usa «Base» solo en interfaces sin reducción. El coste de cada nivel se redondea al número entero de bloques. Comprueba la disponibilidad del formato en el controlador. El lector actual requiere ampliaciones para varios formatos de la tabla.

Conserva la clave GX y las dimensiones lógicas separadas de las físicas. Precarga fuera del hilo principal, conserva la textura base hasta tener lista la nueva y limita la caché por bytes, incluyendo recursos pendientes. Empieza con 8 MiB si la medición lo permite. Ensaya 128–256 KiB de carga por cuadro, con 0.5 ms como objetivo de CPU. Publica los reemplazos al terminar la GPU sin esperas bloqueantes. Valida que el tiempo de cuadro p95 no empeore más del 5 % en el mismo recorrido, sin intercambio ni defectos visuales.
