# Fase de optimización en la RG35XX H

Meta: pasar de unos 9 cuadros nuevos por segundo a 30 estables en Celestia y en
el bosque de Farone (fase 7 de `ARQUITECTURA.md`). Primero hay que saber qué
recurso se agota. Después se ataca ese recurso con cambios grandes, en vez de
ajustes de 1 ms.

## Qué dicen las pruebas del 12 al 17 de diciembre

| Dato | Valor |
|---|---|
| Cuadros nuevos por segundo | 8.7 a 9.2 |
| Hilo de render por cuadro | 90 a 97 ms (`[ss-render]`, `[ss-efb]`) |
| Lotes por cuadro | 300 a 800 |
| Vértices subidos por cuadro | 4.5 MiB después de compactar |
| Copias del EFB por cuadro | 20 a 32 de color, 1 o 2 de Z, 4 cambios RGB8 ↔ RGBA6 |
| Mejora de cada prueba A/B | menos de 1 ms casi siempre; FETCH ahorró unos 6 ms |

En FILA bajó el tiempo de las copias en 9.85 ms y subió el de las conversiones
en 8.47 ms. El costo se movió de una llamada a otra. Eso pasa cuando el
controlador espera a la GPU: la llamada que espera cambia, pero la espera sigue.

## Primeras mediciones (20 de diciembre)

Dos arranques de 20 a 25 minutos con el `env.txt` de la fase. El binario
todavía no tenía `TUNA_SS_RES`: los dos usaron el EFB de 640 × 528 y no hay
línea `[ss-res-inicio]`. Aun así dejan dos datos claros:

| Medida (mediana por ventana de 10 s) | 15:59 | 16:24 |
|---|---|---|
| Cuadros nuevos por segundo | 10.2 | 10.0 |
| Render por cuadro | 72 ms | 95 ms |
| Copias de color (21 por cuadro) | 44 ms | 64 ms |
| Dibujos y resto (unos 410 lotes) | 22 ms | 24 ms |
| Cambios de formato (FETCH) | 0.3 ms | 0.3 ms |
| Juego: GX (intérprete y grabación) | 24 ms | 26 ms |
| Preparación (otro hilo) | 23 ms | 25 ms |
| Esperas del juego al render | 0 | 0 |

1. **Las copias de color son dos tercios del render.** Cada una cuesta de 2 a
   3 ms aunque copie un cuadro de 32 × 32. Es el costo de cerrar la pasada del
   EFB completo, no el de la copia. Esto apoya la hipótesis de abajo.
2. **El hilo del juego también es un techo de unos 10 cuadros/s.** Con el render
   en 66 ms (daría 15 cuadros/s) el juego siguió entregando 10.7 y nunca esperó
   al render. Bajar solo el render no basta para pasar de 10: hay que saber en
   qué gasta el juego sus ~95 ms por cuadro (24 son del intérprete GX).

Siguiente medición: los tres arranques de `TUNA_SS_RES` (100, 75, 50) con
`TUNA_PROFILE=1`. El perfil muestra cada 20 s cuánto CPU usa cada hilo
("juego", "principal", "preparación") y sus funciones más caras;
`tools/rendimiento.py` añade el uso de CPU a la tabla.

## Resultado del paso 1 (20 de diciembre, noche)

Tres arranques con el binario nuevo y `TUNA_PROFILE=1` (69 a 93 ventanas
válidas cada uno):

| `TUNA_SS_RES` | EFB | Cuadros/s | Render | Copias de color | Hilo del juego |
|---|---|---|---|---|---|
| 100 | 640 × 528 | 9.9 | 70 ms | 42 ms | 99 % de un núcleo |
| 75 | 480 × 396 | 10.1 | 75 ms | 49 ms | 99 % |
| 50 | 320 × 264 | 9.9 | 60 ms | 34 ms | 98 % |

* **La resolución no sube los cuadros.** Con la cuarta parte de los píxeles el
  render baja solo 15 %. Las copias no cuestan por píxel: tres cuartas partes
  del CPU del hilo principal están dentro del controlador de Mali (`libmali`).
  `TUNA_SS_RES` se queda en 100.
* **El hilo del juego está saturado.** El perfil da ~99 muestras/s, el máximo
  con el tic de 100 Hz del núcleo de KNULLI. Unos 100 ms de CPU por cuadro: el
  juego no puede entregar más de 10 cuadros/s haga lo que haga el render.
  (La primera versión de `tools/rendimiento.py` mostraba 20 % porque dividía
  entre 500 muestras/s; ya divide entre el tic.)
* **Reparto del hilo del juego** (mínimos, cada informe lista solo 15
  funciones): intérprete y grabación de GX unos 25 ms (`gpu::process`,
  `hashRange`, `displayListBegin`, `replayDraws`, `pipeWrite`); copias y
  comparaciones de libc unos 10 ms; reverberación del audio
  (`AXFXReverbStdExpCallback`) unos 4 ms; llamadas indirectas
  (`InvokeIndirectCpu`) unos 5 ms; el resto, código traducido del juego
  repartido en muchas funciones.

### Qué se puede esperar

30 cuadros/s piden 33 ms por cuadro en el hilo del juego: tres veces menos que
hoy, y la mayor parte es el juego traducido. Con las palancas de abajo el techo
razonable es de 14 a 16 cuadros/s, cuando juego y render queden parejos en
60 a 70 ms.

