#!/usr/bin/env python3
"""Paso 9. Contraste por pares de datos enviados al renderizador."""
import argparse
from pathlib import Path
from statistics import median
if __package__:
    from . import analizar_preparacion as prep
else:
    import analizar_preparacion as prep

REQUIRED=(prep.REQUIRED-{'[ss-flujo-inicio] modo=10'})|{'[ss-flujo-inicio] modo=11'}
COUNTS=('separados','cortos','cambios','errores','vertices','ids16','vs_B','fs_B',
        'estados_ahorro_B','otros_B')
TIMES=('estados_ms','ids_ms','cpu_preparar_ms')


def valid(w,pos):
    if not prep.valid(w,pos,11):
        return False
    try:
        r,d,v=w['datos'],w['prepara'],w['vbo']
        n=d['cuadros']
        if (r['paso']!=pos or r['ruta']!=d['ruta'] or r['cuadros']!=n or r['errores']
            or d['rapidos'] or d['intentos'] or n!=int(n)
            or any(r[k]!=int(r[k]) for k in COUNTS)
            or not r['cortos']<=r['separados']<=n or r['cambios']>n
            or r['vertices']<n or r['ids16']>r['vertices'] or r['ids16']<r['cortos']
            or bool(r['cortos'])!=bool(r['ids16'])
            or (r['cortos']==n and r['ids16']!=r['vertices'])
            or not 0<=r['estados_ahorro_B']<=r['vs_B']+r['fs_B']
            or min(r['fs_B'],r['vs_B'])<n*16 or not r['otros_B']
            or any(r[k]%16 for k in ('vs_B','fs_B','estados_ahorro_B'))
            or (not r['separados'] and (r['estados_ahorro_B'] or r['fs_B']!=r['vs_B']))
            or (r['separados']==n and r['estados_ahorro_B']!=r['vs_B']+r['fs_B'])
            or r['cpu_preparar_ms']<=0 or v['prueba']!=n or v['parciales']>n
            or not 0<=v['ahorro_KiB']<=v['total_KiB'] or v['subida_ms']<=0
            or r['otros_B']/1024/n+.03<v['total_KiB']-v['ahorro_KiB']
            or r['estados_ms']+r['ids_ms']+v['subida_ms']>d['subir_ms']+.005):
            return False
        if r['ruta']==12:
            return r['separados']>=.9*n and r['estados_ahorro_B']>0
        return r['separados']<=.1*n
    except (KeyError,TypeError,ValueError,OverflowError,ZeroDivisionError):
        return False


def pairs(rows):
    for a,b in prep.pairs(rows,valid):
        # Igualar también los vértices originales y el VBO antes de la reutilización.
        try:
            count=[w['datos']['vertices']/w['datos']['cuadros'] for w in (a,b)]
            vbo=[w['vbo']['total_KiB'] for w in (a,b)]
            if all(min(x)>0 and max(x)<=1.05*min(x) for x in (count,vbo)):
                yield a,b
        except (KeyError,ZeroDivisionError):
            continue


def measure(rows):
    r=prep.measure(rows)
    n=r['n']
    for k in COUNTS:
        r[k]=sum(w['datos'][k] for w in rows)
    for k in TIMES:
        r[k]=sum(w['datos'][k]*w['datos']['cuadros'] for w in rows)/n
    r['vbo_ms']=sum(w['vbo']['subida_ms']*w['datos']['cuadros'] for w in rows)/n
    r['resto']=max(0,r['subir_ms']-r['estados_ms']-r['ids_ms']-r['vbo_ms'])
    r['ids_B']=r['vertices']*4-r['ids16']*2
    r['datos']=(r['fs_B']+r['vs_B']+r['ids_B'])/1024/n
    r['total']=r['datos']+r['otros_B']/1024/n
    r['evitados']=(r['estados_ahorro_B']+r['ids16']*2)/1024/n
    return r


