#!/usr/bin/env python3
"""Compara A-B y B-A adyacentes del paso 8 sin mezclar sesiones ni ventanas."""
import argparse
import math
from pathlib import Path
if __package__:
    from . import analizar_flujo as base
else:
    import analizar_flujo as base

TIMES = ('publicar_ms','cola_ms','construir_ms','subir_ms','entregar_ms','edad_ms',
         'copia_ms','previo_ms','antes_ms')
COUNTS = ('cuadros','rapidos','intentos','usados','invalidos','bp','tex','xf','estados')
REQUIRED = {'[ss-gxhilo-inicio]','[ss-freno]','[ss-fetch-inicio]',
            '[ss-fila] modo=1 ruta=1','[ss-flujo-inicio] modo=10'}

def valid(row, pos, trial=10):
    try:
        if not base.valid_window(row,pos,trial):
            return False
        p,f,q,d,e=(row[tag] for tag in ('presenta','flujo','flujo-cola','prepara','flujo-efb'))
        n=f['cuadros']
        if any(not math.isfinite(v) or v<0 for data in row.values() for v in data.values()):
            return False
        if any(d[k]!=int(d[k]) for k in COUNTS):
            return False
        if any(d[k]<0 for k in TIMES):
            return False
        if (d['paso']!=pos or d['ruta']!=f['ruta'] or n!=d['cuadros'] or d['invalidos']
            or f['i16_directos'] or q['consultas'] or not .90*n<=e['con_fila']<=n
            or not 0<=d['usados']<=d['intentos']<=n or d['usados']>d['rapidos']
            or d['rapidos']>n or d['antes_ms']>d['previo_ms']+.002
            or (not d['usados'] and d['antes_ms']>0)
            or (not d['intentos'] and (d['copia_ms'] or d['previo_ms']))
            or d['construir_ms']<=0 or d['subir_ms']<=0 or d['presentar_ms']<=0
            or abs(d['construir_ms']+d['subir_ms']-q['preparar_ms'])>.004
            or abs(sum(d[k] for k in TIMES[:5])+q['listo_ms']-d['edad_ms'])>.006
            or (d['presentar_ms']+d['swap_ms']+p['espera_ms']+f['render_ms']*n)>p['segundos']*1000+2):
            return False
        # Se tolera el cuadro que ya se estaba preparando al cambiar de fase.
        if f['ruta']==11:
            return d['rapidos']>=.90*n and d['xf']+d['bp']+d['tex']+d['estados']>0
        return d['rapidos']<=.10*n and d['intentos']<=.10*n
    except (KeyError,TypeError,ValueError,OverflowError,ZeroDivisionError):
        return False

def pairs(rows,check=valid):
    for i in range(len(rows)-1):
        first,second=rows[i:i+2]
        start=first.get('flujo',{}).get('paso')
        if start not in (0,2):
            continue
        if not check(first,int(start)) or not check(second,int(start)+1):
            continue
        try:
            metrics=[([w['vbo'][k] for w in (first,second)],1.05) for k in ('lotes','indices')]
            for tag,key in (('flujo','copias'),('flujo-efb','color')):
                metrics.append(([w[tag][key]/w['flujo']['cuadros'] for w in (first,second)],1.10))
            if any(min(v)<=0 or max(v)>min(v)*limit for v,limit in metrics):
                continue
        except (KeyError,ZeroDivisionError):
            continue
        yield (first,second) if start==0 else (second,first)

def measure(rows):
    result=base.summary(rows)
    n=sum(w['prepara']['cuadros'] for w in rows)
    for k in TIMES:
        result[k]=sum(w['prepara'][k]*w['prepara']['cuadros'] for w in rows)/n
    for k in (*COUNTS[1:],'presentar_ms','swap_ms'):
        result[k]=sum(w['prepara'][k] for w in rows)/n
    result['ms']=1000/result['fps']
    result['fuera']=result['preparar_ms']-result['solape_ms']
    result['repite']=sum(w['presenta']['repetidas'] for w in rows)/n
    result['ventanas']=len(rows)
    result['n']=int(n)
    return result

