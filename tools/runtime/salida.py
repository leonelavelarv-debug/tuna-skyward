"""Paso 7. Comparar la salida XFB y las copias EFB en ventanas comunes."""

# El modo interno 3 de ss_xfb activa los contadores pero no su alternancia.
# La decisión durante cada cuadro se toma únicamente en ss_flujo::Trial.
EDITS={
    'gl_renderer.cpp': (
        ('    if (ss_flujo::trial.mode==8 &&\n        !ssDirecto.init(',
         '''    if (ss_flujo::trial.mode==9 && (ss_xfb::trial.mode!=3 || !ss_xfb::program)) {
        ss_flujo::trial.mode=0;
        ss_xfb::trial={};
        port_log("[ss-salida] programa XFB ausente, se conserva la ruta habitual");
    }
    if ((ss_flujo::trial.mode==8 || ss_flujo::trial.mode==9) &&
        !ssDirecto.init('''),
        ('        port_log("[ss-directo] prueba no superada, se conserva la copia habitual");',
         '''        if (ss_xfb::trial.mode==3) ss_xfb::trial={};
        port_log("[ss-directo] prueba no superada, se conserva la copia habitual");'''),
        ('if (ssFlow.mode==8 && ssFlow.route()==8 && ssDirecto.one.id &&',
         'if (ssFlow.usesEfb() && ssDirecto.one.id &&'),
        ('useView=ssXfb.active() && ss_xfb::program;',
         '''useView=ss_xfb::program && (ssXfb.active() ||
                            (ssXfb.mode==3 && ssFlow.usesXfb() && !gTunaCaptureFrames));'''),
    ),
    'host.cpp': (
        ('    const unsigned ssMode=ss_xfb::requested();',
         '    const unsigned ssMode=ss_flujo::requested()==9 ? 3u : ss_xfb::requested();'),
        ('    if (getenv("TUNA_SS_XFB"))',
         '''    if (ssMode==3)
        port_log("[ss-salida-inicio] rev=7 shader=%u",unsigned(ss_xfb::trial.mode==3 && ss_xfb::program));
    if (ssMode!=3 && getenv("TUNA_SS_XFB"))'''),
        ('(ss_flujo::trial.mode==8 ? 5.0 : 10.0)', '(ss_flujo::trial.mode>=8 ? 5.0 : 10.0)'),
        # Conservar los acumulados hasta después de ss-presenta. Los tiempos
        # incluyen todas las repeticiones. No se mide la GPU por separado.
        ('            tUpd = tRender = tPresent = tSwap = tRenderMax = tSwapMax = 0;',
         '''            const double ssPresentMs=tPresent*1e3,ssSwapMs=tSwap*1e3;
            tUpd = tRender = tPresent = tSwap = tRenderMax = tSwapMax = 0;'''),
        ('            ss_flujo::trial.report(recorded);',
         '''            if (ss_flujo::trial.mode==9) {
                const auto& c=ssXfb.counts;
                port_log("[ss-salida] paso=%u ruta=%u cuadros=%u xfb=%u aptas=%u directas=%u guardadas=%u presentar_ms=%.3f swap_ms=%.3f",
                         ss_flujo::trial.step,ss_flujo::trial.route(),c.frames,c.displays,c.eligible,
                         c.direct,c.restored,ssPresentMs,ssSwapMs);
                ssXfb.next();
            }
            ss_flujo::trial.report(recorded);'''),
        ('            if (ssXfb.mode) {','            if (ssXfb.mode && ssXfb.mode!=3) {'),
    )
}

def patch(files,reverse=False):
    result=files.copy()
    for name,edits in EDITS.items():
        s=files[name]
        for old,new in edits:
            a,b=(new,old) if reverse else (old,new)
            if s.count(a)!=1 or (not reverse and b in s):
                raise ValueError(f'Paso 7 parcial o cambio local en {name} junto a {old.strip()[:54]}')
            s=s.replace(a,b)
        result[name]=s
    return result
