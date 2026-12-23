#!/usr/bin/env python3
"""Pasos 4 a 9. Lectura y validación de ventanas de rendimiento."""
from statistics import median
from math import isfinite
from pathlib import Path
import re
import sys

SEQ=(0,1,3,2,2,3,1,0)
DIRECT=(0,3,3,0)
SYNC=(0,6,6,0)
EFB=(0,8,8,0)
OUTPUT=(0,10,8,9,9,8,10,0)
SEQUENCES={4:SEQ,5:DIRECT,6:SYNC,8:EFB,9:OUTPUT,10:(0,11,11,0),11:(0,12,12,0)}
SYNC_TIMES=('copia_ms','previo_ms','antes_ms','cola_ms','pedido_listo_ms','tarde_ms')
PHASES={'fbo_ms':'FBO','invalidar_ms':'invalidación','estado_ms':'estado',
        'uniformes_ms':'uniformes','texturas_ms':'texturas','dibujo_ms':'dibujo'}
TITLES={9:'XFB directo',10:'EFB + XFB',8:'EFB directo',6:'Preparación anticipada',0:'Control',1:'Adelanto',2:'Rotación',3:'Índices directos'}
TAGS=('presenta','flujo','flujo-cola','flujo-gpu','vbo')

def parse(lines,boot=None):
    current=[]
    seen=set()
    for line in lines:
        if line.startswith('== Tuna Skyward'):
            current.clear()
            seen.clear()
            if boot is not None: boot.clear()
        if boot is not None and ('[ss-directo61]' in line or '[ss-directo-inicio]' in line):
            boot.append(line[line.index('[ss-directo'):].strip())
        if boot is not None and '[ss-salida-inicio]' in line:
            boot.append(line[line.index('[ss-salida-inicio]'):].strip())
        if '[ss-directo-inicio]' in line:
            good=re.search(r'\bapi=(ARM|EXT)\b',line) and re.search(r'\bprueba=1\b',line)
            seen.add('directo-ok' if good else 'directo-fallo')
            if re.search(r'\bpar=1\b',line): seen.add('directo-par')
        for flag in ('[ss-gxhilo-inicio]','[ss-freno]','[ss-flujo-inicio] modo=4','[ss-flujo-inicio] modo=5','[ss-flujo-inicio] modo=6','[ss-flujo-inicio] modo=8','[ss-flujo-inicio] modo=9','[ss-flujo-inicio] modo=10','[ss-flujo-inicio] modo=11',
                     '[ss-fetch-inicio]', '[ss-fila] modo=1 ruta=1'):
            if flag not in line: continue
            if flag.startswith('[ss-flujo-inicio]') and not re.search(re.escape(flag)+r'(?=\s|$)',line): continue
            if flag=='[ss-fetch-inicio]' and 'prueba=1' not in line: continue
            if flag=='[ss-freno]' and '1 cuadro(s)' not in line: continue
            seen.add(flag)
        match=re.search(r'\[ss-([a-z0-9-]+)\]',line)
        if not match or match[1] not in (*TAGS,'flujo-efb','sinc','sinc-152','directo','salida','prepara','datos'): continue
        key=match[1]
        if key=='presenta': current.append({})
        if current:
            if key in current[-1]: current[-1]['duplicate']=True
            current[-1][key]={k:float(v) for k,v in re.findall(r'\b(\w+)=(\d+(?:\.\d+)?)(?=\s|$)',line)}
    return current,seen

