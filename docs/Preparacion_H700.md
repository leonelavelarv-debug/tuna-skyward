# Paso 8 · Preparación de cuadros GX en la RG35XX H

## Qué se intenta mejorar

En el paso 7, ninguno de los 12 ciclos completos de ocho ventanas tuvo
una carga comparable. En un análisis exploratorio de 15 pares adyacentes,
la combinación de EFB y XFB directos redujo el render de
84,09 a 68,25 ms. La espera subió de 6,93 a 16,39 ms por imagen. La mediana
del percentil 95 de los intervalos pasó de 105 a 114 ms. Una mejora de
10,681 a 10,846 imágenes nuevas por segundo aporta poco si empeoran los
tirones. Para este ensayo se conservan las copias y la presentación habituales.

Con `TUNA_SS_FLUJO=10` se alternan cuatro ventanas de unos cinco segundos
en escenas con copias de interés. Cada bloque sigue el orden A, B, B, A.

- **A** usa la preparación habitual con GX en su hilo y freno de un cuadro.
- **B** adelanta parte de la preparación cuando el trabajador está libre.
  Omite escrituras BP y enlaces de texturas idénticos, conserva los dos
  bancos TEV, copia matrices y registros XF en bloque y busca estados en
  una tabla local de 1.024 entradas de 16 bytes. Comprueba contenido y
  tamaño. Si agota ocho intentos, consulta el índice original.
- Las dos variantes mantienen la resolución al 100 %, la reverberación y
  la misma profundidad de cola. No se activan las rutas directas de los
  pasos 6 y 7, la rotación de destinos ni el adelanto del juego.

Se reutiliza el mecanismo de adelanto del paso 5. Toma como referencia
el 55 % de los comandos del cuadro anterior y limita la copia de comandos
a 1 MiB. Antes de continuar comprueba el número de cuadro, los registros,
las referencias a mallas y los comandos. Si difieren, reconstruye desde
el principio. Copiar comandos consume CPU y memoria. Por eso se compara
el efecto conjunto sobre las imágenes que realmente aparecen en pantalla.

## Instalar la prueba

Se requiere el proyecto SOUP01 ya preparado, como en el paso 7, una consola
KNULLI con SSH y Docker Desktop con integración WSL. El instalador busca el
espacio privado en `/mnt/c/tuna-kart/third_party/wiicompiled-tuna`.
Si tu instalación usa otra ruta, conserva la variable `WS` de tu entorno.
El paquete solo contiene cambios de código, documentación y perfiles.

Cierra el juego. En la copia de la rama `perf/preparacion-h700`, desde
`C:\tuna-skyward`, ejecuta en PowerShell el siguiente comando. Sustituye
la IP por la de tu consola si ha cambiado.

```powershell
wsl.exe -e bash scripts/preparacion_h700.sh iniciar 192.168.68.113
```

Se actualiza el código privado con un respaldo local cuando corresponde,
se compila para ARM64 y se comprueban las marcas del ejecutable. SSH pide
la contraseña de root. La instalación guarda en la consola el ejecutable
anterior, la configuración y el registro anterior si existe. Anota el
nombre `.flujo-XXXXXX` que muestra **iniciar**. Las llamadas posteriores
pueden mostrar nombres diferentes.

El instalador aplica los 17 valores del perfil H700, sustituye los modos
de pruebas anteriores y añade una sola línea `TUNA_SS_FLUJO=10`. Conserva
los ajustes ajenos al ensayo, como los mandos. Se retiran también las
opciones que desactivan la subida en otro hilo, el corte de copia o la
sincronización. Los dos archivos `env.txt` del ZIP son referencias. Copiar
uno manualmente puede borrar ajustes personalizados.

## Medir y recuperar el registro

1. Entra al juego desde Ports. Busca la zona exigente del ensayo anterior.
2. Mantén la cámara quieta sin pausar durante tres minutos. Evita menús,
   puertas o cambios de zona. Si hay mucho movimiento, elige una vista
   con menos variación. No necesitas el monitor del paso 7.
3. Juega un minuto. Revisa suelo, texturas, parpadeos, audio y mandos.
   Sal con Select + Start. Recupera el registro antes de reabrir el port.

```powershell
& {
    Set-Location "$HOME\Downloads" -ErrorAction Stop
    wsl.exe -e bash /mnt/c/tuna-skyward/scripts/preparacion_h700.sh medir 192.168.68.113
}
```

Se guarda `launcher_paso8_XXXXXXXX.log` en el directorio desde el que se
ejecuta WSL. El registro procede de `/userdata/roms/ports/tunaskyward`.
El analizador usa la sesión más reciente. Para repetir el análisis en WSL
desde el repositorio usa `python3 tools/analizar_preparacion.py RUTA_AL_LOG`.

## Cómo decidir

Cada par A-B o B-A necesita dos ventanas consecutivas con un máximo de
5 % de diferencia en lotes e índices y 10 % en copias por cuadro. Las
ventanas dañadas o sin suficientes cuadros en la ruta prevista se descartan.
Los menús y arranques no sirven para valorar la zona de juego.

El informe separa el tiempo de espera, la preparación final y la subida
desde el hilo auxiliar. La subida incluye la espera por el búfer, la valla
y el envío de órdenes. El tiempo desde publicación hasta que el renderizador
toma el cuadro sirve para detectar retrasos en la cola. No mide la latencia
completa desde el botón hasta la pantalla. Parte de la preparación coincide
con el dibujo anterior, así que sumar ambas duraciones exagera el coste.

Se exige un mínimo de seis pares válidos con al menos dos en cada orden.
La variante debe ganar al menos 5 % en imágenes nuevas por segundo, vencer
en la mayoría de pares y reducir la preparación final sin empeorar la
mediana del p95 ni el tiempo de publicación a toma. También se comprueba
que se aproveche al menos la mitad de los adelantos por imagen, que se
anticipe trabajo real y que se conserve al menos el 98 % de los cuadros
grabados por segundo y el 95 % de la proporción presentada. Este umbral
es un criterio de prueba. Todavía falta validarlo en el H700 y revisar
la imagen, los controles y el sonido. Si faltan pares, conserva el registro.

## Volver al perfil diario

Con el juego cerrado, `normal` elimina el modo de prueba y conserva el
ejecutable nuevo con la preparación habitual. La prueba sigue alternando
hasta que desactives el modo. El analizador no escribe en la consola.

```powershell
wsl.exe -e bash /mnt/c/tuna-skyward/scripts/preparacion_h700.sh normal 192.168.68.113
```

Para recuperar además el ejecutable previo y el `env.txt` exacto del
momento de instalación, sustituye `.flujo-XXXXXX` por el respaldo que
mostró `iniciar`. Si estabas en el paso 7, esa configuración puede
reactivar la prueba anterior.

```powershell
wsl.exe -e bash /mnt/c/tuna-skyward/scripts/preparacion_h700.sh restaurar 192.168.68.113 .flujo-XXXXXX
```
