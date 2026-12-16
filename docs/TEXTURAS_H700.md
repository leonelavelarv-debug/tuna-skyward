# Texturas GPU en la RG35XX H

El conversor prepara un paquete de texturas estáticas en la PC. Usa tus archivos extraídos de SOUP01. Mantiene el ancho, la altura y cada nivel de detalle que traiga la textura. Deja intactos el disco, la NAND, los controles y la resolución de renderizado.

## Primera instalación en un port ya compilado

En WSL, con el proyecto y la traducción de la versión anterior preparados, ejecuta estos comandos. Se requiere Python 3.9 o posterior con NumPy y Pillow, y un compilador C como GCC. El codificador ASTC es opcional.

```bash
cd /mnt/c/tuna-skyward
bash scripts/texturas_h700.sh /mnt/c/juegos/SOUP01/DATA
bash scripts/preparar_runtime.sh
bash scripts/compilar_aarch64.sh
```

Cierra el juego. En PowerShell, con Samba activo en KNULLI y los datos de la partida ya instalados, ejecuta lo siguiente.

```powershell
cd C:\tuna-skyward
powershell -ExecutionPolicy Bypass -File scripts\desplegar_knulli.ps1
```

El script copia el ejecutable y el paquete a la consola. Para una tarjeta en el lector, agrega por ejemplo `-Ports K:\roms\ports`. El paquete queda en `tunaskyward/recursos/texturas.tgx`, junto a la carpeta `data`. Conserva `data` completa. Necesitas espacio para el paquete y, al actualizarlo, para la copia temporal.

## Calidad

| Origen GX | Formato en la GPU | Bytes por píxel en niveles grandes |
|---|---|---|
| I4 e I8 | R8 con intensidad también en alfa | 1 |
| IA4 e IA8 | RG8 con intensidad y alfa | 2 |
| RGB565 | RGB565 | 2 |
| CMPR opaco desde 4096 píxeles | ASTC 4×4 o ETC2 RGB | 1 o 0,5 |
| CMPR con transparencia, CMPR pequeño, RGB5A3, RGBA8 y paletas completas | RGBA8 | 4 |

El modo automático usa ASTC con `astc-encoder-py` o `astcenc` disponible en la PC. En su ausencia usa ETC2. Estas dos compresiones pueden introducir diferencias de color. El modo `exacto` evita recomprimir el color de CMPR y ocupa más espacio. Para cambiar de modo, vuelve a crear el paquete y copia únicamente `build-gpu/texturas.tgx` a `tunaskyward/recursos/` con el juego cerrado.

```bash
TUNA_COLOR=exacto bash scripts/texturas_h700.sh
```

También se admiten `TUNA_COLOR=astc`, `etc2` y `auto`. Si el controlador gráfico carece de ASTC, el port usa la textura GX original para esa entrada. El archivo `build-gpu/texturas.tgx.json` informa de los formatos, duplicados, avisos y bytes de las cadenas convertidas. Las cifras comparan datos de textura con su equivalente RGBA8, sin contar el almacenamiento interno del controlador ni otros recursos de la escena.

## Cómo comprobarlo

1. Busca en `tunaskyward/launcher.log` las líneas con `[ss-tex]` y `[ss-cache]`. Con el paquete instalado debe aparecer el número de entradas disponibles. Una entrada puede ser una cadena parcial de niveles. Comprueba que aumenten los pedidos y las lecturas listas al cargar nuevas zonas.
2. Entra al selector de partida y revisa las letras y los bordes transparentes. Carga una zona, gira la cámara y aléjate de una pared para comprobar los niveles de detalle. Revisa el agua y los efectos durante una transición.
3. Para comparar, añade `TUNA_SS_TEXTURAS=0` a `tunaskyward/env.txt`, reinicia y repite el recorrido en las mismas condiciones. Quita la línea y reinicia para volver al paquete. Compara los tirones de carga y el tiempo de cuadro además de los FPS.

## Caché asíncrona en H700

El lector está activo por defecto. Conserva el paquete existente en `recursos/texturas.tgx` y su resolución. Para actualizar un proyecto ya preparado, ejecuta en WSL desde la raíz del repositorio.

```bash
bash scripts/preparar_runtime.sh && bash scripts/compilar_aarch64.sh
```

