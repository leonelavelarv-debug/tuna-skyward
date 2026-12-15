# Mando contextual de la RG35XX H

El lanzador de PortMaster activa el perfil **natural**. Si conservas un env.txt con otra opción, edita la línea existente y reinicia el port.

```ini
TUNA_SS_ESPADA=natural
TUNA_DEBUG=0
TUNA_SS_TRAZA=1
```

Para jugar sin registros adicionales quita la línea de traza. Para volver al comportamiento anterior usa `TUNA_SS_ESPADA=stick` o `botones`. En PC sigue activo `stick` por omisión. Los clics L3 y R3 del mando quedan reservados al depurador cuando está activo.

## Botones Nintendo y Xbox

En `tunaskyward/env.txt` usa una sola línea, `TUNA_PAD_LAYOUT=nintendo` o `TUNA_PAD_LAYOUT=xbox`, y vuelve a abrir el port. También puedes copiar el archivo `layout.txt` de una carpeta de `tunaskyward/perfiles` directamente a `tunaskyward/`. La opción de env.txt tiene prioridad. Sin selección explícita se mantiene la combinación anterior de perfil y TUNA_PAD_SWAP_AB. Con el perfil natural y sin inversión se usa Nintendo.

| Acción en el perfil natural | Nintendo | Xbox |
|---|---|---|
| A para confirmar o correr | Derecha | Abajo |
| B para cancelar | Abajo | Derecha |
| X para rastrear | Arriba | Izquierda |
| Y para el giro horizontal | Izquierda | Arriba |

Usa la distribución física de tu mando. El ajuste se aplica al puerto 1, mantiene los sticks y gatillos y presupone que SDL2 identifica los botones por posición. El nombre del fabricante no determina el perfil. La guía de MotionPlus usa las mismas letras. El teclado de PC conserva sus teclas.

## Ayuda de MotionPlus

La opción de video de la pantalla de partida solicita otro programa de Wii. En KNULLI se abre una guía local del perfil natural. Avanza con A o derecha y retrocede con izquierda. B o el final de la guía reinician el port en el título. Select + Start durante la guía vuelve a KNULLI. En la PC, scripts/arrancar.sh vuelve al título una vez. El reproductor original de Wii no se ejecuta.

El registro de arranque automático de MotionPlus no debe abrir la guía. En ejecutables nuevos solo la petición manual devuelve el código 86. El visor de compatibilidad también reconoce el aviso manual completo de versiones anteriores. El port procesa SIGTERM como un cierre normal. No se crea un guardado al salir. Si no hay visor, el ejecutable nuevo vuelve al título mediante el lanzador.

## Seleccionar partida y escribir el nombre

- Mueve el puntero con el stick derecho, como en Galaxy para KNULLI. Inclina poco para ir despacio y más para ir rápido. Si mantienes la misma inclinación, no acelera con el tiempo. Al soltarlo, el puntero se queda en su sitio.
- Para cambiar de letra dentro de una fila, mueve el stick en horizontal. El port filtra pequeños desvíos del otro eje. Al llegar al borde, invierte la dirección para regresar sin esperar.
- Mantén R1 mientras mueves el derecho para afinar sobre una letra. R3 centra el puntero.
- Confirma con A o R2. Si el stick seguía inclinado al pulsar, vuelve al centro antes de mover el puntero otra vez.
- En pantallas con navegación por Nunchuk, el stick izquierdo da un paso por inclinación. Céntralo para el siguiente paso. La cruceta conserva sus botones de Wii.
- Si la pantalla quedó en otro modo, usa → + R3 para forzar el puntero de menú. Al terminar pulsa → + A para volver al automático.

El registro de arranque muestra `natural v1 / puntero Wii`. En `env.txt`, la velocidad de menú `TUNA_SS_MENU_VEL=100` es el ajuste normal. Prueba `70` para ir un 30 % más despacio. Un límite de desplazamiento por muestra evita saltos si se retrasa un cuadro. Se aceptan enteros de 30 a 150. Reinicia el port al cambiarlo. La mira de objetos y la rueda mantienen su comportamiento anterior.