### Paso 2: aliviar el hilo del juego

| Palanca | Ahorro estimado | Riesgo |
|---|---|---|
| GX en su propio hilo: el juego escribe la FIFO y otro núcleo la interpreta y graba, con sincronía en `GXDrawDone`, tokens, `GXInvalidateVtxCache` y fin de cuadro | ~25 ms | alto: arreglos de vértices que el juego reescribe antes de que se graben |
| Banderas del código traducido (`-O3`, LTO, perfil guiado) | 10 % a 30 % del código del juego | bajo, compilación más lenta |
| Reverberación del audio fuera del hilo del juego | ~4 ms | bajo |
| Caché de destinos en `InvokeIndirectCpu` | 2 a 3 ms | bajo |
| Hash de arreglos solo cuando el juego los escribe | ~4 ms | medio |

## Hipótesis (descartada por el paso 1)

La Mali-G31 dibuja por bloques. Cada copia del EFB y cada cambio de formato
cierra la pasada: el color y la Z del EFB completo (640 × 528) se escriben a
memoria y la siguiente pasada los vuelve a leer. Con unas 30 copias por cuadro
son decenas de MiB por cuadro en una memoria compartida con la CPU. Si es así,
el tiempo de render baja casi en proporción al área del EFB.

Si el tiempo no baja, el límite es la CPU: lotes, cambios de estado, el
controlador o el hilo del juego.

## Paso 1: resolución interna (`TUNA_SS_RES`)

`TUNA_SS_RES` crea el EFB a una fracción de 640 × 528. Se redondea a octavos,
para que los cuadros de 32 × 32 del juego caigan en píxeles enteros.

| Valor | EFB | Píxeles |
|---|---|---|
| 100 (predeterminado) | 640 × 528 | 100 % |
| 88 | 560 × 462 | 77 % |
| 75 | 480 × 396 | 56 % |
| 63 | 400 × 330 | 39 % |
| 50 | 320 × 264 | 25 % |

El renderer ya convertía el viewport, el recorte y las copias con el tamaño
real del EFB. Solo cambia `host.cpp`. La imagen se amplía a la pantalla con
filtro lineal y se verá más suave, también el texto del HUD.

Las rutas medidas a escala 1 vuelven a la ruta general cuando el EFB es menor:
blits de LOTES y POST, caché de menú (MENU, TILES, FILA, Z2), REGION y XFB
directo. FETCH, VBO, PRESENTA, MALLAS, COPIAS y la caché de texturas siguen
activos.

### Cómo medir

1. Deja `env.txt` como en la última prueba. Usa `TUNA_SS_FETCH=1`,
   `TUNA_SS_VBO=1`, `TUNA_SS_PRESENTA=1`, `TUNA_SS_FILA=1`, `TUNA_SS_MENU=3` y
   `TUNA_SS_TILES=1`. Deja las demás pruebas en 0. Ninguna en 2.
2. Añade `TUNA_SS_RES=100` y arranca. Espera a que compilen los shaders.
   Quédate 80 s con la cámara fija en una zona y después repite 160 s el mismo
   recorrido con giros. Sal con Select + Start.
3. Copia `launcher.log` a la PC como `res100.log` antes de volver a arrancar.
4. Repite con `TUNA_SS_RES=75` y `TUNA_SS_RES=50`, en el mismo lugar.
   Comprueba `[ss-res-inicio] efb=480x396 octavos=6` en el registro.
5. En la PC:

```bash
python3 tools/rendimiento.py logs/res100.log logs/res75.log logs/res50.log
```

El informe muestra medianas por ventana de 10 s y estima qué parte del render
depende de los píxeles. Revisa también el suelo, las sombras, el desenfoque, los
ojos y el texto. Con el EFB reducido pueden aparecer líneas de un píxel entre
regiones.

## Qué hacer con el resultado

| Parte del render que depende de los píxeles | Siguiente paso |
|---|---|
| 60 % o más | La GPU y la memoria mandan. Dejar el EFB reducido como opción de rendimiento y atacar las pasadas: copias que no cierren la pasada del EFB, Z sin guardar cuando no se lee, cambios de formato sin pasada completa. |
| 30 % o menos | La CPU manda. Reducir lotes y cambios de estado: agrupar dibujos con el mismo programa y texturas, registro directo para más lotes, menos trabajo del controlador por dibujo. La resolución apenas ayuda. |
| Entre ambos | Límite mixto: atacar las dos cosas, empezando por la que tenga más milisegundos en `[ss-render]`. |

Si con `TUNA_SS_RES=50` los cuadros del juego por segundo no suben aunque el
render baje, el límite pasa al hilo del juego. El informe lo indica con «el
juego no entrega más cuadros».

## Reglas de la fase

* Un cambio a la vez. Cada cambio con su variable en `env.txt` y el valor
  anterior como predeterminado hasta medirlo en la consola.
* Medir con `tools/rendimiento.py` en el mismo lugar, con caché de shaders
  caliente y sin `TUNA_DEBUG`.
* Un cambio se queda activo si mejora los cuadros nuevos por segundo, no solo
  los milisegundos de una etapa.
* Los registros quedan en `logs/` de tu PC. `.gitignore` los excluye.
