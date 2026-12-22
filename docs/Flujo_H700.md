# Paso 4.1 · Índices de 16 bits y copias EFB en RG35XX H

## Qué se va a medir

En el paso 4 la caché de regiones de 32 × 32 y la prueba de separación
geométrica solo consultaban el vector de índices de 32 bits. Quedaba vacío
al preparar índices directos de 16 bits. El motor rechazaba lotes válidos
y repetía transferencias. Ahora ambas comprobaciones leen el formato del
cuadro en cola, incluso si la prueba ya ha cambiado de fase. La clave de
caché conserva el mismo formato. Solo se expanden los índices del lote
inspeccionado, con un máximo de 36 valores. Las verificaciones de límites,
solapamiento y dependencia entre copias siguen activas.

El instalador selecciona el modo 5. Alterna únicamente el control y los
índices directos corregidos. Mantiene la escala nativa, la reverberación,
GX en su propio hilo y el freno de un cuadro. No actives CS, MRT ni otras
comparaciones a la vez.

| Valor | Qué cambia |
|---|---|
| 0 o ausente | Perfil habitual, sin la instrumentación del paso 4. |
| 1 | Si la presentación esperó al menos 1 ms, durante seis cuadros se permite adelantar como máximo un cuadro adicional en una petición protegida. El freno vuelve a actuar al acumular dos. Puede aumentar la latencia del mando. |
| 2 | Alterna destinos de color RGBA8 de 152 × 85 y 42 × 76 en la zona de posprocesado. Mantiene la pareja textura y framebuffer hasta que se escribe de nuevo. Reserva hasta 328 KiB de píxeles adicionales más la memoria del controlador. |
| 3 | Prepara índices de 16 bits directamente. Si un lote no cabe, amplía el prefijo a 32 bits y continúa con la ruta anterior. Las dos capacidades de los vectores pueden permanecer en memoria durante la comparación. |
| 4 | Compara las tres variantes por separado con el control y registra los datos. |
| 5 | Compara el control con los índices directos en cuatro intervalos de unos diez segundos, en orden 0, 3, 3, 0. |

Los modos fijos 1 a 3 también generan registros. Las consultas de GPU de
esta prueba tienen plazo cero y se hacen en la primera copia compatible
de uno de cada 32 cuadros. Indican si el trabajo previo acabó entre dos
consultas. No miden los milisegundos puros de GPU. El tiempo de CPU y el
tiempo transcurrido se registran por separado. La instrumentación puede
influir en las cifras y se mantiene en las cuatro rutas del ensayo.

## Instalación

Se necesita SOUP01 en KNULLI con el paso 3 o 4 instalado, la copia local de
WiiCompiled con GXHILO y FRENO y la integración de Docker Desktop en WSL.
El directorio predeterminado es `/mnt/c/tuna-kart/third_party/wiicompiled-tuna`.
Si el tuyo es distinto, define `WS` en WSL. Mantén el juego cerrado durante
los cambios y deja espacio para el respaldo del ejecutable en la consola.

Desde la raíz del repositorio en WSL ejecuta

```bash
bash scripts/flujo_h700.sh iniciar KNULLI
```

Desde el paso 4 se actualizan `gl_renderer.cpp`, `ss_menu.h` y `ss_flujo.h`.
Desde el paso 3 también se integra `host.cpp`. El instalador guarda los
originales modificados en `$WS/respaldo-flujo-*`.
Se detiene si no reconoce la copia privada. Conserva la caché de Docker.
Evita regenerar el runtime privado completo para instalar este paso.

Antes del envío se comprueban las marcas del nuevo código, GXHILO, FRENO y
la reverberación. SSH solicita la clave de root. Se verifica el SHA-256 en
KNULLI y se guarda el binario anterior junto al entorno y el último registro
si existe. Anota el nombre `.flujo-XXXXXX` mostrado al final.

Usa la IPv4 actual de la consola en lugar de KNULLI si el nombre no se
resuelve. La opción `compilar` solo compila y verifica. `enviar` reintenta
la transferencia después de compilar. No uses el instalador de CS o MRT
para instalar el paso 4.