def valid_window(row,pos,trial=4):
    p,f,q,g,v=[row[x] for x in TAGS]
    n=f['cuadros']
    seq=SEQUENCES[trial]
    dur=(4.8,6.0) if trial in (8,9,10,11) else (9,12)
    if ('duplicate' in row or f['paso']!=pos or f['ruta']!=seq[pos] or f['modo']!=trial or
        n<1 or f['grabados']<=0 or not .90*n<=f['aptos']<=n or f['copias']<f['aptos'] or
        f['rotadas']!=(f['copias'] if seq[pos]==2 else 0) or f['fallos'] or g['fallos'] or
        not 0<=f['i16_directos']<=n or q['muestras']!=n or p['nuevas']!=n or v['cuadros']!=n or
        (seq[pos]!=3 and f['i16_directos']>.10*n) or
        p['negras'] or p['vsync']!=1 or p['modo']!=1 or p['ruta']!=1 or
        v['modo']!=1 or v['ruta']!=1 or p['p95_ms']<=0 or p['intervalos']<=0 or
        not dur[0]<=p['segundos']<=dur[1] or f['render_ms']<=0 or
        not 0<=q['permisos']<=q['consultas'] or
        not 0<=g['terminadas']<=g['pendientes']<=g['sondas'] or
        q['solape_ms']>q['preparar_ms']+.002):
        return False
    if trial in (5,6,8,9,10,11):
        e=row['flujo-efb']
        if (e['cuadros']!=n or not 0<=e['con_fila']<=n or e['aciertos']<0 or
            e['color']<f['copias'] or e['color_ms']<=0 or q['permisos'] or
            (seq[pos]==3 and f['i16_directos']<.90*n)):
            return False
    if trial in (8,9):
        d=row['directo']
        if not all(isfinite(val) and val>=0 for fields in row.values() for val in fields.values()):
            return False
        if (d['ruta']!=seq[pos] or d['cuadros']!=n or d['candidatas']!=f['copias'] or
            f['i16_directos'] or f['copias_ms']<=0 or 2*d['pares']>d['directas'] or
            d['directas']+d['frias']>d['candidatas'] or
            (seq[pos] not in (8,10) and (d['directas'] or d['frias'])) or
            any(val!=int(val) for val in d.values())):
            return False
    if trial==9:
        x=row['salida']
        if (x['paso']!=pos or x['ruta']!=seq[pos] or x['cuadros']!=n or x['guardadas'] or
            any(x[k]!=int(x[k]) for k in ('xfb','aptas','directas')) or
            not .90*n<=x['aptas']<=n or x['xfb']!=n or
            x['directas']!=(x['aptas'] if seq[pos] in (9,10) else 0) or
            (seq[pos] in (8,10) and d['directas']<.90*d['candidatas']) or
            x['presentar_ms']<=0 or x['swap_ms']<0 or
            x['presentar_ms']+x['swap_ms']+p['espera_ms']+f['render_ms']*n>p['segundos']*1000+2):
            return False
    if trial==6:
        s=row['sinc']
        t=row['sinc-152']
        if not all(isfinite(val) and val>=0 for fields in row.values() for val in fields.values()):
            return False
        if (f['i16_directos'] or s['ruta']!=seq[pos] or s['cuadros']!=n or s['invalidos'] or
            not 0<=s['usados']<=s['intentos']<=n or s['tarde']>n or
            not all(s[k]>=0 for k in SYNC_TIMES) or s['pedido_listo_ms']<=0 or
            s['antes_ms']>s['previo_ms']+.002 or s['cola_ms']>s['pedido_listo_ms']+.002 or
            (s['intentos'] and s['cmd_KiB']<=0) or s['cmd_KiB']>1024 or
            (not s['usados'] and s['antes_ms']>0) or
            not all(t[k]>=0 for k in PHASES) or t['muestras']<0):
            return False
    return all(d.get(key,-1)>=0 for d,key in (
        (f,'cpu_ms'),(f,'copias_ms'),(f,'cpu_copias_ms'),(p,'espera_ms'),
        (q,'listo_ms'),(q,'valla_ms'),(p,'repetidas')))

