# 🐟⚔️ Tuna Skyward

Zelda: Skyward Sword nativo en la **Anbernic RG35XX H** (KNULLI, PortMaster).
Se traduce solo la lógica del juego. Todo lo que es plataforma lo hace Tuna en
nativo, y la gráfica entra a la GPU de Tuna **por arriba** (recursos
precocinados y funciones GX), no por abajo (bytes de la FIFO).

Repo independiente: el cocinador viene copiado de
[Tuna](https://github.com/leonelavelarv-debug/tuna) 0.2.28. El runtime
recompilado partirá de la copia de WiiCompiled de
[Tuna Kart](https://github.com/leonelavelarv-debug/tuna-kart) (fase 2).

No contiene nada de Nintendo. Disco: **SOUE01** (EE. UU. 1.0), limpio.

## Estado

| Fase | Qué | Estado |
|---|---|---|
| 0 | Inventario nativo/traducido, cocinado (U8, LZ10/11, TEX0/PLT0), RELs pre-enlazados en una ventana fija | hecha, con pruebas sintéticas |
| 1 | Proyecto del traductor (`main_rels.dol` + MAP) | siguiente |
| 2–8 | runtime, GX nativa, precocinado de modelos, mandos, consola, PortMaster | ver `docs/ARQUITECTURA.md` §7 |

## PC (WSL)

```bash
cd /mnt/c/tuna-skyward
bash scripts/setup_wsl.sh          # una vez
bash scripts/fetch_sources.sh      # zeldaret/ss en third_party/ss
bash scripts/test.sh
python3 tools/ss_inventario.py third_party/ss/config/SOUE01 --md docs/informes/ss_inventario.md
python3 tools/rel_prelink.py --dol /mnt/c/juegos/SOUE01/sys/main.dol \
    --rels /mnt/c/juegos/SOUE01/files/rels.arc --ss-config third_party/ss/config/SOUE01 \
    -o /mnt/c/juegos/SOUE01/tuna
python3 skyward.py cook /mnt/c/juegos/SOUE01 -o skyward.pak
```

## Estructura

| Carpeta | Contenido |
|---|---|
| `skyward.py`, `tunacook/` | Cocinador: disco, Yaz0, LZ10/11, RARC, U8, BRRES (TEX0/PLT0), TPL, texturas GX → ASTC/ETC2, audio → Ogg, THP → MPEG-1, `.pak` |
| `tools/ss_inventario.py`, `tools/ss_hle_plan.json` | Qué hace Tuna en nativo y qué se traduce, medido con el decomp |
| `tools/rel_prelink.py` | Los 636 RELs enlazados una vez en la PC, en direcciones fijas |
| `docs/` | Arquitectura e informes |
| `tests/` | Pruebas sin datos de Nintendo |

Lo que sale de tu disco (`main_rels.dol`, `skyward.pak`, `rel_slots.json`) se
queda en tu PC: `.gitignore` lo excluye.

Dependencias: zeldaret/ss (CC0, solo símbolos y splits), numpy, Pillow, ffmpeg,
astcenc (opcional).

Créditos: Señor Cactus. Hecho con ayuda de IA.