## Perfil que instala el script

El perfil de 17 líneas se conserva y se añade la última. El script retira
las opciones incompatibles de diagnóstico y deja los ajustes ajenos a la prueba.

```ini
TUNA_SS_LOTES=0
TUNA_SS_MENU=3
TUNA_SS_TILES=1
TUNA_SS_POST=0
TUNA_SS_FILA=1
TUNA_SS_PRESENTA=1
TUNA_SS_POSTFX=0
TUNA_SS_REGISTRO=0
TUNA_SS_Z2=0
TUNA_SS_FETCH=1
TUNA_SS_VBO=1
TUNA_SS_REGION=0
TUNA_SS_PACK24=0
TUNA_SS_RES=100
TUNA_SS_GXHILO=1
TUNA_SS_FRENO=1
TUNA_SS_REVERB=1
TUNA_SS_FLUJO=5
```

## Recorrido y decisión

1. Abre el juego desde Ports y llega a la zona exigente antes de empezar a contar.
2. Deja al personaje quieto y la cámara fija durante cuatro minutos sin abrir
   el menú. Cada ciclo dura unos 40 segundos en una zona con copias aptas.
   Las dos variantes registran tiempos. El control también usa índices de
   16 bits para la GPU cuando caben, pero los convierte al final.
3. Después mueve la cámara, cambia de menú y prueba la respuesta de la espada.
   Revisa sombras, transparencias, brillo y audio. Anota parpadeos o retrasos.
4. Sal con Select + Start y ejecuta la medición antes de reabrir el juego.

```bash
bash scripts/flujo_h700.sh medir KNULLI
```

El comando guarda una copia local del registro e imprime su ruta. También
puedes usar `python3 tools/analizar_flujo.py launcher.log` en el PC. El inicio
esperado contiene `[ss-flujo-inicio] modo=5`. En cada ciclo, el analizador
contrasta las dos ventanas de la variante con las dos de control. El modo
4 anterior sigue disponible manualmente y conserva ciclos de 80 segundos.

El nuevo registro `[ss-flujo-efb]` mide los mismos cuadros que `[ss-presenta]`.
`con_fila` cuenta cuadros con alguna fila agrupada y `aciertos` cuenta copias
evitadas por la caché de regiones. `color` y `color_ms` cubren todas las
copias de color, incluidas las de 32 × 32. El tiempo incluye esperas del
controlador. El valor `copias_ms` de `[ss-flujo]` solo abarca las regiones de
152 × 85 y 42 × 76. Evita sumar estos tiempos.

Solo se comparan ventanas con VSync, sin cuadros negros, con al menos 90 %
de cuadros aptos, variación máxima de 5 % en lotes e índices y 10 % en
copias por cuadro. El programa pide tres ciclos válidos, mejora de al menos
5 % en FPS nuevos y victoria en la mayoría de los ciclos, sin empeorar la
mediana de los p95. También limita el aumento de render medio y la caída
de cuadros grabados por segundo al 2 %, y la caída relativa de imágenes
nuevas por cuadro grabado al 5 %. Si no hubo permisos de adelanto, la
primera variante no puede ganar. Para la tercera se exige que al menos el
90 % de los cuadros haya usado índices directos. Ninguna opción queda
seleccionada automáticamente. En el modo 5 se requieren filas agrupadas en
al menos el 90 % de los cuadros de control y algún acierto de caché. La
variante debe conservar al menos el 95 % de la proporción de cuadros con
fila y de aciertos por cuadro. Las copias de color por cuadro solo pueden
aumentar hasta un 5 %. Comprueba siempre imagen, audio y controles.

## Volver al perfil anterior

Con el juego cerrado, para quitar el modo de prueba y conservar el binario
nuevo usa

```bash
bash scripts/flujo_h700.sh normal KNULLI
```

Para recuperar tanto el binario como el entorno anteriores usa el nombre
real del respaldo de instalación en lugar del ejemplo.

```bash
bash scripts/flujo_h700.sh restaurar KNULLI .flujo-ABC123
```