def compare_groups(rows,mode,trial=4):
    # Empareja los extremos con la ruta elegida en el mismo bloque.
    # Para el paso 7 se exige el mismo bloque íntegro a las cuatro rutas.
    accepted=[]
    seq=SEQUENCES[trial]
    if mode not in seq or not mode: return []
    for start in range(len(rows)-len(seq)+1):
        block=rows[start:start+len(seq)]
        try:
            if any(w['flujo']['paso']!=i or w['flujo']['ruta']!=seq[i] for i,w in enumerate(block)):
                continue
            group=[w for i,w in enumerate(block) if seq[i] in (0,mode)]
            if not all(valid_window(w,i,trial) for i,w in enumerate(block) if trial==9 or seq[i] in (0,mode)): continue
            check=block if trial==9 else group
            series=[[w['vbo'][k] for w in check] for k in ('lotes','indices')]
            series.append([w['flujo']['copias']/w['flujo']['cuadros'] for w in check])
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
    if all(w['flujo']['modo'] in (5,6,8,9,10,11) for w in rows):
        result.update(row=total('flujo-efb','con_fila')/n,hits=total('flujo-efb','aciertos')/n,
                      colors=total('flujo-efb','color')/n,
                      color_ms=sum(w['flujo-efb']['color_ms']*w['flujo']['cuadros'] for w in rows)/n)
    if all(w['flujo']['modo']==9 for w in rows):
        result.update(present=total('salida','presentar_ms')/n,swap=total('salida','swap_ms')/n,
                      screen=total('salida','directas'),displays=total('salida','xfb'),
                      repeats=total('presenta','repetidas'),frame=sec*1000/n)
    if all(w['flujo']['modo'] in (8,9) for w in rows):
        count=total('directo','candidatas')
        result.update(direct=total('directo','directas'), candidates=count,
                      cold=total('directo','frias'), pairs=total('directo','pares'),
                      rate=total('directo','directas')/max(1,count))
    if all(w['flujo']['modo']==6 for w in rows):
        attempts=total('sinc','intentos')
        probes=total('sinc-152','muestras')
        result.update(used=total('sinc','usados')/n, attempts=attempts/n,
                      late=total('sinc','tarde')/n, samples=probes,
                      size=sum(w['sinc']['cmd_KiB']*w['sinc']['intentos'] for w in rows)/max(1,attempts))
        for key in SYNC_TIMES:
            result[key]=sum(w['sinc'][key]*w['sinc']['cuadros'] for w in rows)/n
        for key in PHASES:
            result[key]=sum(w['sinc-152'][key]*w['sinc-152']['muestras'] for w in rows)/max(1,probes)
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

def sync_details(out,a,b,pairs):
    for name,v in ((TITLES[0],a),(TITLES[6],b)):
        out.append(f"  {name} — trabajo previo en {v['attempts']:.1%}, aprovechado en {v['used']:.1%}. "
                   f"{v['size']:.1f} KiB por intento. Por cuadro, copia GX {v['copia_ms']:.2f} ms, "
                   f"preparación previa {v['previo_ms']:.2f} ms, aprovechados antes del pedido {v['antes_ms']:.2f} ms.")
        out.append(f"  Pedidos tardíos {v['late']:.1%} ({v['tarde_ms']:.2f} ms por cuadro). "
                   f"Cola {v['cola_ms']:.2f} ms, preparación final {v['preparar_ms']:.2f} ms, "
                   f"desde pedido hasta listo {v['pedido_listo_ms']:.2f} ms.")
        if v['samples']:
            costs=', '.join(f"{label} {v[k]:.3f}" for k,label in PHASES.items())
            largest=max(PHASES,key=v.get)
            out.append(f"  152 × 85, {v['samples']:g} muestras, ms por copia — {costs}. "
                       f"Mayor tiempo en {PHASES[largest]}.")
        else:
            out.append("  Sin muestras de la copia de 152 × 85.")
    out.append('  Las fases miden tiempo transcurrido en las llamadas del controlador. Pueden incluir esperas de GPU.')
    slow=[(x,y) for x,y in pairs if summary(x)['delay']>=5]
    if slow:
        p,q=[summary([w for pair in slow for w in pair[i]]) for i in range(2)]
        out.append(f"  Exploratorio, {len(slow)} ciclos con espera de control ≥5 ms. "
                   f"Espera {p['delay']:.2f} → {q['delay']:.2f} ms, "
                   f"FPS nuevos {p['fps']:.2f} → {q['fps']:.2f}. La decisión usa todos los ciclos.")

