# Tuna Skyward en la RG35XX H (KNULLI / PortMaster)

Experimental. Necesitas **tu propio disco** de Zelda Skyward Sword europeo
(SOUP01) extraído con Dolphin (clic derecho → Propiedades → Sistema de
archivos → Extraer todo el disco).

```
ports/
  Skyward Sword.sh
  tunaskyward/
    configurar.sh
    Config.plantilla.toml
    tunaskyward          (el ejecutable que compila scripts/compilar_aarch64.sh)
    data/sys/            (de tu disco)
    data/files/          (de tu disco)
```

Al arrancar el lanzador crea `UserData/` (configuración y partidas)
y actualiza la ruta del disco en Config.toml. Registra el arranque en `launcher.log`. Opciones sin recompilar:
copia `env.ejemplo.txt` como `env.txt`.

Para salir: mantén **Select + Start** 1,5 s.

Las capturas de depuración van en Capturas/. En las escenas con desenfoque
queda por validar el recuadro claro en la consola tras el ajuste de profundidad.

## Distribución y ayuda

En env.txt elige TUNA_PAD_LAYOUT=nintendo (A derecha) o TUNA_PAD_LAYOUT=xbox (A abajo). Otra opción es copiar el layout.txt de perfiles/nintendo o perfiles/xbox a la carpeta del ejecutable. Si usas ambos métodos, env.txt tiene prioridad.

El video de MotionPlus se sustituye por una guía del mando del port. B o el final de la guía reinician el juego en el título. Select + Start sale a KNULLI. La guía no guarda la partida.