El perfil mantiene una posición 2D para los menús y la entrada del nombre. La envía a KPAD y calcula la orientación equivalente para la proyección MotionPlus con el ángulo inicial del juego. La implementación toma como referencia el [puntero de Galaxy en KNULLI](https://github.com/leonelavelarv-debug/cactus-galaxy/blob/main/platform/knulli/game/native_game_host_knulli.cpp) y la [proyección de Skyward Sword](https://github.com/zeldaret/ss/blob/e272dd717cbdc1b43b2a2302bad57a6dda8e05d9/src/d/d_pad.cpp). La calibración real de SOUP01 queda pendiente de comprobar en consola.

## Durante la partida

| Situación | Control físico | Respuesta virtual |
|---|---|---|
| Pantalla inicial, menús y objetos con mira | Derecho, R3, A o R2 | Desplazar puntero, centrar, confirmar. Al soltar el stick, el puntero permanece quieto. |
| A pie | Izquierdo, A, B | Caminar, acción o carrera, cancelar u objeto B. |
| Cámara y defensa | L1, R1 | Z para centrar o fijar. Un impulso de Nunchuk por pulsación de R1. |
| Combate | Derecho desde el centro, R3 | Un gesto al llegar al 78 % en una de ocho direcciones. Regresa al 25 % para repetir. R3 da una estocada. |
| Postura | R2 + derecho | Movimiento continuo para círculos o carga. La postura elevada persiste al soltar si el juego ha indicado carga. |
| Giros | Y a la izquierda, L3, L1 + L3 | Giro horizontal, vertical, gesto conjunto para el remate. |
| Objetos y alforja | L2 o Select sostenido + derecho | B o −. Al abrirse la rueda, el stick señala el sector. Suelta el botón para confirmar. |
| Rastreo | X arriba + izquierdo | C y sector de búsqueda. En la vista de rastreo usa el derecho. |
| Mapa, equipo, ayuda | Start, ←, toque de → | +, 1 y 2. Vuelve con el mismo atajo o B. La navegación en menús conserva las direcciones. |
| Lira | ↑, luego R2 + derecho | Sacar la lira, mantener A y barrer de lado a lado. B o ↑ cancela el modo local. |
| Pelícaro | Izquierdo, A, B, R2 | Dirigir, aletear, frenar, enviar A de Wii. |
| Caída y escarabajo | Izquierdo, B | Inclinación, paracaídas o regreso según la actividad. ↓ conserva su función de Wii. |
| Agua | Izquierdo, A, R1 | Mover e inclinar, acción de buceo, impulso del Nunchuk. |
| Cuerda floja | Izquierdo y derecho | Desplazarse y mantener el equilibrio. |
| Cuerda colgante, enredaderas | Izquierdo, R2, A | Orientar, enviar impulso, soltar. |
| Vagón | Izquierdo, B, R2 | Inclinación, freno, salto. |
| Barca | Izquierdo, A, B, derecho, R2 | Dirigir, acelerar, cambiar a la mira del cañón, apuntar y confirmar. |
| Pedestal | R2 + derecho | Mantener A y mover verticalmente. |
| Salida | Select + Start durante 1,5 s | Regresar a KNULLI. |

## Cuando la detección falle

Mantén **→** y pulsa una segunda tecla. Suelta las dos. El cambio es local y no modifica el inventario. Selecciona **→ + A** para volver a automático. El cambio de actor también restablece el modo automático. La rueda del juego conserva prioridad.

| Atajo | Modo |
|---|---|
| → + L1 | A pie, incluso si el registro muestra actor cero. |
| → + R1 | Mira. También sirve para dibujar en un muro con R2. |
| → + B | Bomba ya equipada. Arriba o abajo prepara la postura. R2 emite el gesto. |
| → + Y | Cerradura. Derecho para dos ejes, L1/R1 para girar en el tercero, X para restablecer, Y para Z y A para colocar. |
| → + X | Vuelo. |
| → + L2 o R2 | Lira o agua, respectivamente. |
| → + L3 o R3 | Gesto de herramienta o puntero de menú, respectivamente. |

## Comprobación en SOUP01

1. Abre una partida. En `ports/tunaskyward/launcher.log` busca `natural v1` y las líneas `[ss-pad]`. El título debería mostrar `modo=menu`. Al poder caminar, busca `modo=pie` y un `actor` distinto de cero. Si sigue en cero, prueba → + L1.
2. Prueba las dos diagonales y mantén la palanca en el borde. Cuenta un solo gesto. Selecciona un objeto y suelta L2 antes de centrar el derecho. Comprueba que no aparece otro gesto ni se mueve la mira al cerrar la rueda.
3. Comprueba un vuelo y una caída por separado. En el registro deberían distinguirse `modo=vuelo` y `modo=caida`. Verifica que A solo produce un aleteo por pulsación.
4. Para asociar una acción que hayas observado con certeza, copia el valor hexadecimal de `accion` en una de las opciones `TUNA_SS_ACCION_BOMBA`, `TUNA_SS_ACCION_GLIFO`, `TUNA_SS_ACCION_LIRA`, `TUNA_SS_ACCION_MIRA` o `TUNA_SS_ACCION_GESTO` de env.txt. Reinicia el port. Evita IDs que también aparezcan al caminar. Borra la línea para desactivar la asociación.

## Alcance

La detección lee memoria del invitado en el hilo de KPAD. Busca un puntero válido desde r13 en una ventana de 64 KiB, conserva su ubicación y vuelve a validar el actor al leerlo. Si falta o hay varios candidatos, usa el puntero de menú y reintenta cada 30 lecturas. Las ruedas, monturas y actividades usan campos de [d_player_act.h](https://github.com/zeldaret/ss/blob/e272dd717cbdc1b43b2a2302bad57a6dda8e05d9/include/d/d_player_act.h). Algunas señales de cámara se basan en [observaciones comunitarias](https://github.com/lepelog/skywardsword-tools/wiki/Player-Actor) y son tentativas.

Mapa, equipo, ayuda, lira y cañón se deducen de pulsaciones. Pueden quedar desincronizados si el juego ignora una orden. Las bombas y los glifos requieren atajo o ID confirmado. Se conserva la cámara de Wii. Las pruebas de PC usan memoria y eventos simulados. Queda pendiente comprobar los estados y ajustar sensibilidad y duración en el dispositivo real.