def adjacent_efb(rows):
    # Diagnóstico secundario únicamente. En cada ciclo usar 0-1 y 2-3,
    # sin reutilizar ventanas y sin cambiar el criterio de aceptación.
    paired=[]
    for a,b in zip(rows,rows[1:]):
        try:
            i,j=int(a['flujo']['paso']),int(b['flujo']['paso'])
            if (i,j) not in ((0,1),(2,3)): continue
            if not valid_window(a,i,8) or not valid_window(b,j,8): continue
            ctrl,test=(a,b) if i==0 else (b,a)
            if test['directo']['directas']<.90*test['directo']['candidatas']: continue
            work=[(a['vbo'][k],b['vbo'][k],1.05) for k in ('lotes','indices')]
            work.append((a['flujo']['copias']/a['flujo']['cuadros'],
                         b['flujo']['copias']/b['flujo']['cuadros'],1.1))
            if all(min(x,y)>0 and max(x,y)<=min(x,y)*limit for x,y,limit in work):
                paired.append((ctrl,test))
        except (KeyError,ValueError,OverflowError):
            continue
    if not paired:
        return '  Sin pares adyacentes de carga similar.'
    a,b=(summary(list(g)) for g in zip(*paired))
    return (f"  Análisis exploratorio de {len(paired)} pares adyacentes. "
            f"FPS nuevos {a['fps']:.2f} → {b['fps']:.2f}, "
            f"render {a['render_ms']:.2f} → {b['render_ms']:.2f} ms. "
            "Solo los ciclos completos pueden justificar el cambio.")

