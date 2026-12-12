# Tuna Skyward: Zelda Skyward Sword en la RG35XX H

> Traducir solo la lógica del juego. Todo lo que es plataforma lo hace Tuna en
> nativo, y la gráfica entra a Tuna **por arriba** (recursos y funciones GX),
> no por abajo (bytes de la FIFO).

Repo independiente `tuna-skyward`: el cocinador viene copiado de Tuna 0.2.28 y
el runtime recompilado partirá de la copia de WiiCompiled de Tuna Kart. Disco: **SOUP01** (Europa) o SOUE01 (EE. UU. 1.0). El decomp solo describe
SOUE01; para el europeo, `tools/ss_puerto_simbolos.py` lleva sus símbolos a tu
disco (ver §2.1).

## 1. De dónde sale el código

| Fuente | Estado (dic. 2026) | Uso en Tuna Skyward |
|---|---|---|
| zeldaret/ss (CC0) | decomp de *matching*: ~29 % del código de juego del DOL y ~5 % del de los RELs (por bytes, de `configure.py`) | **mapa**: nombre y dirección de las 77 000 funciones de SOUE01, y referencia para reescribir en nativo lo caro |
| Kyra422/skybreak | solo documentación, sin código | nada todavía |
| WiiCompiled (vía Tuna Kart) | traductor PPC → C++ probado con MKW y Galaxy 2 | traduce la lógica del juego y los RELs |
| Tuna (cocinador copiado aquí) + `tuna_gx` de Tuna Kart | cocinador, GX → GLES 3 en la Mali-G31, audio, cinemáticas | todo lo demás |

¿Por qué no compilar en nativo lo que el decomp ya tiene? El código nativo
usaría memoria little-endian de 64 bits y el traducido la RAM big-endian de la
Wii: no pueden compartir estructuras. GalaxyQuest lo resolvió portando el 100 %
de Petari; con el 5 % de los RELs eso aún no es posible. Si el decomp llega
al 100 %, la ruta cambia a la de Galaxy 1.

## 2. Qué se traduce y qué no

`tools/ss_inventario.py` lo mide con `tools/ss_hle_plan.json`
(resultado en `docs/informes/ss_inventario.md`):

| Destino | Código | Qué es |
|---|---:|---|
| traducido | 93.6 % | lógica del juego (3.3 MiB), 636 RELs de actores (7.5 MiB), nw4r/EGG/JSystem |
| nativo | 3.4 % | SDK entero (OS, GX, DVD/NAND, AX, WPAD/KPAD, VI, THP), libc, matrices PS, LZ, RELs, post-efectos de EGG |
| fuera | 3.0 % | Bluetooth, menú HOME, depurador: no se traducen |

En bytes, lo traducido sigue siendo casi todo: no hay decomp que lo sustituya.
**La ganancia está en el tiempo de CPU**. En Galaxy 2, solo grabar GX ya
costaba ~24 % del hilo del juego. Lo nativo es justo lo que más se ejecuta por
cuadro: GX, matrices paired-single (lo más caro de traducir), `memcpy`, la
descompresión y la carga de módulos. Lo marcado `perfil` (las matrices de
nw4r::g3d) pasa a nativo solo si la medición en la consola lo pide.

### 2.1 Disco europeo (SOUP01)

El código europeo es el de EE. UU. con desplazamientos (idiomas, textos,
PAL/60 Hz). `ss_puerto_simbolos.py` lleva los símbolos sin necesitar el
binario de EE. UU.:

* **RELs**: si el SHA-1 de tu REL coincide con el que guarda `config.yml` del
  decomp, es idéntico y sus símbolos valen tal cual.
* **DOL y RELs distintos**: recorre las funciones de EE. UU. en orden. Una
  posición vale si las 8 funciones siguientes acaban, en tu binario, justo en
  `blr`/`bctr`/`b`/`rfi`/`trap`. Usa que el 97 % de las funciones del DOL y el
  99.7 % de las de los RELs empiezan alineadas a 16. Si deja de cuadrar, busca
  el nuevo desplazamiento cerca y decide si se movió el inicio de la función o
  cambió su tamaño.
* **Rachas de funciones del mismo tamaño** (getters de 16 bytes, plantillas de
  estados): si cambia algo dentro, solo con los finales no se sabe dónde.
  Esas funciones quedan **dudosas**.

En `symbols.txt` lo no confirmado lleva `puerto:<estado>`, y
`ss_inventario.py` no lo sustituye en nativo ni lo deja fuera: se traduce
(más lento, pero no rompe). El MAP sí lleva los nombres, que solo sirven para
leer.

Banco de pruebas con las 27 520 funciones reales del DOL, 60 cambios al azar
(inserciones, borrados, funciones que crecen o encogen) y realineado a 16:
**0 a 3 errores entre las confirmadas**, en 10 semillas. Los demás errores
quedan marcados como dudosos o supuestos.