def report(lines):
    lines=list(lines)
    lines=lines[max((i for i,l in enumerate(lines) if l.startswith('== Tuna Skyward')),default=0):]
    rows,seen=prep.base.parse(lines)
    if '[ss-flujo-inicio] modo=11' not in seen:
        return 'Falta el modo 11 del paso 9. Revisa env.txt y la versión instalada.'
    for tag,expected in (('datos','rev=9 worker=1 texturas=1'),('prepara','rev=8 worker=1')):
        marker=f'[ss-{tag}-inicio]'
        hits=[l.strip() for l in lines if marker in l]
        if len(hits)!=1 or not hits[0].endswith(marker+' '+expected):
            return 'Falta confirmar las texturas de datos y la subida en otro hilo. Mantener el perfil habitual.'
    if not REQUIRED<=seen:
        return 'Perfil incompleto. Revisa GXHILO, FRENO, FETCH y FILA.'
    ps=list(pairs(rows))
    ab=sum(x['flujo']['paso']==0 for x,_ in ps)
    ba=len(ps)-ab
    out=[f'Paso 9 activo. Última sesión con {len(rows)} ventanas.',
         f'{len(ps)} pares comparables, {ab} A-B y {ba} B-A.']
    bad=any(w.get('flujo',{}).get('fallos',0) or w.get('flujo-gpu',{}).get('fallos',0)
            or w.get('datos',{}).get('errores',0)
            or (w.get('flujo',{}).get('aptos',0) and
                (w.get('prepara',{}).get('invalidos',0) or w['presenta'].get('negras',0)))
            for w in rows)
    if bad:
        out.append('Aviso de ejecución o de imagen. Mantener el perfil habitual.')
    if not ps:
        out.append('Sin pares válidos. Conserva el registro para revisar la carga y los contadores.')
        return '\n'.join(out)
    a,b=(measure(g) for g in zip(*ps))
    for title,r in [('A habitual',a),('B datos compactos',b)]:
        out.extend([
           f"{title} · {r['n']} imágenes, {r['fps']:.3f} FPS, {r['recorded']:.3f} grabados/s, p95 mediano {r['tail']:g} ms.",
           f"  Por imagen, estados e identificadores {r['datos']:.1f} KiB, total de datos de dibujo {r['total']:.1f} KiB.",
           f"  Estados separados {r['separados']:.0f}/{r['n']}, identificadores cortos {r['cortos']:.0f}/{r['n']}, cambios de formato {r['cambios']:.0f}.",
           f"  Preparación {r['preparar_ms']:.2f} ms, CPU del preparador {r['cpu_preparar_ms']:.2f}, construcción {r['construir_ms']:.2f}, subida {r['subir_ms']:.2f}.",
           f"  Dentro de la subida, VBO {r['vbo_ms']:.2f}, estados {r['estados_ms']:.2f}, identificadores {r['ids_ms']:.2f}, resto {r['resto']:.2f} ms.",
           f"  Render {r['render_ms']:.2f}, espera {r['delay']:.2f}, publicación a toma {r['edad_ms']:.2f} ms."
        ])
    gains=[(y['presenta']['nuevas']/y['presenta']['segundos'])/
           (x['presenta']['nuevas']/x['presenta']['segundos'])-1 for x,y in ps]
    wins=sum(g>0 for g in gains)
    gain=b['fps']/a['fps']-1
    out.extend([f"B evitó {b['evitados']:.1f} KiB por imagen frente al mismo contenido sin compactar.",
                f"FPS {gain:+.2%}. Mejora en {wins}/{len(ps)} pares, mediana {median(gains):+.2%}."])
    if len(ps)<6 or min(ab,ba)<2:
        out.append('Muestra exploratoria. Se necesitan seis pares, dos como mínimo en cada orden.')
    elif (not bad and gain>=.05 and 2*wins>len(ps) and b['tail']<=a['tail']
          and b['recorded']>=a['recorded']*.98 and b['ratio']>=a['ratio']*.95
          and b['edad_ms']<=a['edad_ms'] and b['subir_ms']<a['subir_ms']
          and b['total']<a['total'] and b['cortos']>=.90*b['n']):
        out.append('Supera el criterio numérico. Verifica imagen, controles y audio antes de adoptarla.')
        return '\n'.join(out)
    out.append('Mantener el perfil habitual. El análisis no cambia la consola.')
    return '\n'.join(out)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('registro',type=Path)
    args=parser.parse_args()
    print(report(args.registro.read_text(encoding='utf-8',errors='replace').splitlines()))
