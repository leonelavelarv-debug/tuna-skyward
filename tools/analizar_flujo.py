#!/usr/bin/env python3
"""Paso 4. Contrastes independientes dentro de un bloque simétrico."""
from statistics import median
from pathlib import Path
import re
import sys

SEQ=(0,1,3,2,2,3,1,0)
TITLES={0:'Control',1:'Adelanto',2:'Rotación',3:'Índices directos'}
TAGS=('presenta','flujo','flujo-cola','flujo-gpu','vbo')

def parse(lines):
    current=[]
    seen=set()
    for line in lines:
        if line.startswith('== Tuna Skyward'):
            current.clear()
            seen.clear()
        for flag in ('[ss-gxhilo-inicio]','[ss-freno]','[ss-flujo-inicio] modo=4',
                     '[ss-fetch-inicio]', '[ss-fila] modo=1 ruta=1'):
            if flag not in line: continue
            if flag=='[ss-fetch-inicio]' and 'prueba=1' not in line: continue
            if flag=='[ss-freno]' and '1 cuadro(s)' not in line: continue
            seen.add(flag)
        match=re.search(r'\[ss-([a-z-]+)\]',line)
        if not match or match[1] not in TAGS: continue
        key=match[1]
        if key=='presenta': current.append({})
        if current:
            if key in current[-1]: current[-1]['duplicate']=True
            current[-1][key]={k:float(v) for k,v in re.findall(r'\b(\w+)=(\d+(?:\.\d+)?)(?=\s|$)',line)}
    return current,seen

def valid_window(row,pos):
    p,f,q,g,v=[row[x] for x in TAGS]
    n=f['cuadros']
    if ('duplicate' in row or f['paso']!=pos or f['ruta']!=SEQ[pos] or f['modo']!=4 or
        n<1 or f['grabados']<=0 or not .90*n<=f['aptos']<=n or f['copias']<f['aptos'] or
        f['rotadas']!=(f['copias'] if SEQ[pos]==2 else 0) or f['fallos'] or g['fallos'] or
        not 0<=f['i16_directos']<=n or q['muestras']!=n or p['nuevas']!=n or v['cuadros']!=n or
        (SEQ[pos]!=3 and f['i16_directos']>.10*n) or
        p['negras'] or p['vsync']!=1 or p['modo']!=1 or p['ruta']!=1 or
        v['modo']!=1 or v['ruta']!=1 or p['p95_ms']<=0 or p['intervalos']<=0 or
        not 9<=p['segundos']<=12 or f['render_ms']<=0 or
        not 0<=q['permisos']<=q['consultas'] or
        not 0<=g['terminadas']<=g['pendientes']<=g['sondas'] or
        q['solape_ms']>q['preparar_ms']+.002):
        return False
    return all(d.get(key,-1)>=0 for d,key in (
        (f,'cpu_ms'),(f,'copias_ms'),(f,'cpu_copias_ms'),(p,'espera_ms'),
        (q,'listo_ms'),(q,'valla_ms'),(p,'repetidas')))

def compare_groups(rows,mode):
    # Empareja los extremos con la ruta elegida en el mismo bloque.
    # Las otras dos rutas pueden tener una carga distinta.
    accepted=[]
    for start in range(len(rows)-7):
        block=rows[start:start+8]
        try:
            if any(w['flujo']['paso']!=i or w['flujo']['ruta']!=SEQ[i] for i,w in enumerate(block)):
                continue
            group=[w for i,w in enumerate(block) if SEQ[i] in (0,mode)]
            if not all(valid_window(w,i) for i,w in enumerate(block) if SEQ[i] in (0,mode)): continue
            series=[[w['vbo'][k] for w in group] for k in ('lotes','indices')]
            series.append([w['flujo']['copias']/w['flujo']['cuadros'] for w in group])
            if all(min(v)>0 and max(v)<=min(v)*k for v,k in zip(series,(1.05,1.05,1.1))):
                accepted.append(group)
        except KeyError:
            continue
    return accepted