## 3. La capa gráfica: tres entradas, de la más barata a la más general

### N1. Recursos precocinados (cocinado en la PC)

* **Texturas** TEX0/PLT0 de los BRRES y TPL → ASTC/ETC2/R8/RG8 en el `.pak`.
  En el archivo queda un *stub* `TUNATXK1` con su clave: la GPU de Tuna lo ve
  al cargar la textura y sube la versión cocinada, sin CRC ni decodificar.
  *Fase 3*: hoy `SOU.json` tiene los stubs apagados, porque `tuna_gx` del
  runtime recompilado aún no los lee.
* **Formas** (`ResShp` de MDL0): sus listas de primitivas pasan a VBO/IBO
  intercalados en el `.pak`, y en el BRRES queda un stub `TUNADLK1` del mismo
  tamaño. `GXCallDisplayList(stub)` = enlazar el búfer + `glDrawElements`,
  sin parsear nada. Si el juego toca ese rango (un `DCFlushRange` encima, por
  ejemplo por animación de vértices), esa forma vuelve al camino N3 y queda
  anotada en el log.
* **Materiales** (`ResTev`): la configuración TEV de cada material es
  estática, así que la clave del shader se calcula al cocinar. En el primer
  arranque se compilan todos con una pantalla de progreso y se guardan con
  `glProgramBinary`: no hay tirones en el juego. Los colores animados (los DL
  que g3d reescribe) siguen el camino N3 con la caché `DlOp`.

### N2. API GX nativa (sustitución por función)

El SDK GX deja de traducirse. Cada función entra a Tuna con sus argumentos
(r3–r10, f1–f8) y escribe el modelo de registros BP/CP/XF de Tuna
**directamente**, sin serializar bytes a la FIFO para que otro hilo los
vuelva a leer. Clases (contadas en `ss_inventario.md`):

| Clase | Cómo la hace Tuna |
|---|---|
| estado (`GXSet*`) | escritura directa de registros |
| objetos (`GXInitTexObj`, luces) | escriben el formato exacto del SDK en la memoria del invitado, porque el juego los vuelve a leer |
| listas de display | N1 si es un stub; si no, la caché `DlOp` de Tuna Kart |
| vértices (`GXBegin`) | ya sabe cuántos vértices y con qué formato: copia directa a un VBO en anillo |
| copias del EFB | render-to-texture con `glBlitFramebuffer`; nunca a la CPU |
| FIFO y sincronía | tokens y draw done del hilo GX (lo de Galaxy 2) |
| consultas (`GXGet*`) | leen el estado de Tuna |

Reglas: antes de cada llamada nativa se vacían los bytes pendientes del pipe,
para respetar el orden. Las matrices del invitado son big-endian y se cargan
con `rev32` de NEON.

### N3. FIFO (lo de Tuna Kart, siempre activo)

Las escrituras **en línea** al write-gather pipe (`GXPosition3f32` y
compañía están metidas como macros dentro del código traducido) y cualquier
cosa que N1/N2 no cubran van al intérprete de Tuna. Es el camino lento pero
siempre correcto: N1 y N2 son atajos que se pueden apagar en `env.txt`
(`TUNA_SS_N1=0`, `TUNA_SS_N2=0`) para comparar.

### Post-efectos

`EGG::PostEffect*` (bloom, desenfoque, DOF y el filtro "acuarela" del fondo)
se sustituyen por una sola pasada GLES a ¼ de resolución.
`TUNA_SS_POST=completo|ligero|apagado`.

### Hilos

| Núcleo | Trabajo |
|---|---|
| 1 | juego traducido a 30 ticks/s (Skyward Sword corre a 30 en la Wii) + llamadas N2 |
| 2 | hilo GX: preparar el cuadro (Builder) |
| 3 | principal: llamadas GL y presentación |
| 4 | audio (mezclador + HLE del DSP) y cinemáticas |

## 4. RELs en una ventana fija

dDyl/`DynamicModuleControl` carga cada REL de `rels.arc` en un montículo y
`OSLink` lo reubica en una dirección distinta cada vez. `rel_prelink.py` los
enlaza **una vez en la PC** en una ventana justo encima de MEM1:

* `0x81800000`–`0x82400000`: primero el código de los 636 módulos (7.5 MiB)
  y luego sus datos, bss y encabezados ya enlazados (1.3 MiB);
* el código queda a menos de 32 MiB del DOL: cada `bl` hacia el DOL o entre
  módulos es real, y el traductor lo convierte en una **llamada estática
  directa** (sin buscar en el registro de funciones; ver las llamadas
  directas de Galaxy 2);
* sale `main_rels.dol` (el DOL con un segmento de código y otro de datos más),
  `rel_slots.json` y `MAP_rels.txt` para el traductor.

En el runtime, `tuna_rel` sustituye `do_load`/`do_link`/`do_unlink`/`do_unload`:
cargar = apuntar al encabezado fijo; enlazar = poner a cero el bss y llamar
al prolog traducido; desenlazar = epilog. No se reserva nada del montículo
dylink del juego.

