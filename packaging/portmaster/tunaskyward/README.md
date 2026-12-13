# Tuna Skyward en la RG35XX H (KNULLI / PortMaster)

Experimental. Necesitas **tu propio disco** de Zelda Skyward Sword europeo
(SOUP01) extraído con Dolphin (clic derecho → Propiedades → Sistema de
archivos → Extraer todo el disco).

```
ports/
  Skyward Sword.sh
  tunaskyward/
    tunaskyward          (el ejecutable que compila scripts/compilar_aarch64.sh)
    data/sys/            (de tu disco)
    data/files/          (de tu disco)
```

Al arrancar el lanzador crea `UserData/` (configuración, partidas y capturas)
y escribe todo lo que pasa en `launcher.log`. Opciones sin recompilar:
copia `env.ejemplo.txt` como `env.txt`.

Para salir: mantén **Select + Start** 1,5 s.

Problema conocido: en las escenas con desenfoque de profundidad la imagen sale
oscura con un recuadro claro.
