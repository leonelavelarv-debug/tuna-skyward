# Paso 9 · Menos datos por cuadro en la RG35XX H

## Qué se midió en el paso 8

El registro completo contiene 99 ventanas de unos cinco segundos. De 37
pares consecutivos en la parte jugable, 18 cumplieron los límites de carga.
Se compararon nueve con la ruta habitual primero y nueve en orden inverso.
Cada ventana se usó una sola vez.

| Medida por imagen nueva | Perfil habitual | Preparación anticipada |
|---|---:|---:|
| Imágenes nuevas por segundo | 10,892 | 10,876 |
| Imágenes nuevas | 988 | 989 |
| Preparación final | 31,95 ms | 24,51 ms |
| Preparación final simultánea al render anterior | 24,72 ms | 15,76 ms |
| Preparación final fuera de ese intervalo | 7,23 ms | 8,75 ms |
| Publicación a toma del cuadro | 36,86 ms | 29,82 ms |
| Render | 83,52 ms | 80,85 ms |
| Espera de imagen | 5,79 ms | 8,11 ms |
| Mediana del p95 por ventana | 105 ms | 106,5 ms |

La preparación final bajó en todos los pares. En la variante B, el trabajo
previo ocupó 7,28 ms y la copia de comandos 0,68 ms por imagen. Incluyendo
ambos intervalos, la suma de los tiempos de preparación registrados pasó
de 32,08 a 32,47 ms. Hay trabajo en paralelo y esta suma no es el tiempo
de pantalla. Se obtuvieron más FPS en cinco pares y el cambio global fue
−0,14 %. Se conserva el perfil habitual.

La subida en el hilo de preparación ocupó 20,34 ms de los 31,95 ms de la
preparación final del control. El envío al VBO ocupó 7,30 ms de ese tramo.
Los tiempos incluyen llamadas al controlador y esperas. El render de 83,52 ms
incluye 46,88 ms en la ruta de copias de color. Los contadores no permiten
atribuir todo ese tiempo a la ejecución de la GPU.

## Qué cambia en la prueba

En el H700, el shader de vértices lee una textura con los parámetros de luz
y proyección. El de fragmentos lee los parámetros de píxel de un búfer.
La ruta habitual duplicaba la tabla completa en ambos sitios.

- La variante separa las dos tablas durante la construcción del cuadro.
  Conserva el contenido de cada bloque y ajusta las referencias por dibujo.
- Escribe los identificadores de registro por vértice en R16UI en lugar de
  R32UI cuando caben. Si un identificador excede 65.535, recupera los ya
  escritos a 32 bits y continúa a ese ancho. Los índices de geometría y
  los colores conservan sus formatos. No cambia el código de los shaders.
- Cada juego de búferes renueva la textura si cambia el formato. El contador
  `cambios` permite ver este coste. Si falla la comprobación de R16UI, se
  intenta la subida en R32UI y se señala el incidente al analizador.
- Las dos rutas mantienen resolución al 100 %, hilo GX, freno de un cuadro,
  reverberación, copias EFB y salida XFB habituales. El adelanto de comandos
  del paso 8 queda desactivado en las dos.

Con `TUNA_SS_FLUJO=11` se alternan A, B, B, A. Las ventanas duran unos
cinco segundos y avanzan en las escenas con las copias previstas. A usa
la preparación habitual. B combina los dos cambios. Una mejora del conjunto
no permite separar cuánto aporta cada uno.

## Instalación y respaldo

Se necesita la misma instalación SOUP01 del paso 8, Docker Desktop integrado
con WSL y el proyecto en `C:\tuna-skyward`. El espacio privado habitual está
en `/mnt/c/tuna-kart/third_party/wiicompiled-tuna`. Si está en otro sitio,
utiliza la variable `WS` con tu ruta. Cierra el juego antes de instalar y
cambia la IP de ejemplo si tu consola tiene otra.

Desde la rama `perf/datos-h700` ejecuta en PowerShell

```powershell
wsl.exe -e bash /mnt/c/tuna-skyward/scripts/datos_h700.sh iniciar 192.168.68.113
```

El script verifica el parche en el espacio privado, respalda los archivos
que toca, compila y valida las marcas de la compilación antes de enviarla.
SSH solicita la contraseña de root. Anota el nombre `.flujo-XXXXXX` del
respaldo creado por `iniciar`. El cambio aplica los 17 valores de referencia
y sustituye el modo de prueba anterior por `TUNA_SS_FLUJO=11`. Mantiene la
configuración de mandos. Los archivos de ejemplo del ZIP son de consulta.

## Medición

1. Abre el port desde Ports y vuelve al mismo lugar del paso 8.
2. Deja la cámara quieta sin pausar durante tres minutos y evita cambiar
   de escenario. Luego juega un minuto. Revisa iluminación, niebla, colores,
   suelo, objetos, efectos, audio y respuesta del mando.
3. Sal con Select + Start. Antes de volver a abrir el juego recupera el registro
   una sola vez desde PowerShell.

```powershell
& {
    Set-Location "$HOME\Downloads" -ErrorAction Stop
    wsl.exe -e bash /mnt/c/tuna-skyward/scripts/datos_h700.sh medir 192.168.68.113
}
```

El archivo `launcher_paso9_XXXXXXXX.log` queda en Descargas de Windows. Se
puede volver a analizar en WSL mediante `python3 tools/analizar_datos.py RUTA_AL_LOG`.
La lectura emplea la última sesión y comprueba el hilo auxiliar, el modo de
texturas y los contadores por ventana.

Los tiempos del VBO, estados e identificadores están incluidos en la subida.
El resto incluye matrices, registros, índices, texturas nuevas, posibles
compilaciones y sincronización. La CPU del preparador mide solo su hilo.
Los bytes corresponden a los datos de dibujo solicitados por el motor,
incluidos VBO tras reutilización, matrices, registros, índices, identificadores
y estados. Quedan fuera los recursos gráficos nuevos y el tráfico interno
del controlador. Los KiB evitados se estiman para el mismo contenido de B,
con las tablas completas y 32 bits por identificador como referencia.

Se comparan parejas adyacentes con diferencias máximas de 5 % en lotes,
índices, vértices y tamaño original del VBO y de 10 % en las copias por
imagen. Se exigen seis pares o más, al menos dos por orden, 5 % de ganancia
en FPS, mayoría de pares a favor y ausencia de regresión en la mediana
del p95 y el tiempo de publicación a toma. También se exige que bajen la
subida y los bytes por imagen, que al menos el 90 % use identificadores
cortos en B y se conserve el 98 % de la frecuencia de grabación y el 95 %
de la proporción de imágenes presentadas respecto a las grabadas.

## Volver al perfil de juego

El ensayo seguirá alternando hasta desactivar la prueba. Con el juego cerrado,
`normal` retira `TUNA_SS_FLUJO` y conserva el ejecutable con la ruta habitual.

```powershell
wsl.exe -e bash /mnt/c/tuna-skyward/scripts/datos_h700.sh normal 192.168.68.113
```

Para volver al ejecutable y a la configuración que tenías antes de instalar,
sustituye el último argumento por el respaldo mostrado por `iniciar`.
Si estabas probando el paso 8, restaurar esa copia reactiva su ensayo.

```powershell
wsl.exe -e bash /mnt/c/tuna-skyward/scripts/datos_h700.sh restaurar 192.168.68.113 .flujo-XXXXXX
```
