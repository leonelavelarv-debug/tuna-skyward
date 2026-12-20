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

## Hipótesis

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
