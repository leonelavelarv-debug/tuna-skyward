# 🐟⚔️ Tuna Skyward

Zelda: Skyward Sword nativo en la **Anbernic RG35XX H** (KNULLI, PortMaster).
Se traduce solo la lógica del juego. Todo lo que es plataforma lo hace Tuna en
nativo, y la gráfica entra a la GPU de Tuna **por arriba** (recursos
precocinados y funciones GX), no por abajo (bytes de la FIFO).

Repo independiente: el cocinador viene copiado de
[Tuna](https://github.com/leonelavelarv-debug/tuna) 0.2.28. El runtime
recompilado partirá de la copia de WiiCompiled de
[Tuna Kart](https://github.com/leonelavelarv-debug/tuna-kart) (fase 2).

No contiene nada de Nintendo. Disco: **SOUP01** (Europa) o SOUE01 (EE. UU.),
limpio. El decomp solo describe el de EE. UU.: `tools/ss_puerto_simbolos.py`
lleva sus símbolos a tu disco europeo.

## Estado

| Fase | Qué | Estado |
|---|---|---|
| 0 | Inventario nativo/traducido, cocinado (U8, LZ10/11, TEX0/PLT0), RELs pre-enlazados en una ventana fija, símbolos al disco europeo | hecha, con pruebas sintéticas |
| 1 | Proyecto del traductor (`main_rels.dol` + MAP + r13/r2 + thunks) y traducción | hecha: 77 020 funciones, 0 instrucciones sin traducir |
| 2.1 | Inventario de las sustituciones nativas de WiiCompiled (hechas para MKW) y de sus variables (MKW_GADDR) en Skyward Sword | hecho con tu disco: 238 de 278 por nombre, 96 variables por referencias |
| 2.2 | Copia del runtime llevada a SOUP01 (`preparar_runtime.sh`), compilación x86 (`compilar.sh`) y arranque (`arrancar.sh`) | arranca: el juego dibuja con Tuna GX (0.5.7: aviso del Wii Remote) |
| 2.3 | Wii Remote virtual: Wii Remote + Nunchuk + Wii MotionPlus desde el mando o el teclado (`tools/runtime/ss_input.py`) | 0.6.1: el juego lo configura y recibe los espadazos |
| 2.4 | Copia de `rels.arc` a la NAND (dDyl) en el host: las lecturas asíncronas del runtime avisan antes de volver y la copia del juego se quedaba esperando | 0.6.2: funciona (llega a la pantalla del nombre) |
| 2.5 | `GXPeekZ` responde "nada delante" (el runtime no tiene la ventana del EFB en 0xC8000000 y cada lectura volcaba el estado de la CPU) | 0.6.3: funciona |
| 2.6 | Alfa del EFB en `RGB8_Z24`: copias y mezcla lo leen como 1, como la Wii (el DOF dejaba la pantalla oscura con un recuadro claro). Copia propia de `tuna_gx` dentro del runtime; el de Tuna Kart no cambia. Con F12 el registro dice el formato del EFB (`pf`) de cada lote y copia | 0.6.4: sin cambio en pantalla; 0.6.5 añade diagnóstico |
| 3.1 | Consola: `setting.txt` de la NAND sin enlaces duros (exFAT/FAT no tiene `link()`), como en Tuna Galaxy 2 | 0.7.1: funciona |
| 3.2 | Select + Start 1,5 s cierra el juego (en la consola no había forma de volver a KNULLI) | 0.7.2: funciona |
| 3.3 | Tuna GX reinterpreta el EFB al cambiar entre `RGB8_Z24` y `RGBA6_Z24` (como la Wii y Dolphin): el DOF guarda su máscara en esos bits; sin esto la escena salía en un recuadro | 0.7.3: corre en la consola (shader listo) pero el recuadro sigue |
| 3.4 | Crypto++ con lista fija de `.cpp` en el `CMakeLists.txt` de la copia: dentro de Docker con emulación ARM el `file(GLOB)` salía vacío (`No SOURCES given to target: mkw_cryptopp`) | 0.7.4: compila |
| 3.5 | Capturas de depuración de la consola (R3 con `TUNA_DEBUG=1`) en `tunaskyward/Capturas`, no en `/tmp` | 0.7.5 |
| 2–8 | runtime, GX nativa, precocinado de modelos, mandos, consola, PortMaster | ver `docs/ARQUITECTURA.md` §7 |

## Actualizar desde 0.7.5

Si ya tienes la traducción, los símbolos y el manifiesto de SOUP01, ejecuta
en WSL desde la raíz de este repositorio, con la misma variable `WS` que usaste
para compilar. No borres el volumen de Docker ni `UserData`.

```bash
bash scripts/test.sh
bash scripts/preparar_runtime.sh
bash scripts/compilar_aarch64.sh
```

La preparación comprueba los parches esenciales antes de sincronizar la copia
privada del runtime. Si cambia el código de Tuna Kart y un parche deja de
encajar, revisa el error antes de compilar. La prueba gráfica opcional
`bash scripts/test_gles.sh` usa los shaders de la copia generada y necesita
C++20, Mesa y los encabezados EGL/GLES 3.2. Se probó con Tuna Kart `72ba4d8`.

Para actualizar una consola que ya tiene `data/`, ejecuta en PowerShell
`powershell -ExecutionPolicy Bypass -File scripts\desplegar_knulli.ps1`.
Actualiza también el lanzador y `tunaskyward/configurar.sh`. Al iniciar se
ajusta `[paths].dvd_root` a la ubicación actual del disco. Los demás ajustes
y las partidas se conservan.

### Español y renderizado en H700

Al iniciar, el port pide español al juego de Wii. Usa los mensajes que ya incluye la copia europea SOUP01. Para volver al inglés añade `TUNA_SS_IDIOMA=en` a `tunaskyward/env.txt` y reinicia. Para español usa `TUNA_SS_IDIOMA=es` o quita la línea. El selector no escribe en la NAND ni cambia la región. Comprueba el título, los menús de archivo y un diálogo. La línea `[ss-lang] idioma=es SC=4` en `launcher.log` confirma la consulta del idioma.

Tras `bash scripts/preparar_runtime.sh`, la primera ejecución de `bash scripts/compilar_aarch64.sh` actualiza la traducción y el manifiesto de funciones si falta la nueva sustitución. Usa el traductor .NET y los archivos locales del disco ya preparado. No exige compilar para PC ni volver a generar texturas. Si la preparación no encuentra un símbolo de idioma confirmado, comprueba `config/SOUP01/symbols.txt` y conserva el binario anterior.

En `env.txt`, `TUNA_SS_RENDER=7` activa las tres optimizaciones por defecto. Usa `0` para comparar con las tres apagadas y el mismo idioma. También se pueden sumar los siguientes valores.

| Valor | Cambio |
|---|---|
| 1 | Usa destinos R8 o RG8 para copias de canales repetidos y reconstruye el color al muestrear. Conserva la precisión de la fuente Z24 y la ruta RGBA8 en las capturas. |
| 2 | Limita la copia previa al OR de RGB8 al recorte efectivo y evita volver al EFB entre copias compatibles consecutivas. |
| 4 | Sube índices de 16 bits cuando todos son menores que 65535. En otro caso el cuadro completo conserva índices de 32 bits. |

Cada 120 ejecuciones, `[ss-render]` muestra el tiempo medio en milisegundos del hilo de render para color, Z, XFB, reinterpretaciones y OR. El resto incluye dibujos, estado y trabajo auxiliar. El controlador puede aplazar trabajo de GPU hasta otra llamada. Las cifras ayudan a localizar esperas y no separan los tiempos puros de CPU y GPU. Los recuentos de copias se ordenan por color, profundidad y XFB. El ahorro en KiB es la diferencia teórica de datos de destino e índices acumulada en la ventana. No mide RAM disponible ni tráfico físico.

Compara el mismo recorrido con los modos 7 y 0, reiniciando entre pruebas. Revisa suelo, niebla, sombras, profundidad de campo, menús y transiciones. Compara los valores `renderizados` y `[ss-efb] render_ms` junto con `[ss-render]`. La caché de texturas y las mallas se controlan de forma independiente.

### Copias de color EFB en H700

El ajuste independiente `TUNA_SS_COPIAS=7` está activo de forma predeterminada. Para volver al comportamiento anterior añade `TUNA_SS_COPIAS=0` a `tunaskyward/env.txt` y reinicia. Conserva el mismo `TUNA_SS_RENDER` durante ambas pruebas.

| Valor que se suma | Efecto |
|---|---|
| 1 | Omite una escritura de color si otra la sustituye en la misma dirección antes de que algún lote lea el resultado. |
| 2 | Reutiliza la misma copia si coinciden destino, región, formato y conversión y el color del EFB sigue intacto. |
| 4 | Comparte estado GL entre copias consecutivas compatibles y evita restaurar dos veces el framebuffer tras un borrado. |

El análisis se limita a las primeras 128 copias de una ejecución completa. Una colisión en la tabla solo reduce las oportunidades de ahorro. Se respetan las copias persistentes, las de profundidad, la presentación, los borrados y los cambios de formato. No se reordenan dibujos. En capturas de copias, VR, ejecución parcial o HUD separado se desactivan los tres cambios.

Cada 120 ejecuciones, `[ss-copias]` indica el total de copias de color emitidas, omitidas y reutilizadas. Las agrupadas son un subconjunto de las emitidas. `plan_ms` mide el costo medio del análisis por cuadro. Las tres líneas `[ss-copia]` identifican los destinos con más tiempo acumulado. Incluyen el número de orden entre todas las copias, la región de origen, el formato, la contribución por cuadro, el promedio por ejecución y el pico en ms. Si la tabla se llena, `sin_detalle` cuenta las muestras que solo entran al total. Estos tiempos incluyen esperas del controlador.

Para comparar en la consola recorre la misma zona durante dos minutos por modo. Gira la cámara, entra y sal de un interior y abre el menú. Comprueba suelo, sombras y transiciones. Compara `[ss-efb]` p50 y p95, `[ss-render]` color, `[ss-copias]` y FPS renderizados.

### Lotes y transferencias directas en la Mali-G31

El modo predeterminado es `TUNA_SS_LOTES=7`. Para comparar, escribe `TUNA_SS_LOTES=0` en `tunaskyward/env.txt` y reinicia. Deja igual `TUNA_SS_RENDER` y `TUNA_SS_COPIAS`. El registro por etapa y la separación de lotes al cambiar el formato del EFB se mantienen en ambos modos.

| Suma | Función |
|---|---|
| 1 | Compara los bits efectivos del sampler GLES y omite las diferencias de escritura de profundidad cuando la prueba Z está apagada. Conserva programa, VAO y estados compatibles al hacer una transferencia directa. |
| 2 | Usa `glBlitFramebuffer` para la región de 152 × 85 en (336, 224) en RGBA6, con salida de formato GX 6. |
| 4 | Usa la misma ruta en los cuadros de 32 × 32 alineados en la fila 456 en RGB8. El muestreo devuelve alfa 1 con el swizzle de la textura. |

Las dos rutas de copia requieren EFB de 640 × 528, vista plana y copia sin reducción ni conversión de intensidad. Los destinos conservan direcciones independientes para no mezclar bordes, modos de repetición ni vidas útiles. Los borrados se ejecutan tras copiar. La copia de profundidad, las capturas de diagnóstico y los demás formatos siguen su ruta anterior.

En `launcher.log`, `[ss-lotes]` cuenta las transferencias y las veces que se conservó estado. Cada línea `[ss-tramo]` acompaña a una de las tres copias con mayor tiempo acumulado. Muestra las medias de lotes, triángulos y cambios de programa desde la copia anterior. `ultimo_GL_pico` es el identificador GL del último programa usado en ese tramo antes de la muestra más lenta. El identificador solo tiene sentido dentro del proceso y vale 0 si no hubo dibujos.

Los tiempos medios por llamada incluyen la selección y el enlace del destino, la preparación del estado, el envío del dibujo o blit y el cierre, incluidos los borrados. Son tiempos del hilo de render. La GPU puede terminar trabajo previo durante cualquiera de estas etapas. No se fuerza una espera para medir.

Prueba el mismo recorrido dos minutos con 7 y dos con 0. Guarda cada registro antes del siguiente inicio. Compara los FPS renderizados, `[ss-efb]` p50 y p95, `[ss-render]` y `[ss-tramo]`. Revisa sombras, transparencias y efectos de desenfoque al girar la cámara. Si solo cambia la etapa que acumula la espera y el cuadro completo no mejora, no cuentes esa diferencia como ganancia.

### Reutilización de superficies del menú

La prueba de la RG35XX H registró unos cinco minutos a 7.3 FPS con un menú abierto. No se identificó la pantalla exacta. Se usa como filtro el patrón observado de 20 copias de color, 13 de ellas de 32 × 32 en la fila 456. Otra escena puede coincidir y un menú diferente puede no coincidir. El número de copias por sí solo nunca autoriza la reutilización.

`TUNA_SS_MENU=3` es el valor predeterminado del nuevo ajuste. Para comparar, usa `TUNA_SS_LOTES=0` en ambas pruebas y cambia únicamente el valor de `TUNA_SS_MENU` en `tunaskyward/env.txt`. Reinicia tras editar el archivo.

| Valor | Comportamiento |
|---|---|
| 0 | Usa la ruta anterior y conserva las mediciones. |
| 1 | Evita invalidar el destino de 32 × 32 antes de sobrescribirlo entero. |
| 2 | Reutiliza las copias independientes con entradas idénticas en dos ejecuciones consecutivas. |
| 3 | Activa ambas optimizaciones. |

El renderizador sigue procesando los dibujos del juego, el cursor y los borrados de color y profundidad. Solo se omite la transferencia de una región si la textura de destino sigue disponible y el primer dibujo cubre la región sin necesitar el fondo. Se comparan los datos de los lotes, vértices, índices, matrices, luces, estado de píxel, programa, texturas y sus versiones. Los destinos repetidos, lecturas de otras copias del EFB, dependencias de profundidad y casos dudosos quedan fuera. La caché reserva menos de 176 KiB para las comparaciones cuando detecta el patrón. Usa referencias débiles y conserva las texturas de destino existentes. No lee píxeles de vuelta a la CPU.

Cada 120 ejecuciones revisa `[ss-menu]` en `launcher.log`. El contador `patron` indica los cuadros que coinciden. `aptas` cuenta las transferencias que pudieron compararse, `aciertos` las evitadas y `sin_prueba` las que no superaron las verificaciones. `duplicadas` cuenta las excluidas por dirección o posición repetida. `analisis_ms` es el costo medio por cuadro de la ventana. `enlace_ms` e `invalidar_ms` son tiempos de pared por cuadro coincidente, con cero si no hubo coincidencias. Incluyen posibles esperas del controlador.
Con `TUNA_SS_MENU=3` o `2`, cada línea `[ss-menu-rechazo]` resume una causa de descarte del bloque precedente de 120 cuadros. Cada intento cuenta una sola vez, en la primera comprobación que falla. `duplicada` corresponde a `duplicadas` y las demás causas a `sin_prueba`. Las copias aptas que cambiaron de contenido no son rechazos. `columnas` es una máscara hexadecimal de las regiones afectadas (bit 0 para x=0, bit 1 para x=32 y así hasta x=352). `primer_dst` y `primer_lote` muestran solo el primer caso del grupo. El lote empieza en 1 y vale 0 si se descartó antes de revisar los dibujos.

Con el ajuste predeterminado `TUNA_SS_TILES=0`, el bloque `[ss-sonda] v=1` confirma que el ejecutable incluye la medición ampliada. En los modos 2 y 3 se toma una muestra cada 30 cuadros, hasta cuatro por bloque. `patron` cuenta las muestras del filtro original, `bloqueadas` las incompatibles con la vista o el estado de preparación y `exceso` las de más de 64 copias sin XFB. Para el resto, `muestras` indica cuántos pares de `color_tiles` leer de izquierda a derecha. Por ejemplo, `30/13` indica 30 copias de color y 13 regiones candidatas de 32 × 32. No identifica la pantalla que se estaba viendo.

En esas muestras externas, `evaluadas` cuenta las regiones examinadas y `aptas` las que pasan el primer filtro. El resto se desglosa en `[ss-sonda-rechazo]`. Se usa un espacio de trabajo separado, sin actualizar entradas ni evitar copias o invalidaciones. Solo `[ss-menu] aciertos` mide la reutilización real del menú. El filtro del menú conserva el límite de 32 copias sin XFB. Los modos 0 y 1 desactivan el muestreo adicional.

Para diagnosticar en KNULLI, usa `TUNA_SS_LOTES=0` y `TUNA_SS_MENU=3`. Mantén el menú quieto 30 segundos y mueve la selección otros 30. Sal con Select + Start y guarda el registro antes de volver a iniciar. No se modifica el criterio de reutilización ni se leen píxeles de la GPU.
### Reutilización experimental durante el juego

En `tunaskyward/env.txt`, activa `TUNA_SS_TILES=1` y reinicia. Se requiere `TUNA_SS_MENU=2` o `3`. Para la prueba en la RG35XX H conserva `TUNA_SS_LOTES=0` y `TUNA_SS_MENU=3`. El valor predeterminado `TUNA_SS_TILES=0` recupera la ruta anterior.

Se añaden los cuatro patrones observados de 28, 30, 31 o 32 copias de color con 13 regiones de 32 × 32 en la fila 456 y como máximo una copia Z. Estas regiones se comparan en cuadros consecutivos. Si está activo el descarte de caras, se verifica la orientación de ambos triángulos del primer rectángulo proyectado, también en el patrón de menú. Se conserva el descarte de OpenGL ES. Ante una cara oculta o degenerada, destinos repetidos, cambios de textura o cualquier duda se ejecuta la copia. Se mantienen los dibujos del juego y los borrados de color y profundidad. Se comparte la misma reserva de comparación del menú.

Cada bloque de 120 cuadros muestra `[ss-tiles]`. El campo `modo` confirma la opción. `patron` cuenta cuadros adicionales, `aptas` las copias comparables y `aciertos` solo las transferencias realmente evitadas. `[ss-tiles-rechazo]` indica el primer filtro fallido de cada intento. El patrón de 20 copias sigue en `[ss-menu]`. La sonda excluye los patrones activos y el costo del análisis conjunto se incluye en `[ss-menu] analisis_ms`.

Con `TUNA_SS_TILES=1` se activa también `TUNA_SS_MULTIREC=1`. En los patrones adicionales se admite un cambio de registro entre dos grupos de triángulos de un lote posterior al primero. La comparación incluye la posición del cambio y los datos de ambos registros, incluidas matrices, luces, proyección y estado de píxel. La clave mantiene su límite de 12 KiB. Si el cambio ocurre dentro de un triángulo, si hay más de dos tramos o si los datos no caben, se conserva la transferencia original. Las lecturas del EFB siguen excluidas.

`[ss-multirec]` cuenta las regiones con dos registros que pasaron el filtro y las transferencias evitadas entre ellas. Estos totales ya están incluidos en `[ss-tiles]`. Para comparar contra la versión de un solo registro, añade `TUNA_SS_MULTIREC=0` en `env.txt` y reinicia sin cambiar `TUNA_SS_TILES=1`.

La prueba `TUNA_SS_PARES=1` requiere `TUNA_SS_TILES=1` y está apagada por defecto. En la sesión del 16 de diciembre no evitó ninguna transferencia en 4675 cuadros con dos escrituras. Solo en los patrones adicionales, la caché puede comparar dos escrituras de la región de 32 × 32 en (64, 456). Si los destinos son distintos, cada uno tiene su propia clave. Si el destino es el mismo, la segunda operación solo puede reutilizar el resultado comprobado de la primera. Para el siguiente cuadro solo vale el último contenido verificado. Otra escritura al mismo destino o una tercera copia de esa región impiden aplicar esta excepción. Se conserva la prueba de cobertura, textura, estado y geometría en cada operación. El almacén de claves crece en una entrada y se mantiene por debajo de 176 KiB.

En `[ss-pares]`, `mismo` y `distintos` cuentan cuadros por tipo de destino. `aptas` y `aciertos` cuentan las transferencias comparables y evitadas. Ya forman parte de `[ss-tiles]` y pueden coincidir con `[ss-multirec]`. No sumes los tres contadores. Para volver a la versión previa añade `TUNA_SS_PARES=0` en `env.txt` y reinicia. Para la comparación deja `TUNA_SS_TILES=1`, `TUNA_SS_LOTES=0` y `TUNA_SS_MENU=3` en ambas pruebas.

Compara el mismo recorrido de dos minutos con 0 y con 1. Guarda cada registro antes de reiniciar. Revisa giros, parpadeo de ojos, suelo, sombras y selección de inventario. Compara FPS renderizados y tiempos p50 y p95 de `[ss-efb]`. Un acierto evita una transferencia, pero el controlador puede trasladar la espera a otra llamada.



Para validar, abre el mismo menú durante un minuto, mueve la selección, cambia de pestaña si es posible, ciérralo y vuelve a entrar. Comprueba iconos, transparencias y cursor. Conserva el registro de cada ejecución. Compara FPS renderizados y `[ss-efb]` p50 y p95 en el mismo menú. Un número alto de aciertos no demuestra por sí solo una mejora de FPS.

### Comparación de copias de posprocesado en la RG35XX H

En `tunaskyward/env.txt`, `TUNA_SS_POST=0` conserva el shader original y es el valor predeterminado. Con `1` se usa `glBlitFramebuffer` solo para copias directas de 600 × 340 o 608 × 340 desde (0, 58) en el EFB de 640 × 528 con formato 4 y píxel 1, sin reducción ni intensidad. El muestreo conserva alfa opaco y se mantienen los borrados. Con `2` se empieza con el shader y se cambia de ruta al terminar cada bloque de 120 cuadros que contenga esas copias. Ambas rutas comparten el almacenamiento RGBA8 en la comparación.

Para comparar, usa `TUNA_SS_POST=2` con `TUNA_SS_LOTES=0`, `TUNA_SS_MENU=3`, `TUNA_SS_TILES=1`, `TUNA_SS_MULTIREC=1` y `TUNA_SS_PARES=0`. Reinicia y mantén la misma zona y cámara durante dos minutos. Gira después para comprobar suelo, sombras, desenfoque y colores. Sal con Select + Start y guarda `launcher.log`. Si aparecen defectos, vuelve a `TUNA_SS_POST=0` y reinicia.

En `[ss-post]`, `ruta=0` indica shader y `ruta=1` indica blit. `w600` y `w608` cuentan las copias detectadas por ancho. `blits` cuenta las realmente transferidas por la ruta directa. Ignora bloques sin copias y compara cargas y recuentos similares. `cuadro_ms` mide solo el tiempo de CPU dentro de esas copias por cuadro y puede incluir esperas por trabajo anterior. Evalúa también el render completo de `[ss-render]`, el p95 de `[ss-efb]` y los FPS renderizados.

### Agrupar copias de 32 × 32 en la RG35XX H

La sesión con POST alternado mostró menos de 1 ms de diferencia media en el tramo estable y peores p95 con blit en cuatro pares consecutivos del tramo variable. Deja `TUNA_SS_POST=0` durante esta prueba. Se conserva el shader y la resolución.

En `tunaskyward/env.txt`, usa `TUNA_SS_LOTES=0`, `TUNA_SS_MENU=3`, `TUNA_SS_TILES=1`, `TUNA_SS_MULTIREC=1` y `TUNA_SS_PARES=0`. El ajuste `TUNA_SS_FILA=0` conserva el orden original y es el valor predeterminado. Con `1` se agrupan las regiones independientes. Con `2` se empieza en el orden original y se alterna al cerrar cada bloque de 120 cuadros que incluya el patrón de juego. El patrón específico del menú queda fuera.

En la fila y=456 se terminan los dibujos independientes antes de copiar sus regiones a los destinos. Los borrados se aplican al cerrar el grupo. Se conservan los órdenes relativos de dibujos, copias y borrados. La agrupación se detiene si un dibujo lee un destino pendiente o puede tocar una región anterior, cambia el formato, se repite una región o destino, hay una marca de escena o una copia protegida. El plan tiene capacidad para 12 regiones y 64 operaciones, sin crear texturas adicionales.

En `[ss-fila]`, `ruta=0` indica el orden normal y `ruta=1` permite la agrupación. `aptos` cuenta cuadros con el patrón, `grupos` las secuencias agrupadas y `copias` sus regiones. `emitidas` excluye los aciertos de la caché. `borrados` cuenta solicitudes conservadas, `lecturas` y `cruces` indican límites de agrupación. Los conteos no equivalen a cambios de framebuffer evitados.

El plan compara solo los tres bits de formato de BP 0x43, igual que la conversión del EFB. Cada dibujo conserva el registro original. Se mantienen los límites por lecturas de destinos pendientes, solapamiento, borrados y cambios de formato. La sesión del 16 de diciembre a las 22:41 tuvo 2760 cuadros aptos en la ruta activa sin formar grupos. Ese registro no identificaba qué condición lo impedía.

Con `ruta=1` y cuadros aptos, `[ss-fila-plan]` detalla el resultado por bloque. `intentos` cuenta inicios de grupo y `sin_previo` las copias sin dibujo inmediatamente anterior que no iniciaron un intento. `mixtos` cuenta grupos con diferencias en los bits superiores y `bits` muestra la máscara decimal acumulada. De esos grupos, `recuperados` cuenta los que habrían quedado sin agrupar desde el mismo punto con la comparación anterior. Cada intento fallido registra una causa, desde `formato` hasta `corta`. Su suma más `grupos` debe coincidir con `intentos`. Si `grupos=0`, no atribuyas las diferencias de rendimiento a la agrupación.

En la sesión de las 23:08, el plan rechazó 21600 intentos por posible cruce y 1800 por cambio de formato. Si el recorte y el viewport son demasiado amplios para demostrar separación, ahora se proyectan los vértices de los lotes ortográficos de hasta 36 índices. Solo se agrupan al demostrar separación horizontal respecto a todas las regiones pendientes, con un margen de 0.4 píxeles hasta el centro de muestra más próximo. Se respetan la matriz y el registro de cada vértice. Las lecturas de destinos pendientes, un posible solapamiento o la falta de información conservan la barrera. Esta comprobación solo se realiza en la ruta experimental.

En `[ss-fila-geo]`, `separados` cuenta dibujos en los que la geometría demostró separación. `solapados` cuenta intervalos horizontales que podrían tocar otra región, y `sin_prueba` cuenta los dibujos que no se pudieron verificar. Si hay solapamientos, `primer_x` indica la columna pendiente en píxeles y `min_x` y `max_x` dan los extremos proyectados del primer caso. Un dibujo separado aún puede ir seguido de una barrera. Para confirmar la agrupación consulta `grupos` y `emitidas` en `[ss-fila]`. Los ajustes de la versión previa siguen vigentes.

Tras reiniciar, mantén una zona fija unos 30 segundos y repite el mismo recorrido con giros durante dos minutos. Vigila ojos, caras, suelo, sombras y transparencias. Cierra con Select + Start y conserva el registro. Compara el render completo y el p95 de bloques similares, con atención a los que tengan pocos aciertos de `[ss-tiles]`. Para volver al orden original pon `TUNA_SS_FILA=0` y reinicia.

### Conversión RGB8 y RGBA6 en el mismo framebuffer

En la RG35XX H, FILA 3 formó 2020 grupos en 1920 cuadros activos. En los bloques con pocos aciertos de caché, el tiempo de las copias de color bajó unos 9.85 ms por cuadro, mientras el de las conversiones subió 8.47 ms. El hilo puede esperar trabajo de la GPU en distintas llamadas. El ahorro neto observado de 0.70 ms es pequeño y la carga varió entre bloques.

Para probar la conversión sin intercambiar texturas, deja `TUNA_SS_EFB=3`, `TUNA_SS_FILA=1`, `TUNA_SS_POST=0`, `TUNA_SS_MENU=3`, `TUNA_SS_LOTES=0` y `TUNA_SS_TILES=1`. Fijar FILA evita alternar dos pruebas a la vez. Reinicia después de cambiar `env.txt`.

| TUNA_SS_FETCH | Comportamiento |
|---|---|
| 0 | Predeterminado. Conserva la conversión con textura auxiliar. |
| 1 | Convierte en el mismo destino cuando pasa la prueba de inicio. |
| 2 | Empieza con el método anterior. Alterna cada bloque de 120 cuadros con conversiones aptas si la prueba tuvo éxito. |

Se requiere el bit 1 de EFB (valores 1 o 3) y vista plana sin capturas ni depuración. Se comprueban por nombre exacto las variantes coherentes de color [EXT](https://registry.khronos.org/OpenGL/extensions/EXT/EXT_shader_framebuffer_fetch.txt) y [ARM](https://registry.khronos.org/OpenGL/extensions/ARM/ARM_shader_framebuffer_fetch.txt). La prueba de arranque convierte una superficie RGBA8 de 16 × 16 en ambos sentidos y comprueba los bytes. Las dos lecturas de 1 KiB por variante se hacen durante la inicialización. Si la extensión no está disponible o el programa falla, se conserva el método anterior.

En `[ss-fetch-inicio]`, `prueba=1` identifica una variante validada. Si aparece `api=ninguna`, no hay comparación válida. En `[ss-fetch]`, `ruta=0` es el control y `ruta=1` la lectura en el mismo destino. `aptas` y `directas` cuentan conversiones, no cuadros. Repite giros y movimiento en la misma zona dos minutos y comprueba brillo, colores, profundidad de campo y sombras. Compara bloques de carga similar, el tiempo de render completo, el p95 y los FPS renderizados. Si aparecen defectos, fija `TUNA_SS_FETCH=0` y reinicia.

### Medir presentaciones repetidas en la RG35XX H

Con el driver ARM de la G31, FETCH pasó la validación. En 13 pares de bloques de 120 cuadros con cuatro conversiones por cuadro, el tiempo medio del render pasó de 96.94 a 90.51 ms. Los bloques de FPS del host no coinciden con los de FETCH. Para medir la presentación, deja una sola variante de FETCH durante toda la prueba.

Con el juego cerrado, fija `TUNA_SS_FETCH=1`, `TUNA_SS_FILA=1`, `TUNA_SS_POST=0` y `TUNA_SS_PRESENTA=2` en `tunaskyward/env.txt`. Mantén VSync. Comprueba que aparezca `api=ARM prueba=1` en la G31. Si ves fallos de color, vuelve a `TUNA_SS_FETCH=0` y reinicia.

| TUNA_SS_PRESENTA | Acción |
|---|---|
| 0 o ausente | Conserva la presentación habitual y apaga la medición adicional. |
| 1 | Espera al productor antes de volver a presentar una imagen sin cambios. |
| 2 | Alterna cada ventana del host de unos 10 s. Empieza con la ruta habitual (0). |

La ruta 1 espera la señal de cuadro preparado hasta 8 ms por vuelta. Tras cada espera vuelve a consultar los eventos y el mando. Deja de esperar al cumplirse 32 ms desde el último intercambio. Esos umbrales no limitan el tiempo de render, del controlador o del sistema. Se excluyen las pantallas negras, los cambios de ventana, las capturas, la depuración, el arranque sin imagen y los cuadros nuevos. Sin VSync queda el comportamiento original.

En `[ss-presenta]`, compara `fps` (cuadros nuevos visibles enviados por segundo) y `p95_ms` (intervalo entre envíos nuevos tras SwapWindow, redondeado a ms). El valor 1001 agrupa intervalos de más de un segundo. Si `intervalos=0` el percentil no es válido. Se omiten intervalos que cruzan un cambio de bloque o una pantalla negra. `repetidas` y `negras` cuentan los demás intercambios. `espera_ms` acumula el tiempo de espera de la ventana. El contador general de pantalla puede bajar.

Compara al menos un minuto con cámara fija y dos minutos repitiendo giros en una misma zona. Excluye cargas y ventanas con pantallas negras. Comprueba la respuesta de los controles, los fundidos y Select + Start. Mantén la ruta 1 solo si mejora la entrega de cuadros nuevos sin empeorar los intervalos largos ni los controles. Para revertir, fija `TUNA_SS_PRESENTA=0` y reinicia.

### Comparar la invalidación de destinos de posprocesado

En la prueba de PRESENTA en la RG35XX H, las ventanas 9 a 54 dieron 9.07 y 9.20 cuadros nuevos por segundo. La media de los p95 de intervalo pasó de 139.35 a 132.26 ms. Se registraron 2,182 y 800 presentaciones repetidas en unos 231 s por ruta. Las escenas cambiaron y los FPS variaron poco. Para la siguiente comparación se fija `TUNA_SS_PRESENTA=1` si los controles y fundidos funcionan bien. También se puede fijar en 0.

En `tunaskyward/env.txt` deja `TUNA_SS_FETCH=1`, `TUNA_SS_FILA=1`, `TUNA_SS_POST=0` y `TUNA_SS_LOTES=0`. Añade `TUNA_SS_POSTFX=2` y reinicia. POST y POSTFX son opciones distintas.

| TUNA_SS_POSTFX | Comportamiento |
|---|---|
| 0 o ausente | Conserva la invalidación habitual. |
| 1 | Omite el aviso de descarte en las copias compatibles. |
| 2 | Compara las dos rutas en ventanas de unos 10 s, en el orden 0, 1, 1, 0. Se desactiva si PRESENTA también alterna. |

La ruta 1 omite únicamente la llamada a `glInvalidateFramebuffer` del destino de color cuando el shader lo va a sobrescribir por completo. Conserva la copia, el formato, el filtro y el borrado posterior del EFB. Se limita a las combinaciones observadas con origen (336, 224) en el EFB de 640 × 528, con regiones de 152 × 85, 42 × 76, 84 × 152 o 85 × 152. Se excluyen las transferencias por blit, profundidad, XFB, capturas de copias, HUD separado, ejecuciones parciales y VR.

La línea `[ss-postfx]` y la línea `[ss-presenta]` anterior describen la misma ventana. En POSTFX, `aptas` cuenta copias y `evitadas` cuenta avisos omitidos. En la ruta 1 deben coincidir. `enlace_ms` mide la preparación y el enlace del destino y `aviso_ms` el tramo hasta terminar el aviso o saltarlo. Ambos forman parte de `copias_ms`, el tiempo en copias seleccionadas por cuadro. `render_ms` incluye todo el render. Estas llamadas pueden acumular esperas previas del controlador. Eliminar el aviso también puede aumentar el tráfico de memoria.

Prueba 80 s con cámara fija y 160 s repitiendo el mismo recorrido. Descarta cargas y ventanas sin copias aptas. Compara los FPS nuevos y p95 de PRESENTA, el tiempo de render y la carga media de lotes. Comprueba brillo, desenfoque y sombras. Si empeora la imagen o el rendimiento, vuelve a `TUNA_SS_POSTFX=0` y reinicia.

### Registro de dibujo compartido en la Mali-G31

En la prueba de POSTFX, 16 pares de ventanas con un máximo de 5 % de diferencia entre los promedios de lotes dieron 9.09 y 9.11 FPS nuevos. La media del p95 del intervalo fue de 128.38 y 128.56 ms. La mejora de las copias no se sostuvo en el render completo. Conviene dejar `TUNA_SS_POSTFX=0`.

En la RG35XX H, el shader de vértices usa texturas para consultar el registro de dibujo y después leer las matrices. Cuando todos los vértices de un lote pertenecen al mismo registro, el motor puede enviarlo una sola vez mediante el uniforme que ya usaba para indicar el primer vértice. El bit alto marca el registro directo. Al añadir un dibujo con otro registro se desactiva el atajo para todo el lote. Las texturas de datos siguen disponibles para los lotes mixtos. La ruta SSBO conserva su código anterior.

| TUNA_SS_REGISTRO | Comportamiento |
|---|---|
| 0 o ausente | Shader original y caché habitual. |
| 1 | Registro directo en los lotes aptos. |
| 2 | Compara las dos rutas en ventanas de unos 10 s con orden 0, 1, 1, 0. |

Usa `TUNA_SS_LOTES=0`, `TUNA_SS_MENU=3`, `TUNA_SS_TILES=1`, `TUNA_SS_POST=0`, `TUNA_SS_FILA=1`, `TUNA_SS_FETCH=1`, `TUNA_SS_PRESENTA=1`, `TUNA_SS_POSTFX=0` y `TUNA_SS_REGISTRO=2`. El modo 2 se desactiva si POSTFX, PRESENTA, FETCH, POST o FILA también valen 2. Comprueba `[ss-registro-inicio] modo=2 vstex=1`.

Los modos 1 y 2 comparten una caché aparte, `shaders-vstex-registro.bin`. Recorre la zona una vez, cierra con Select + Start y vuelve a abrir para medir. En la segunda sesión conserva la cámara fija unos 80 s y repite giros y movimiento durante 160 s en la misma zona. Revisa suelo, sombras, personajes y menús. Si aparecen defectos, vuelve a `TUNA_SS_REGISTRO=0` y reinicia. La caché original se conserva.

En cada ventana, compara `[ss-registro]` con la línea `[ss-presenta]` de la misma ventana. Los contadores de lotes e índices son totales. Divide entre `cuadros` para comparar cargas. `aptos` cuenta lotes de un solo registro y `directos` los enviados por uniforme. `indices_aptos` mide el alcance potencial en índices de dibujo. Un vértice puede repetirse, por lo que esta cifra no mide lecturas físicas de la GPU. Las dos rutas del modo 2 usan el mismo shader con una condición adicional. Si hay mejora, conviene contrastarla con el modo 0 antes de activarla por defecto.

### Regiones de color con dos copias de profundidad

`TUNA_SS_Z2=0` conserva el comportamiento anterior y es el valor predeterminado. El modo 1 amplía la reutilización a cuadros con exactamente 31 copias de color, 13 regiones pequeñas y dos copias de profundidad. Se mantienen ambas copias Z. Antes de aprovechar una región se comprueban sus dependencias, los destinos repetidos y la continuidad entre cuadros.

Para comparar usa `TUNA_SS_Z2=2`, `TUNA_SS_MENU=3`, `TUNA_SS_TILES=1`, `TUNA_SS_FILA=1`, `TUNA_SS_LOTES=0`, `TUNA_SS_POST=0`, `TUNA_SS_FETCH=1`, `TUNA_SS_PRESENTA=1`, `TUNA_SS_REGISTRO=0` y `TUNA_SS_POSTFX=0`. Si REGISTRO, PRESENTA, POSTFX, FETCH, POST o FILA valen 2, se desactiva la comparación Z2. Comprueba `[ss-z2-inicio] modo=2`.

Repite el recorrido lento y permanece unos 160 s en la misma zona. Revisa ojos, sombras y suelo al girar y al regresar. Si hay defectos vuelve a `TUNA_SS_Z2=0` y reinicia. La secuencia de rutas 0, 1, 1, 0 solo avanza en ventanas de unos 10 s con al menos un cuadro del patrón. En `[ss-z2]`, `patron` cuenta esos cuadros, `aciertos` las copias de color evitadas por reutilización y `grupos` las filas agrupadas. Las medias de `lotes` y `render_ms` corresponden solo al patrón. Compara los FPS y el p95 de `[ss-presenta]` en ventanas de carga similar y alta proporción de cuadros del patrón.

### Reutilizar vértices de mallas en la RG35XX H

En la sesión del 17 de diciembre a las 11:22, Z2 evitó 254 copias en 155 cuadros de prueba. Solo cuatro ventanas registraron el patrón. El promedio de lotes por cuadro varió entre 309 y 813, así que la diferencia de FPS puede depender de la escena. Los últimos 32 bloques de mallas registraron una media de 4.51 MiB de vértices por cuadro después de compactar.

`TUNA_SS_VBO=0` mantiene la subida completa predeterminada. El modo 1 permite conservar vértices en cada uno de los cuatro búferes existentes. El modo 2 alterna control y prueba en ventanas de unos 10 s con orden 0, 1, 1, 0. Usa `TUNA_SS_Z2=0`, `TUNA_SS_REGISTRO=0`, `TUNA_SS_POSTFX=0`, `TUNA_SS_PRESENTA=1`, `TUNA_SS_FETCH=1`, `TUNA_SS_FILA=1`, `TUNA_SS_POST=0`, `TUNA_SS_LOTES=0`, `TUNA_SS_MENU=3` y `TUNA_SS_TILES=1`. Si otra prueba de la lista Z2, REGISTRO, POSTFX, PRESENTA, FETCH, FILA o POST vale 2 se desactiva la comparación VBO.

Solo se conserva una malla compactada por lote con el mismo propietario de índices, tamaño y posición física en el búfer. Cambiar de versión de lista crea otro propietario. Se conservan las comprobaciones de sincronización del renderer, el orden de dibujo y las direcciones originales en CPU para validar las copias del EFB. Se requiere un cuadro de al menos 256 KiB, mallas de al menos 4 KiB y un máximo de 512 candidatas. Si faltan datos, el búfer debe crecer o falla el mapeo se usa la subida completa. No se reserva un VBO adicional.

Comprueba `[ss-vbo-inicio] modo=2`. Mantén la misma cámara unos 80 s y repite giros y desplazamientos otros 160 s. Revisa suelo, personajes y sombras al cambiar de zona. Si hay defectos, vuelve a `TUNA_SS_VBO=0` y reinicia. En `[ss-vbo]`, `ruta` indica lo solicitado y `prueba` cuántos cuadros usaron esa configuración, incluido cualquier retorno a la subida completa. `parciales` cuenta mapeos completados y `aciertos` cuenta mallas conservadas. Las cifras de KiB, tiempos, lotes e índices son medias por ejecución. `ahorro_KiB` mide escrituras evitadas por el código, el driver podría realizar otras transferencias. Compara `subida_ms`, `render_ms`, FPS y p95 de `[ss-presenta]` con carga semejante. La preparación puede ir adelantada al cambiar de ventana. El mapeo podría costar más que la subida original.

### Limitar las conversiones de formato a la región usada

En la sesión del 17 de diciembre a las 12:23, VBO redujo la subida de 7.40 a 5.15 ms en 27 pares de ventanas con lotes, índices y tamaño de vértices comparables (±5 %). Los FPS nuevos pasaron de 9.20 a 9.23. Para la siguiente medición conserva `TUNA_SS_VBO=1` si no has visto defectos de geometría.

La prueba REGION conserva las dimensiones del EFB y los destinos de cada copia. Con FETCH validado en vista plana a 640 × 528, examina los pasos RGB8 → RGBA6 → RGB8 dentro del cuadro. Considera los límites de dibujo, la región de cada copia y los borrados. Añade dos píxeles de margen. Solo limita las dos conversiones si la región ocupa como máximo la mitad del EFB. Al volver a RGB8 restaura el alfa a 255 con una escritura enmascarada. Las secuencias largas, incompletas, con marcadores o formatos intermedios desconocidos mantienen la conversión completa.

- `TUNA_SS_REGION=0` mantiene la ruta habitual y es el valor predeterminado.
- `TUNA_SS_REGION=1` permite las conversiones parciales en los casos admitidos.
- `TUNA_SS_REGION=2` compara ambas rutas en ventanas de unos 10 s con orden 0, 1, 1, 0. La secuencia avanza cuando existe al menos un par apto. VBO, Z2, REGISTRO, POSTFX, PRESENTA, FETCH, FILA y POST no deben estar en modo 2 a la vez que REGION.

Para medir conserva FETCH=1, PRESENTA=1, VBO=1, FILA=1, MENU=3 y TILES=1. Deja POST, LOTES, Z2, POSTFX y REGISTRO en 0. Comprueba `[ss-region-inicio] modo=2`. Mantén una zona fija 80 s y repite los mismos giros y desplazamientos durante 160 s. Revisa brillo, desenfoque, sombras, transiciones y bordes de pantalla. Si ves defectos vuelve a `TUNA_SS_REGION=0` y reinicia.

En `[ss-region]`, `cambios` cuenta las conversiones, `pares` los ciclos aptos y `recortes` los ciclos optimizados. `pixeles` es el área de conversión evitada por cuadro, sin descontar el trabajo de restaurar el alfa. Los lotes, índices y tiempo de render son medias por cuadro. Compara los FPS y el p95 de `[ss-presenta]` en ventanas con carga y pares por cuadro similares. La restauración del alfa puede anular parte del ahorro. Una ventana con cero pares no permite evaluar el cambio.

### Probar PACK24 en las conversiones RGB8 y RGBA6

En el registro del 17 de diciembre a las 22:01, REGION detectó cero pares aptos en 26 057 cambios de formato durante 77 ventanas. Las dos rutas nunca se alternaron. Para esta prueba usa `TUNA_SS_REGION=0`, `TUNA_SS_FETCH=1`, `TUNA_SS_VBO=1` y `TUNA_SS_PACK24=2`. Mantén PRESENTA y FILA en 1, MENU en 3, TILES en 1 y Z2, REGISTRO, LOTES, POST y POSTFX en 0.

El shader alternativo usa `packUnorm4x8` y `unpackUnorm4x8` para redistribuir 24 bits de color mediante máscaras y desplazamientos. Convierte toda la superficie sin cambiar la resolución, los canales guardados en las texturas ni las copias de profundidad. Conserva el programa original de FETCH. Solo se prueba el alternativo si FETCH está activo y verificado al iniciar. Se comprueban 256 píxeles en ambos sentidos en un destino de 16 × 16. Si falla la validación continúa el programa anterior. El modo 2 requiere que ninguna otra prueba esté alternando.

| TUNA_SS_PACK24 | Comportamiento |
|---|---|
| 0 o ausente | Conversión anterior. |
| 1 | Usa la variante empaquetada cuando pasa el control. |
| 2 | Compara las dos rutas en ventanas de unos 10 s con secuencia 0, 1, 1, 0. Solo avanza si hubo conversiones. |

Verifica `[ss-pack24-inicio] modo=2` y `prueba=1`. Cada línea `[ss-pack24]` cuenta los cambios a RGBA6 en `a6`, a RGB8 en `a8` y el total hecho con el shader alternativo en `empaquetadas`. Con ruta 1 el último debe igualar la suma de los dos anteriores. Los lotes, índices y milisegundos de render son medias por cuadro. Compara FPS y p95 de `[ss-presenta]` entre ventanas de carga similar y con el mismo número de cambios por cuadro. Mantén la primera zona al menos 120 s y repite el recorrido en la segunda. Revisa sombras, colores, brillo y transiciones. Si aparece algún defecto devuelve PACK24 a 0 y reinicia.

En el banco de pruebas de Mesa con FETCH disponible, `SS_ALL_COLORS=1 SS_REQUIRE_FETCH=1 bash scripts/test_gles.sh` comprueba los 16 777 216 valores RGB en ambas direcciones. Esta prueba exhaustiva solo se ejecuta en el banco de pruebas.

### Agrupar destinos de 32 × 32 en la Mali-G31

La [prueba MRT para H700](docs/MRT_H700.md) agrupa hasta cuatro destinos por
dibujo en filas independientes. Queda apagada por defecto. En una instalación
SOUP01 con XFB, desde WSL usa `bash scripts/mrt_h700.sh iniciar` para actualizar
la copia privada, compilar e instalar la prueba. Después de salir desde Ports,
`bash scripts/mrt_h700.sh medir` compara imágenes nuevas y tiempos de cuadro.
La guía explica cómo volver al respaldo y medir Z2 por separado.

### Copias de posprocesado por cómputo

La [prueba CS para H700](docs/CS_H700.md) escribe en hasta cuatro texturas
RGBA8 por envío y mide la espera y el trabajo de los hilos de preparación y
dibujo. Con el juego cerrado, ejecuta en WSL `bash scripts/cs_h700.sh iniciar`.
Después del recorrido, sal del juego y ejecuta `bash scripts/cs_h700.sh medir`.
El instalador desactiva MRT y LOTES para aislar la comparación.

### Paso 9 · Datos de vértices y píxeles en H700

El [ensayo de datos de GPU](docs/Datos_H700.md) mide si separar los estados
de cada etapa y reducir los identificadores por vértice a 16 bits mejora
los FPS reales. En WSL, `bash scripts/datos_h700.sh iniciar KNULLI` aplica
el perfil de 17 ajustes con `TUNA_SS_FLUJO=11`. Usa la IPv4 si falla el
nombre de la consola. El modo diario conserva la ruta habitual.

### Paso 8 · Preparación de cuadros GX en H700

La [guía de preparación](docs/Preparacion_H700.md) describe el ensayo de
`TUNA_SS_FLUJO=10`. Compara el perfil habitual con la preparación anticipada
y la reutilización de estados. Mantiene el freno de un cuadro, la resolución
al 100 % y las rutas habituales de EFB y XFB. Usa el script
`scripts/preparacion_h700.sh` para instalar, medir y volver al perfil diario.

### Paso 7 · Presentación y copias EFB en H700

La [guía de salida](docs/Salida_H700.md) resume los 39 ciclos del paso 6.1
y explica la comparación entre la ruta habitual, EFB directo, XFB directo
y ambas rutas juntas. El instalador experimental se ejecuta en WSL con
`bash scripts/salida_h700.sh iniciar KNULLI`. Activa `TUNA_SS_FLUJO=9`.
Usa `medir` para leer el registro y `normal` con el juego cerrado para
volver al perfil diario.

### Paso 6.1 · Copias directas desde el EFB en H700

La [guía del paso 6.1](docs/EFB_directo_H700.md) explica la comparación de
las copias de 152 × 85 y 42 × 76 usando el color del framebuffer actual.
Con la copia del paso 6 lista y el juego cerrado, ejecuta en WSL
`bash scripts/efb_directo_h700.sh iniciar KNULLI`. El instalador configura
`TUNA_SS_FLUJO=8`. Desde el menú, ejecuta en WSL
`bash scripts/efb_directo_h700.sh medir KNULLI`. Continúa con la prueba
larga solo si se valida la copia directa. Tras salir del juego, repite
la medición y vuelve al perfil de uso diario con
`bash scripts/efb_directo_h700.sh normal KNULLI`.

### Paso 5 · Preparación anticipada de GX en H700

La [guía del paso 5](docs/Sincronia_H700.md) explica cómo medir el tiempo de
espera entre GX y el render y las llamadas de la copia EFB de 152 × 85.
Con el juego cerrado y la copia del paso 4.1, ejecuta desde WSL
`bash scripts/sincronia_h700.sh iniciar KNULLI`. El perfil de 17 ajustes
se prueba con `TUNA_SS_FLUJO=6`. Tras jugar, usa
`bash scripts/sincronia_h700.sh medir KNULLI` para comparar las dos rutas.

### Paso 4.1 · Índices directos y copias EFB en H700

La [guía del paso 4.1](docs/Flujo_H700.md) compara el perfil habitual con
los índices directos de 16 bits y comprueba la agrupación de las copias EFB.
Con SOUP01 y la copia local del paso 3 o 4 ya preparada, usa en WSL
`bash scripts/flujo_h700.sh iniciar KNULLI`. El instalador fija `TUNA_SS_FLUJO=5`.
Después de salir del juego, ejecuta `bash scripts/flujo_h700.sh medir KNULLI`.
El script verifica que el nuevo binario conserve GXHILO, FRENO y reverberación.

### Presentar directamente desde el EFB

En la prueba del 17 de diciembre a las 22:58, PACK24 se activó en 8,416 de 16,391 conversiones. En ocho pares adyacentes con cuatro conversiones por cuadro y hasta 5 % de diferencia en lotes e índices se midieron 8.76 FPS con la ruta habitual y 8.65 con PACK24. Para aislar la siguiente prueba, deja PACK24 y REGION en 0.

`TUNA_SS_XFB=0` conserva la presentación habitual y es el valor predeterminado. El valor 1 usa el EFB directamente cuando la copia de pantalla cierra el cuadro a escala nativa. El valor 2 alterna en bloques de unos diez segundos con la secuencia habitual, directa, directa, habitual. Desactiva otras comparaciones simultáneas. Si falla el shader, sigue la presentación habitual.

En cada repetición se usa el mismo rectángulo visible. Antes de modificar el EFB en el cuadro siguiente, el renderer ejecuta el borrado pendiente. Si ese cuadro carece de una nueva copia de pantalla, primero guarda la imagen anterior. Las copias intermedias, las texturas y las dimensiones del juego se conservan.

Con una instalación SOUP01 existente, cierra el juego. Después de compilar, ejecuta este comando en PowerShell desde la raíz del proyecto. También sirve para repetir solo el envío.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\desplegar_xfb.ps1
```

Windows intenta conectar a `KNULLI` por SSH y, si el puerto 22 no responde, prueba Samba. Si ambos fallan, pide la IP actual. También puedes indicar `-IP 192.168.68.110` si esa es la dirección de la consola. Introduce la contraseña de root en la terminal cuando se solicite. El script no guarda la clave. Si la conexión expira antes del aviso de contraseña, revisa la dirección, la red y los servicios de KNULLI.

Para enviar solo por SSH desde WSL puedes usar `bash scripts/desplegar_xfb_ssh.sh 192.168.68.110 2`. Ambos métodos comprueban el SHA-256 antes de reemplazar el binario, respaldan env.txt y configuran FETCH, VBO y PRESENTA en 1, REGION y PACK24 en 0 y XFB en el modo pedido. El modo de prueba es 2. Para volver a la presentación habitual usa `-Modo 0` en PowerShell o cambia el último argumento de WSL a 0.

El despliegue completo con `scripts\desplegar_knulli.ps1` también solicita la clave al usar una ruta de red. Para usar una sesión de Samba ya abierta indica `-UsarSesion`. Las rutas locales de microSD no piden contraseña.

Busca `[ss-xfb-inicio] modo=2 shader=1`. En `[ss-xfb]`, compara `aptas`, `directas` y `guardadas`. Si no hay copias aptas, la prueba permanece en el mismo paso. Compara los FPS de imágenes nuevas y p95 de `[ss-presenta]` con lotes e índices similares. Recorre dos zonas durante dos minutos cada una y comprueba bordes, pausas y fundidos.

### Caché de programas GLES

Al abrir una caché válida y con permiso de escritura, `[ss-shaders] modo=anexar` indica que solo se guardarán programas nuevos. Las entradas truncadas u obsoletas provocan la reconstrucción con los programas aceptados por el controlador. El compilador publica el programa antes de escribir en disco. La ruta de compilación síncrona todavía puede tardar al encontrar un shader nuevo.

### Recuadro en la pantalla de título

En el cuadro 1250 la escena aún está completa en la copia 20. Antes del
tercer lote de alfa el fondo ya es negro fuera del área de trabajo. La
copia 27 aporta aproximadamente un 40 % de la imagen al mezclar. Solo la
esquina restaurada a partir de la copia 21 conserva el brillo completo.

Esta revisión implementa `GX_LO_OR` para RGB8 en la copia privada de
Tuna GX. Conserva los bits del color al combinar la máscara y usa la
profundidad de la textura Z para calcular la niebla cuando está activa.
La operación toma una instantánea por dibujo, con un coste de memoria
que queda por medir en la Mali. Los polígonos superpuestos dentro del
mismo dibujo comparten esa instantánea. Los programas para componer
cuadriláteros de copias del EFB sin prueba Z se preparan antes de usarlos.
La caché de shaders anterior se regenera por el cambio de clave.

La prueba de la RG35XX H confirmó que el dibujo tras la copia 23 usa
`or8 1 ztex a fog 4`. Falta verificar visualmente el resultado. Con
`TUNA_DEBUG=1`, L3 cambia de vista y R3 toma una captura sin enviar esos
clics al juego. Comprueba el cielo a ambos lados del logotipo y al
abrir el menú. Para medir los FPS, vuelve a arrancar con la depuración
desactivada y espera a que se carguen los shaders.

### Triángulos claros en el suelo

La niebla de la vista normal toma la profundidad de cada fragmento
(`gl_FragCoord.z`). Interpolar la profundidad ya dividida por W podía
cubrir un triángulo entero con el color de la niebla al cruzar la cámara.
Los efectos que escriben Z siguen usando `gl_FragDepth`.

`bash scripts/test_gles.sh` comprueba un piso con seis posiciones del
borde cercano y tres distancias, tanto con SSBO como con la ruta de
texturas de datos de la Mali. En la consola, camina desde la chimenea
hacia la mesa y vuelve junto a la pared. Comprueba que se vea el piso
entre las piedras y que la niebla a distancia se conserve.

### Geometría en H700

Con `TUNA_SS_MALLAS=1` (predeterminado) Tuna compacta listas de triángulos
que se repiten con los mismos datos y sin cambios de registros. Compara el
vértice completo, incluidas normales, color, matrices y UV. Mantiene el
orden de los triángulos y no mezcla listas distintas. El cuadro conserva
sus índices aunque se invalide la entrada de caché.

La compactación se intenta a partir del tercer acierto de la lista y procesa
como máximo 65 535 vértices candidatos por cuadro. Se conserva la lista
original si el bloque compacto con índices no ahorra al menos un 10 % de
los bytes de vértices. La depuración de dibujos y la verificación de listas
usan el camino original. Para desactivar el cambio usa `TUNA_SS_MALLAS=0`
en `env.txt` y reinicia.

Cada línea `[ss-mesh]` de `launcher.log` suma datos de 120 cuadros grabados.
`vertices_ahorrados` cuenta repeticiones eliminadas y `ahorro_KiB` mide
la reducción del búfer de vértices. Los cuadros descartados antes del
render también se contabilizan. Para medir FPS compara `renderizados`
con el mismo modo EFB, la misma cámara y la caché de shaders caliente.

### Rendimiento del EFB en H700

Al cambiar entre RGB8 y RGBA6, el shader lee el color anterior y escribe
en el temporal. Ambos intercambian su función sin duplicar la pantalla.
El FBO y la textura de profundidad se conservan. Cuando cambia el tamaño
de una copia, se guardan hasta ocho destinos libres con un máximo total de
2 MiB de píxeles RGBA8, sin contar los metadatos del controlador. Caducan
después de 120 cuadros de juego sin uso. El XFB queda fuera de la reserva.

Elige una opción en `tunaskyward/env.txt` y reinicia el juego.

| Opción | Cambios de formato sin copia previa | Reutilizar destinos |
|---|---|---|
| `TUNA_SS_EFB=3` (predeterminada) | Sí | Sí |
| `TUNA_SS_EFB=1` | Sí | No |
| `TUNA_SS_EFB=2` | No | Sí |
| `TUNA_SS_EFB=0` | No | No |

Para medir, desactiva `TUNA_DEBUG` y repite el mismo recorrido durante
un minuto con los modos 0 y 3. Espera a que se compile la escena. En
`launcher.log`, cada línea `[ss-efb]` resume 120 renderizados. Compara
la mediana (p50) y el percentil 95 (p95) junto con los cuadros renderizados
por segundo. El tiempo incluye esperas del controlador durante el dibujo.
La preparación en otro hilo y la presentación se miden por separado.
Comprueba también el título, las sombras, el suelo y el cambio de habitación.

En PC, `SS_BENCH=1 bash scripts/test_gles.sh` añade una medición aislada
de seis cambios de formato a 640 × 528. Solo la prueba usa `glFinish`.

### Comprobación en la RG35XX H

1. Arranca dos veces con el disco europeo extraído. Verifica que carga la
   misma partida y que `launcher.log` no registra fallos de la NAND.
2. En una escena con desenfoque, compara el recuadro y el rendimiento con
   la compilación anterior. La copia Z24 ahora separa los canales y conserva
   la profundidad entre cuadros con `TUNA_KEEP_EFB=1` (predeterminado).
   Esto puede aumentar el tráfico de memoria en la Mali. La prueba de Mesa
   no confirma el resultado visual en la consola.
3. Con `TUNA_SS_ESPADA=botones`, mantén R2 + A, suelta R2 y después A.
   Comprueba que A no activa otra acción hasta pulsarlo de nuevo.
4. Mantén Select + Start 1,5 s. Confirma que vuelves a KNULLI y que el
   código de salida queda al final de `launcher.log`.

## PC (WSL)

```bash
cd /mnt/c/tuna-skyward
bash scripts/setup_wsl.sh          # una vez
bash scripts/fetch_sources.sh      # zeldaret/ss en third_party/ss
bash scripts/test.sh
D=/mnt/c/juegos/SOUP01/DATA            # tu disco europeo extraído (sys/ y files/)
python3 tools/ss_puerto_simbolos.py --dol $D/sys/main.dol --rels $D/files/rels.arc \
    --ss-config third_party/ss/config/SOUE01 -o config/SOUP01
cat config/SOUP01/PUERTO.md
python3 tools/ss_inventario.py config/SOUP01 --json config/SOUP01/ss_hle_SOUP01.json
python3 tools/rel_prelink.py --dol $D/sys/main.dol --rels $D/files/rels.arc \
    --ss-config config/SOUP01 -o /mnt/c/juegos/SOUP01/tuna
python3 skyward.py cook $D -o skyward.pak
```

El paquete del cocinador es independiente del arranque actual, que lee el
disco extraído. Para la primera compilación también necesitas la copia
preparada de WiiCompiled de Tuna Kart, su entorno de compilación y tu
disco de Mario Kart Wii para calcular las referencias. Una vez preparados,
sigue este orden en WSL.

```bash
bash scripts/hle_inventario.sh
bash scripts/preparar_runtime.sh
bash scripts/compilar.sh
```

## Texturas para la Mali-G31 de la RG35XX H

Desde WSL, prepara los recursos de tu propia copia europea con el juego cerrado.

```bash
cd /mnt/c/tuna-skyward
bash scripts/texturas_h700.sh
bash scripts/preparar_runtime.sh
bash scripts/compilar_aarch64.sh
```

El despliegue de PowerShell de la siguiente sección copia también `build-gpu/texturas.tgx` a `tunaskyward/recursos/`. El primer uso requiere el ejecutable actualizado. Después puedes cambiar el paquete sin recompilar. Para una instalación que ya tenga los datos omite `-Datos`. Consulta la [guía de texturas, calidad y comprobación](docs/TEXTURAS_H700.md).

Para estimar el margen de memoria de un paquete HD antes de modificar el port, usa el [medidor de KNULLI y la calculadora local](docs/PRESUPUESTO_HD.md).

## Consola (RG35XX H, KNULLI)

Compilar para ARM se hace en Docker emulando la consola, igual que Tuna Kart y
Tuna Galaxy 2 (la misma imagen `tuna-kart-build-arm64`). La primera vez son
muchas horas; si se corta, al volver a lanzarlo sigue donde iba.

```bash
bash scripts/compilar_aarch64.sh        # después de preparar_runtime.sh y compilar.sh
```

Sale `<tuna-kart>/build-skyward-aarch64/tunaskyward`. Para copiarlo a la
consola (PowerShell, desde `C:\tuna-skyward`):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\desplegar_knulli.ps1 -Datos C:\juegos\SOUP01\DATA
```

El lanzador es `Skyward Sword.sh` (PortMaster), en `packaging/portmaster/`.
El registro queda en `ports/tunaskyward/launcher.log`. Opciones sin
recompilar: `env.ejemplo.txt` → `env.txt`.

## Controles (Wii Remote virtual)

**Salir del juego:** mantén Select + Start 1,5 s (en la PC también cierra la ventana).

El canal 1 es siempre un Wii Remote con MotionPlus y Nunchuk.

El lanzador de la RG35XX H usa **natural** por omisión. El stick derecho cambia entre puntero, rueda y combate. R2 mantiene postura a pie y confirma mientras apuntas. Si el juego sigue en modo menú al caminar, usa → + L1 y regresa al automático con → + A.

Consulta la [guía de controles, atajos y pruebas de SOUP01](docs/CONTROLES.md). La detección aún requiere validación en consola.

En env.txt, elige `TUNA_PAD_LAYOUT=nintendo` o `TUNA_PAD_LAYOUT=xbox`. En KNULLI, la opción del video MotionPlus abre una guía del perfil natural y al terminar reinicia el port en el título. La guía sustituye al reproductor externo de Wii y se compila junto con el port. La preparación de las láminas requiere Python con Pillow y las fuentes DejaVu en WSL.

### Perfil clásico stick (predeterminado en PC)

| Wii | Mando (RG35XX H / Xbox) | Teclado |
|---|---|---|
| A | A | X |
| B | B | Z |
| C (Nunchuk) | X | C |
| Z (Nunchuk, fijar) | L1 | A |
| 1 | Y | S |
| 2 | L2 | V |
| + / − | Start / Select | Enter / Q |
| HOME | Guide | H |
| Cruceta | cruceta | I J K L |
| Stick del Nunchuk | stick izquierdo | flechas |
| Agitar el Nunchuk (escudo) | R1 | D o Shift |
| Espadazo | stick derecho: dirección del corte, al soltar se golpea | teclado numérico 8 4 2 6 |
| Estocada | R3 | E, numérico 5 o 0 |
| Giratorio | L3 | W |
| Apuntar (puntero, MotionPlus) | mantener R2 + stick derecho | F + numérico |

Alternativa: `TUNA_SS_ESPADA=botones` (el stick derecho siempre apunta; con R2
apretado, la cruceta corta en esa dirección y A da la estocada):

```bash
TUNA_SS_ESPADA=botones bash scripts/arrancar.sh
```

Si un corte sale al revés: `TUNA_SS_INVERTIR_X=1` o `TUNA_SS_INVERTIR_Y=1`.

## Estructura

| Carpeta | Contenido |
|---|---|
| `skyward.py`, `tunacook/` | Cocinador: disco, Yaz0, LZ10/11, RARC, U8, BRRES (TEX0/PLT0), TPL, texturas GX → ASTC/ETC2, audio → Ogg, THP → MPEG-1, `.pak` |
| `tools/ss_inventario.py`, `tools/ss_hle_plan.json` | Qué hace Tuna en nativo y qué se traduce, medido con el decomp |
| `tools/rel_prelink.py` | Los 636 RELs enlazados una vez en la PC, en direcciones fijas |
| `tools/ss_puerto_simbolos.py` | Símbolos del decomp (EE. UU.) llevados a tu disco europeo |
| `tools/ss_proyecto.py`, `scripts/traducir.sh` | Fase 1: proyecto de WiiCompiled (copia de Tuna Kart) y traducción |
| `tools/ss_informe_traduccion.py` | Qué instrucciones no supo traducir, por función, y si ya están en el plan nativo |
| `tools/runtime/`, `scripts/hle_inventario.sh` | Fase 2: sustituciones nativas del runtime llevadas a Skyward Sword (de las herramientas del port de Galaxy 2 de Tuna) |
| `tools/runtime/ss_runtime.py`, `scripts/preparar_runtime.sh` | Copia del runtime para Skyward Sword: sustituciones y variables movidas, kFacts, ventana de RELs de 12 MiB y `tuna_rel` (OSLink nativo) |
| `scripts/compilar.sh`, `scripts/arrancar.sh` | Compilar para la PC (WSL) y la primera prueba de arranque |
| `scripts/volcar_hilos.sh` | Si el arranque se queda quieto: pila de todos los hilos con gdb |
| `scripts/muestrear.sh`, `tools/runtime/muestras.py` | Si corre pero no avanza: 20 fotos de las pilas con gdb, con los nombres de las funciones del juego |
| `scripts/diagnostico.sh` | Junta hilos, registro de arranque y PORT.md en `Downloads\skyward_diagnostico.txt` |
| `docs/` | Arquitectura e informes |
| `tests/` | Pruebas sin datos de Nintendo |

Lo que sale de tu disco (`config/SOUP01`, `main_rels.dol`, `skyward.pak`,
`rel_slots.json`) se queda en tu PC: `.gitignore` lo excluye.

Dependencias: zeldaret/ss (CC0, solo símbolos y splits), numpy, Pillow, ffmpeg,
astcenc (opcional).

Créditos: Señor Cactus. Hecho con ayuda de IA.