Despliega con el juego cerrado. No hace falta cocinar el paquete otra vez. Para una comparación directa pon `TUNA_SS_ASYNC=0` en `tunaskyward/env.txt` y reinicia. Así se recuperan la lectura síncrona y la política anterior de limpieza. Quita la línea para volver a la versión asíncrona. Con `TUNA_SS_TEXTURAS=0` o `PETARI_DUMP` se omite esta ruta.

El hilo auxiliar abre el archivo, lee el índice y verifica los datos. El grabador solicita las imágenes disponibles y conserva una copia de los bytes GX y de la paleta. Si la lectura llega tarde o falla, el hilo de subida decodifica esa copia y conserva la imagen resultante hasta su expulsión. Si faltan el índice o la entrada, se usa directamente el camino GX existente. Las llamadas GLES siguen en el contexto de subida original. La decodificación de respaldo y la subida de una textura grande todavía pueden costar tiempo.

La cola acepta hasta 256 trabajos en espera y reserva como máximo 8 MiB para datos pendientes, incluidos respaldo y destino TGX. Cada 15 cuadros, el grabador descuenta los pendientes de 8 MiB y conserva las imágenes inactivas más recientes que quepan. Descarta las de más de 180 cuadros y retiene hasta 1024 entradas inactivas. Los cuadros en vuelo mantienen referencias propias. Las imágenes activas, los objetos internos del controlador, el índice y los metadatos quedan fuera de ese presupuesto. La suma de inactivas y solicitudes nuevas puede superar temporalmente el objetivo entre limpiezas.

Con el paquete abierto, el lector consulta `MemAvailable` aproximadamente cada segundo. Si baja de 144 MiB deja de admitir solicitudes, usa GX y reduce a cero el objetivo de imágenes inactivas en el próximo barrido. Vuelve a admitir trabajo a partir de 160 MiB. La medida permite reaccionar a la presión sostenida. La muestra puede perder picos cortos.

### Validación en consola

1. Repite la misma ruta con el mismo paquete, con y sin `TUNA_SS_ASYNC=0`. Reinicia entre pruebas. Compara también la segunda vuelta al mismo lugar.
2. Revisa las líneas `[ss-cache]` cada 120 cuadros grabados. `pedidos`, `listos`, `tarde`, `sin_TGX`, `descartes`, `errores` y `expulsiones` son acumulados. Un cuadro descartado puede dejar un pedido sin consumir. `descartes` cuenta rechazos por límites o presión. `sin_TGX` también incluye el arranque mientras se lee el índice.
3. `pend_KiB` y `pico_KiB` informan de las reservas de la cola. `activas_KiB` e `inactivas_KiB` estiman las imágenes únicas de la caché por sus datos de píxeles. `presion=1` indica memoria baja. Usa el [medidor de memoria](PRESUPUESTO_HD.md) para el margen del sistema.
4. Comprueba suelo, fuentes, paletas, menús y transiciones. Si aumentan los tirones, aparece corrupción o dominan las llegadas tardías, recupera el lector anterior con `TUNA_SS_ASYNC=0` y conserva ambos registros. En PC, `bash scripts/test_gles.sh` prueba una lectura bloqueada, corrupción y subida de mipmaps sobre Mesa con datos sintéticos.

## Alcance técnico

El conversor recorre archivos U8 y RARC anidados, LZ y Yaz0, BRRES, TPL, BTI y TEX1 de BMD y BDL. El grabador consulta el índice ordenado por contenido GX, tamaño, formato, niveles y paleta. Solo carga la cadena solicitada. Las imágenes idénticas aún vivas se pueden compartir entre direcciones distintas. La GPU lee los canales de intensidad mediante la configuración de la misma textura.

El juego conserva su propia lectura de los recursos originales. Se evitan la conversión GX a RGBA8 en CPU en los aciertos y parte de las transferencias a la GPU. Siguen existiendo lecturas de la microSD, comprobaciones de contenido, filtrado y sombreado. Una microSD lenta puede aumentar las pausas de carga. Las copias de pantalla, las paletas incompletas, los datos modificados y las entradas ausentes o dañadas siguen el camino original. El lector se desactiva durante el volcado `PETARI_DUMP`.