Cambios que pide: la memoria del invitado mapea 36 MiB en `0x80000000`
(`memory.size: 0x02400000` en el proyecto del traductor). Riesgo: código que
compruebe "puntero < 0x81800000"; si aparece, se ve en el log de accesos.

## 5. Memoria (1 GB, sin swap)

* RAM de la Wii: 36 MiB (MEM1 + ventana) + **64 MiB** de MEM2 (Galaxy 2 usa
  128), mapeada una sola vez.
* Texturas cocinadas (ASTC 6×6 ≈ 3.6 bpp) y caché que suelta lo que no se usa.
* `MALLOC_ARENA_MAX=2` en el lanzador (Galaxy 2: +37 MB disponibles).

## 6. Mandos (MotionPlus sin Wiimote)

`tuna_input` sintetiza los datos de MotionPlus y del acelerómetro que lee
KPAD:

* **Espada**: el stick derecho da 8 direcciones y R3 la estocada.
* **Escudo**: L. **Puntero**: Select+Y, como en Galaxy 2.
* **Vuelo, buceo y bola rodante**: el stick izquierdo inclina.
* **Recentrar**: Select.

Se usa el decomp (`mpls.cpp`, `d/lyt`) para saber qué lee el juego en cada
caso.

## 7. Fases, cada una con su prueba

| Fase | Qué | Prueba |
|---|---|---|
| **0 (hecha)** | inventario y plan; cocinado SOU (U8, LZ10/11, TEX0/PLT0); `rel_prelink.py`; símbolos al disco europeo (`ss_puerto_simbolos.py`) | `tests/test_skyward.py` (9 pruebas), sin datos de Nintendo |
| 1 | proyecto del traductor (`ss_proyecto.py`: `main_rels.dol`, MAP del DOL portado + RELs, r13/r2 de `__init_registers`, thunks de CodeWarrior) y `scripts/traducir.sh` en modo sondeo | `config/<juego>/traduccion.md`: toda instrucción no soportada cae en una función del plan nativo |
| 2 | runtime: primero el inventario (`scripts/hle_inventario.sh`: cada sustitución nativa de WiiCompiled por nombre, y sus variables MKW_GADDR por referencias del código contra tu Mario Kart Wii); luego la copia del runtime con todo movido a SOUP01, la ventana de RELs mapeada y `tuna_rel` | llega al título en x86 (WSL) |
| 3 | GX N2 + stubs de textura en `tuna_gx` | banco: mismo cuadro, píxel a píxel, con N2 encendido y apagado |
| 4 | N1: formas y shaders precocinados | `dl_misses = 0` en Celestia después de la carga |
| 5 | mandos (MotionPlus) y audio | tutorial de la espada completo |
| 6 | consola: recorrido por zonas como el de Galaxy 2 | informe de rendimiento con el cuello de botella de cada zona |
| 7 | `tuna_post` y g3d nativos según el perfil | 30 ticks/s estables en Celestia y en el bosque de Farone |
| 8 | PortMaster | instalación limpia en KNULLI |

## 8. Comandos de la fase 0 (PC, WSL)

```bash
cd /mnt/c/tuna-skyward
bash scripts/setup_wsl.sh            # una vez
bash scripts/fetch_sources.sh        # decomp de zeldaret/ss en third_party/ss
bash scripts/test.sh                 # pruebas sin datos de Nintendo
# con tu disco europeo extraído en /mnt/c/juegos/SOUP01 (sys/ y files/):
D=/mnt/c/juegos/SOUP01
python3 tools/ss_puerto_simbolos.py --dol $D/sys/main.dol --rels $D/files/rels.arc \
    --ss-config third_party/ss/config/SOUE01 -o config/SOUP01
cat config/SOUP01/PUERTO.md
python3 tools/ss_inventario.py config/SOUP01 --md /tmp/inventario_SOUP01.md \
    --json config/SOUP01/ss_hle_SOUP01.json
python3 tools/rel_prelink.py --dol $D/sys/main.dol --rels $D/files/rels.arc \
    --ss-config config/SOUP01 -o $D/tuna
python3 skyward.py cook $D -o skyward.pak
```

Fase 1 (traducción, con la copia de WiiCompiled de Tuna Kart ya bajada en
`C:\tuna-kart\third_party\wiicompiled-tuna` y .NET 8 en WSL):

```bash
bash scripts/traducir.sh          # sondeo: config/SOUP01/traduccion.md
ESTRICTO=1 bash scripts/traducir.sh   # cuando todo lo que falta sea nativo
```

Con un disco de EE. UU. no hace falta el puerto: usa
`third_party/ss/config/SOUE01` directamente. Lo que sale de tu disco
(`config/SOUP01`, `main_rels.dol`, `skyward.pak`) se queda en tu PC.

Créditos: Señor Cactus. Hecho con ayuda de IA.
