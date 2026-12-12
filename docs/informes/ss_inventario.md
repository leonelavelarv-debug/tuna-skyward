# Inventario de Skyward Sword (SOUE01) para Tuna

Generado por `tools/ss_inventario.py` con `config/SOUE01` (símbolos de zeldaret/ss, CC0) y `tools/ss_hle_plan.json`. Bytes de código (tamaño de las funciones).

## Resumen

| Destino | KiB | % | Funciones |
|---|---:|---:|---:|
| traducido | 11 713 | 93.6 | 73703 |
| nativo | 424 | 3.4 | 1720 |
| perfil | 8 | 0.1 | 12 |
| fuera | 373 | 3.0 | 1528 |
| **total** | 12 518 | 100 | 76963 |

DOL: 4 792 KiB. RELs: 636 módulos, 7 726 KiB de `.text` (+1 363 KiB de datos, rodata y bss).

## Por módulo (DOL)

| Destino | Módulo | KiB | Funciones |
|---|---|---:|---:|
| fuera | - | 233 | 992 |
| fuera | tuna_menu | 140 | 536 |
| nativo | tuna_input | 129 | 349 |
| nativo | tuna_os | 83 | 433 |
| nativo | tuna_file | 64 | 256 |
| nativo | tuna_gx | 37 | 207 |
| nativo | tuna_audio | 27 | 139 |
| nativo | tuna_movie | 25 | 78 |
| nativo | tuna_math | 23 | 146 |
| nativo | tuna_vi | 18 | 44 |
| nativo | tuna_post | 16 | 55 |
| nativo | tuna_rel | 2 | 13 |
| perfil | tuna_g3d | 8 | 12 |
| traducido | juego | 3 319 | 20684 |
| traducido | nw4r/egg | 606 | 3444 |
| traducido | runtime | 62 | 144 |

## GX: por dónde entra cada función a la capa gráfica

| Clase | Funciones | KiB |
|---|---:|---:|
| FIFO y sincronía | 73 | 16 |
| estado (registros BP/CP/XF directos) | 77 | 13 |
| copias del EFB | 16 | 3 |
| consultas (GXGet*) | 29 | 2 |
| objetos (GXInit*Obj, luces) | 5 | 1 |
| otros | 3 | 1 |
| listas de display | 3 | 0 |
| vértices (GXBegin + escrituras en línea) | 1 | 0 |

## Ventana fija de los RELs

* Los 636 RELs ocupan 8.88 MiB (código 7.54 + datos, rodata y bss 1.33) en la ventana `81800000`–`82400000` (12.00 MiB, justo encima de MEM1): **caben**.
* El código va primero; sus saltos `bl` (REL24, ±32 MiB) hacia el DOL (`80004000`–`804DB638`): **alcanzan**.
* Los datos van detrás del código: se direccionan con pares `@ha`/`@l`, sin límite de distancia.
* Medido con los splits del decomp; `rel_prelink.py` vuelve a comprobarlo con los RELs reales.

Los RELs de código más grande:

* `d_a_b_bigboss2NP`: 262 KiB
* `d_SoftwareKeyboardNP`: 227 KiB
* `d_a_b_bigboss3NP`: 221 KiB
* `d_a_b_bigbossNP`: 145 KiB
* `d_a_npc_salesman_sNP`: 91 KiB
* `d_a_npc_bbrvlNP`: 90 KiB
* `d_a_e_bcNP`: 87 KiB
* `d_a_b_asuraNP`: 76 KiB