def summary(rows):
    def total(tag,key):
        return sum(w[tag][key] for w in rows)
    sec=total('presenta','segundos')
    n=total('presenta','nuevas')
    recorded=total('flujo','grabados')
    result=dict(fps=n/sec,recorded=recorded/sec,ratio=n/recorded,
                delay=total('presenta','espera_ms')/n,
                tail=median(w['presenta']['p95_ms'] for w in rows),
                native=total('flujo','i16_directos')/n, ahead=total('flujo-cola','permisos'),rotated=total('flujo','rotadas'),
                probes=total('flujo-gpu','sondas'),pending=total('flujo-gpu','pendientes'),
                complete=total('flujo-gpu','terminadas'))
    for tag,fields in (('flujo','render_ms cpu_ms copias_ms cpu_copias_ms'),
                       ('flujo-cola','preparar_ms solape_ms listo_ms valla_ms')):
        for key in fields.split():
            result[key]=sum(w[tag][key]*w['flujo']['cuadros'] for w in rows)/n
    return result

def show(a,title):
    return (f"  {title} — {a['fps']:.2f} FPS nuevos, {a['recorded']:.2f} grabados/s, "
            f"p95 mediano {a['tail']:g} ms. Render {a['render_ms']:.2f} ms, "
            f"espera {a['delay']:.2f} ms, copias {a['copias_ms']:.2f} ms "
            f"({a['cpu_copias_ms']:.2f} ms CPU).")

def report(lines):
    W,seen=parse(lines)
    if '[ss-flujo-inicio] modo=4' not in seen:
        return 'Sin comparación del paso 4. Comprueba TUNA_SS_FLUJO=4 y el ejecutable de la última sesión.'
    if len(seen)<5:
        return 'Falta confirmar GXHILO, FRENO, FETCH o FILA. Comprueba el perfil y el inicio del registro.'
    if not W: return 'Faltan ventanas completas.'
    out=[f'Última sesión con {len(W)} ventanas. Cada ciclo completo tarda unos 80 segundos.']
    issues=sum(w.get(tag,{}).get('fallos',0) for w in W for tag in ('flujo','flujo-gpu'))
    if issues: out.append(f'Se detectaron {issues:g} fallos. Volver al control.')
    keep=[]
    for mode in (1,2,3):
        groups=compare_groups(W,mode)
        label=TITLES[mode]
        out.append(f'{label} — {len(groups)} ciclos comparables')
        if not groups: continue
        pairs=[([g[0],g[3]],[g[1],g[2]]) for g in groups]
        a,b=[summary([w for g in pairs for w in g[i]]) for i in range(2)]
        wins=sum(summary(y)['fps']>summary(x)['fps'] for x,y in pairs)
        gain=b['fps']/a['fps']-1
        out.extend((show(a,TITLES[0]),show(b,label),
            f"  Cambio {gain:+.1%}. Mejoran {wins}/{len(groups)} ciclos. "
            f"Permisos {b['ahead']:g}, rotaciones {b['rotated']:g}, índices directos {b['native']:.1%}.",
            f"  Preparar {b['preparar_ms']:.2f} ms, coinciden con el render anterior {b['solape_ms']:.2f} ms. "
            f"Listo hasta consumo {b['listo_ms']:.2f} ms, valla {b['valla_ms']:.3f} ms.",
            f"  GPU pendiente al empezar en {b['pending']:g}/{b['probes']:g} sondas. "
            f"Terminó durante la copia en {b['complete']:g} de ellas."))
        if mode==1 and not b['ahead']:
            out.append('  No se observó ningún adelanto. No se atribuye una mejora a la cola.')
        elif mode==3 and b['native']<.9:
            out.append('  Menos del 90 % de cuadros con índices directos.')
        elif len(groups)<3:
            out.append(f'  Se requieren 3 ciclos válidos. Faltan {3-len(groups)}.')
        elif (not issues and gain>=.05 and 2*wins>len(groups) and b['tail']<=a['tail']
              and b['render_ms']<=a['render_ms']*1.02 and b['ratio']>=a['ratio']*.95
              and b['recorded']>=a['recorded']*.98):
            keep.append(label)
    if keep:
        out.append('Superan el criterio numérico ' + ', '.join(keep) + '. Verifica imagen, audio y respuesta antes de fijar un ajuste.')
    else:
        out.append('Mantener el control. Prueba en una zona exigente con cámara fija para estabilizar la carga.')
    return '\n'.join(out)

if __name__=='__main__':
    if len(sys.argv)!=2: sys.exit('Uso: python3 tools/analizar_flujo.py launcher.log')
    with Path(sys.argv[1]).open(errors='replace',encoding='utf-8') as src:
        print(report(src))