def report(lines,require_sync=False,require_direct=False,require_output=False):
    boot=[]
    W,seen=parse(lines,boot)
    trial=next((m for m in (9,8,6,5,4) if f'[ss-flujo-inicio] modo={m}' in seen),None)
    if require_direct and trial!=8:
        return 'Falta [ss-flujo-inicio] modo=8 en la última sesión. Revisa el paso 6 y el perfil.'
    if require_output and trial!=9:
        return 'Falta [ss-flujo-inicio] modo=9. Revisa la instalación del paso 7 y env.txt.'
    start=''
    if trial==9:
        screen=[s for s in boot if s.startswith('[ss-salida-inicio]')]
        if screen!=['[ss-salida-inicio] rev=7 shader=1']:
            return 'Salida XFB sin confirmar. Espera al menú. Con shader=0 omite la prueba larga y guarda launcher.log.'
        start='Paso 7 activo. Shader de salida XFB listo. '
    if trial in (8,9):
        headers=[s for s in boot if s.startswith('[ss-directo-inicio]')]
        if not headers:
            return 'Falta [ss-directo-inicio]. Espera al menú y vuelve a medir antes de iniciar la prueba larga.'
        if len(headers)!=1:
            return 'Hay varios arranques de EFB en la misma sesión. Mantener el control y revisar el registro.'
        fields=dict(re.findall(r'\b(\w+)=(\w+)',headers[0]))
        revision=fields.get('rev')
        if 'directo-ok' not in seen or 'directo-fallo' in seen:
            message='EFB directo desactivado. Se usó la copia habitual. Omite la prueba larga y guarda launcher.log.'
            if revision is None:
                return message+' El paso 6 original no registró la causa. Instala la revisión 6.1.'
            return '\n'.join([message]+boot)
        if revision=='61' and fields.get('variante') not in ('mascara','color'):
            return 'Registro de arranque 6.1 incompleto. Vuelve a medir antes de continuar.'
        if trial==9 and (revision!='61' or fields.get('par') not in ('0','1')):
            return 'Falta confirmar la revisión de EFB. Revisa el inicio del registro.'
        start+=(f"EFB directo validado en el arranque. API {fields['api']}, "
               f"variante {fields.get('variante','original')}, par={fields.get('par','?')}.\n")
        if not any('flujo' in w for w in W):
            return start+'Aún no hay muestras. Entra a la zona de prueba, mantén la cámara fija 4 minutos y vuelve a medir.'
    if require_sync and trial!=6:
        return 'Sin comparación del paso 5. Falta [ss-flujo-inicio] modo=6 en la última sesión.'
    if trial is None:
        return 'Sin comparación. Comprueba TUNA_SS_FLUJO y el ejecutable de la última sesión.'
    if len(seen-{'directo-ok','directo-fallo','directo-par'})!=5:
        return start+'Falta confirmar GXHILO, FRENO, FETCH o FILA. Comprueba el perfil y el inicio del registro.'
    if not W: return 'Faltan ventanas completas.'
    period=5 if trial in (8,9) else 10
    out=[start+f'Última sesión con {len(W)} ventanas. Cada ciclo completo tarda unos {period*len(SEQUENCES[trial])} segundos.']
    if trial in (8,9):
        active=[w['directo'] for w in W if w.get('directo',{}).get('ruta') in (8,10)]
        calls=sum(d.get('directas',0) for d in active)
        total=sum(d.get('candidatas',0) for d in active)
        direct_pairs=sum(d.get('pares',0) for d in active)
        out.append(f'Prueba de píxeles superada. En toda la variante se usaron {calls:g}/{total:g} copias directas y {direct_pairs:g} parejas.')
        if 'directo-par' not in seen:
            out.append('Solo se validó una salida por dibujo.')
    issues=sum(w.get(tag,{}).get('fallos',0) for w in W for tag in ('flujo','flujo-gpu'))
    if trial==9:
        screen=[w['salida'] for w in W if w.get('salida',{}).get('ruta') in (9,10)]
        out.append(f"XFB directo en {sum(w.get('directas',0) for w in screen):g} de "
                   f"{sum(w.get('xfb',0) for w in screen):g} salidas de pantalla en las rutas 9 y 10.")
        if any(w.get('flujo',{}).get('aptos',0) and w.get('salida',{}).get('ruta') in (9,10)
               and not w['salida'].get('directas',0) for w in W):
            out.append('Hay ventanas con carga EFB sin salidas directas. Revisa las copias finales de pantalla.')
    if trial in (8,9):
        if 'directo-par' not in seen and direct_pairs: issues+=1
        if any(w.get('flujo',{}).get('aptos',0)>0 and w.get('presenta',{}).get('negras',0)>0 for w in W):
            issues+=1
            out.append('Se registraron cuadros negros en una ventana con copias aptas.')
    if trial==6:
        issues+=sum(w.get('sinc',{}).get('invalidos',0) for w in W)
        if any(w.get('flujo',{}).get('aptos',0)>0 and w.get('presenta',{}).get('negras',0)>0 for w in W):
            out.append('Se registraron cuadros negros durante la carga medida. Verifica la imagen.')
            issues+=1
    if issues: out.append(f'Se detectaron {issues:g} fallos. Volver al control.')
    keep=[]
    for mode in {4:(1,2,3),5:(3,),6:(6,),8:(8,),9:(8,9,10)}[trial]:
        groups=compare_groups(W,mode,trial)
        label=TITLES[mode]
        out.append(f'{label} — {len(groups)} ciclos comparables')
        if trial==8 and len(groups)<3 and not issues: out.append(adjacent_efb(W))
        if not groups:
            if trial==8:
                out.append('  Sin ciclos completos comparables. Mantén la cámara fija y comprueba la actividad EFB.')
            if trial==6:
                data=[w['sinc'] for w in W if w.get('sinc',{}).get('ruta')==6]
                frames=sum(s.get('cuadros',0) for s in data)
                used=sum(s.get('usados',0) for s in data)
                if frames:
                    out.append(f'  En la variante se aprovechó el adelanto en {used:g}/{frames:g} cuadros. '
                               'Mantén la misma cámara en una zona con copias EFB por lo menos 4 minutos.')
                else:
                    out.append('  Sin muestras de la ruta 6. Comprueba el contexto compartido y las copias de la escena.')
            continue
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
        if trial==9:
            for title,v in ((TITLES[0],a),(label,b)):
                out.append(f"  {title} — {v['frame']:.2f} ms por imagen nueva, presentar {v['present']:.2f} ms, "
                           f"intercambio {v['swap']:.2f} ms, {v['repeats']:g} repeticiones. "
                           f"XFB directo {v['screen']:g}/{v['displays']:g}.")
        if trial in (8,9):
            out.append(f"  En ciclos comparables, {b['direct']:g}/{b['candidates']:g} directas ({b['rate']:.1%}), "
                       f"{b['pairs']:g} parejas y {b['cold']:g} destinos sin preparar.")
            out.append(f"  Tres regiones de posprocesado, {a['copias_ms']:.2f} → {b['copias_ms']:.2f} ms por cuadro. "
                       f"Todas las copias de color, {a['color_ms']:.2f} → {b['color_ms']:.2f} ms. Los tiempos se solapan.")
            if mode in (8,10) and (b['rate']<.9 or any(
                    w['directo']['directas']<.8*w['directo']['candidatas'] for _,ys in pairs for w in ys)):
                out.append('  Cobertura de EFB directo insuficiente. Revisa las direcciones y los cambios de tamaño.')
                continue
        if trial==6:
            sync_details(out,a,b,pairs)
            if a['used']>.10 or b['used']<.50 or b['antes_ms']<=0:
                out.append('  Activación insuficiente o mezcla de rutas. Revisa el trabajo previo y el contexto compartido.')
                continue
            if b['pedido_listo_ms']>=a['pedido_listo_ms']:
                out.append('  No se acortó el tiempo entre el pedido y el cuadro listo.')
                continue
        if trial in (5,6,8,9):
            for title,v in ((TITLES[0],a),(label,b)):
                out.append(f"  {title} — preparación {v['preparar_ms']:.2f} ms, fila en {v['row']:.1%} de cuadros, "
                           f"{v['hits']:.2f} aciertos y {v['colors']:.2f} copias de color por cuadro ({v['color_ms']:.2f} ms).")
            if a['row']<.90 or not a['hits']:
                out.append('  El control no mostró suficiente actividad de agrupación y caché EFB.')
                continue
            if b['row']<a['row']*.95 or b['hits']<a['hits']*.95 or b['colors']>a['colors']*1.05:
                out.append('  La variante perdió agrupación o reutilización, o aumentó las copias EFB.')
                continue
        if mode==1 and not b['ahead']:
            out.append('  No se observó ningún adelanto. No se atribuye una mejora a la cola.')
        elif mode==3 and b['native']<.9:
            out.append('  Menos del 90 % de cuadros con índices directos.')
        elif len(groups)<3:
            out.append(f'  Se requieren 3 ciclos válidos. Quedan por medir {3-len(groups)}.')
        elif (not issues and gain>=.05 and 2*wins>len(groups) and b['tail']<=a['tail']
              and b['render_ms']<=a['render_ms']*1.02 and b['ratio']>=a['ratio']*.95
              and b['recorded']>=a['recorded']*.98):
            keep.append(label)
    if keep:
        out.append('Superan el criterio numérico ' + ', '.join(keep) + '. Verifica imagen, audio y respuesta antes de fijar un ajuste.')
    else:
        out.append('Mantener el control. Solo cuentan ciclos con carga comparable y sin errores.')
    return '\n'.join(out)

if __name__=='__main__':
    if len(sys.argv)!=2 and sys.argv[2:] not in (['--sincronia'],['--directo'],['--salida']):
        sys.exit('Uso: python3 tools/analizar_flujo.py launcher.log [--sincronia|--directo|--salida]')
    with Path(sys.argv[1]).open(errors='replace',encoding='utf-8') as src:
        print(report(src,require_sync=sys.argv[2:]==['--sincronia'],require_direct=sys.argv[2:]==['--directo'],
                     require_output=sys.argv[2:]==['--salida']))