def report(lines):
    lines=list(lines)
    lines=lines[max((i for i,l in enumerate(lines) if l.startswith('== Tuna Skyward')),default=0):]
    rows,seen=base.parse(lines)
    if '[ss-flujo-inicio] modo=10' not in seen:
        return 'Falta el modo 10 del paso 8. Revisa env.txt y la versión instalada.'
    boot=[l.strip() for l in lines if '[ss-prepara-inicio]' in l]
    if len(boot)!=1 or not boot[0].endswith('[ss-prepara-inicio] rev=8 worker=1'):
        return 'No se confirmó la subida en el hilo de preparación. Mantener el control y revisar el registro.'
    if not REQUIRED<=seen:
        return 'Perfil incompleto o arranque en curso. Mantener el control y revisar GXHILO, FRENO, FETCH y FILA.'
    out=['Paso 8 activo. Preparación GX con subida en otro hilo.',
         f'Última sesión con {len(rows)} ventanas.']
    bad=any(w.get('flujo',{}).get('fallos',0) or w.get('flujo-gpu',{}).get('fallos',0)
            or (w.get('flujo',{}).get('aptos',0) and
                (w.get('prepara',{}).get('invalidos',0) or w['presenta'].get('negras',0)))
            for w in rows)
    if bad:
        out.append('Fallo, tiempos inválidos o imagen negra con actividad. No se recomienda activar la variante.')
    ps=list(pairs(rows))
    ab=sum(x['flujo']['paso']==0 for x,y in ps)
    ba=len(ps)-ab
    out.append(f'{len(ps)} pares comparables, {ab} A-B y {ba} B-A.')
    if not ps:
        out.append('No hay pares de carga similar. Mantener el control y conservar el archivo.')
        return '\n'.join(out)
    a,b=[measure([p[j] for p in ps]) for j in (0,1)]
    for title,m in [('A habitual',a),('B preparación',b)]:
        out.extend([
          f"{title} · {m['n']} imágenes, {m['fps']:.3f} FPS nuevos, {m['recorded']:.3f} grabados/s, {m['ms']:.2f} ms/imagen, p95 mediano {m['tail']:g} ms.",
          f"  Render {m['render_ms']:.2f}, espera {m['delay']:.2f}, presentación {m['presentar_ms']:.2f}, intercambio {m['swap_ms']:.2f} ms.",
          f"  Publicación a pedido {m['publicar_ms']:.3f}, cola {m['cola_ms']:.3f}, construcción final {m['construir_ms']:.2f}, subida {m['subir_ms']:.2f}, entrega {m['entregar_ms']:.2f} ms.",
          f"  Preparación final {m['preparar_ms']:.2f}, en paralelo {m['solape_ms']:.2f}, fuera del render anterior {m['fuera']:.2f}, publicación a toma {m['edad_ms']:.2f} ms.",
          f"  Ruta rápida {m['rapidos']:.1%}, prefijo utilizado {m['usados']:.1%}, copia {m['copia_ms']:.2f}, trabajo previo {m['previo_ms']:.2f}, útil antes de publicar {m['antes_ms']:.2f} ms.",
          f"  Por imagen, BP omitidas {m['bp']:.1f}, enlaces repetidos {m['tex']:.1f}, palabras XF en bloque {m['xf']:.1f}, consultas rápidas de estado {m['estados']:.1f}."
        ])
    wins=sum(base.summary([y])['fps']>base.summary([x])['fps'] for x,y in ps)
    gain=b['fps']/a['fps']-1
    out.append(f'Cambio en FPS {gain:+.2%}. Mejora en {wins}/{len(ps)} pares.')
    if len(ps)<6 or min(ab,ba)<2:
        out.append('Muestra exploratoria. Se requieren seis pares, con al menos dos en cada orden.')
    elif (not bad and gain>=.05 and 2*wins>len(ps) and b['tail']<=a['tail']
          and b['recorded']>=a['recorded']*.98 and b['ratio']>=a['ratio']*.95
          and b['edad_ms']<=a['edad_ms'] and b['preparar_ms']<a['preparar_ms']
          and b['usados']>=.5 and b['antes_ms']>0):
        out.append('Supera el criterio numérico. Verifica imagen, audio y respuesta del mando antes de adoptarla.')
        return '\n'.join(out)
    out.append('Mantener el control. El ensayo no cambia el perfil automáticamente.')
    return '\n'.join(out)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('registro',type=Path)
    args=parser.parse_args()
    print(report(args.registro.read_text(encoding='utf-8',errors='replace').splitlines()))
