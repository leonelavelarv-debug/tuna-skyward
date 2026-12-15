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

1. Busca en `tunaskyward/launcher.log` las líneas con `[ss-tex]`. Deben aparecer entradas disponibles y después `aciertos=1`. Hay otro resumen cada 128 aciertos. Una entrada disponible puede ser una cadena parcial de niveles. Las consultas cuentan creaciones que llegan al lector del paquete.
2. Entra al selector de partida y revisa las letras y los bordes transparentes. Carga una zona, gira la cámara y aléjate de una pared para comprobar los niveles de detalle. Revisa el agua y los efectos durante una transición.
3. Para comparar, añade `TUNA_SS_TEXTURAS=0` a `tunaskyward/env.txt`, reinicia y repite el recorrido en las mismas condiciones. Quita la línea y reinicia para volver al paquete. Compara los tirones de carga y el tiempo de cuadro además de los FPS.

## Alcance técnico

El conversor recorre archivos U8 y RARC anidados, LZ y Yaz0, BRRES, TPL, BTI y TEX1 de BMD y BDL. El grabador consulta el índice ordenado por contenido GX, tamaño, formato, niveles y paleta. Solo carga la cadena solicitada. Las imágenes idénticas aún vivas se pueden compartir entre direcciones distintas. La GPU lee los canales de intensidad mediante la configuración de la misma textura.

El juego conserva su propia lectura de los recursos originales. Se evitan la conversión GX a RGBA8 en CPU en los aciertos y parte de las transferencias a la GPU. Siguen existiendo lecturas de la microSD, comprobaciones de contenido, filtrado y sombreado. Una microSD lenta puede aumentar las pausas de carga. Las copias de pantalla, las paletas incompletas, los datos modificados y las entradas ausentes o dañadas siguen el camino original. El lector se desactiva durante el volcado `PETARI_DUMP`.
