// Ejecución real en un contexto EGL sin datos del juego.
static void directCases(Renderer::Impl& im,Renderer& r,EfbTarget& src) {
    auto& t=ss_flujo::trial;
    auto& p=*im.cur;
    auto& pipe=im.ssDirecto;
    t.init();
    assert(t.mode==8 && t.route()==0 && !ss_flujo::narrow && !ss_sinc::enabled);
    using ss_directo::independent;
    assert(independent({1,100,152,85},{2,1772,42,76}));
    assert(!independent({1,100,152,85},{2,1771,42,76}));
    assert(!independent({1,100,152,85},{1,2000,42,76}));
    assert(!independent({1,100,152,85},{2,0xfffffe,42,76}));
    assert(!pipe.init("ninguna",im.copyVao,kCopyVs,compileShader,linkProgram));
    glViewport(9,4,27,10);
    glEnable(GL_SCISSOR_TEST);
    glColorMask(1,0,0,1);
    // En la revisión inicial, incluso un error de otra fase rechazaba
    // un dibujo correcto porque solo se consultaba al final de verify.
    glEnable(GLenum(0xffffffffu));
    const bool supported=pipe.init(ss_efb::fetch.api,im.copyVao,kCopyVs,compileShader,linkProgram);
    GLint view[4]; GLboolean mask[4];
    glGetIntegerv(GL_VIEWPORT,view);
    glGetBooleanv(GL_COLOR_WRITEMASK,mask);
    assert(view[0]==9 && view[1]==4 && view[2]==27 && view[3]==10);
    assert(glIsEnabled(GL_SCISSOR_TEST) && mask[0] && !mask[1] && !mask[2] && mask[3]);
    assert(glGetError()==GL_NO_ERROR);
    if (std::getenv("SS_REQUIRE_DIRECT")) assert(supported && pipe.two.id);
    if (std::getenv("SS_REQUIRE_FALLBACK")) assert(!supported);
    if (!supported) {
        t={};
        puts("OK EFB directo sin soporte, se conserva la ruta habitual");
        return;
    }
    auto make=[](unsigned key,int w,int h,int pf) {
        Item it{};
        it.type=IT_COPY;
        it.copyPixFmt=pf;
        it.copy[1]=336|(224<<10);
        it.copy[2]=(w-1)|((h-1)<<10);
        it.copy[3]=key;
        it.copy[9]=6<<4;
        return it;
    };
    std::vector<uint32_t> input(640*528);
    uint32_t seed=3253;
    for (auto& word:input) word=seed=1664525u*seed+1013904223u;
    size_t checked=0;
    auto run=[&](const std::vector<Item>& items,unsigned step) {
        t.w={};
        t.step=step;
        p.items=items;
        ++p.number;
        glDisable(GL_SCISSOR_TEST);
        glColorMask(1,1,1,1);
        // Destruir el resultado anterior para evitar falsos positivos.
        for (const Item& it:items) if (it.type==IT_COPY) {
            auto old=im.copies.find(copyKey(0,it.copy[3]<<5));
            if (old==im.copies.end()) continue;
            glBindFramebuffer(GL_FRAMEBUFFER,old->second.fbo);
            glClearColor(1,0,1,0);
            glClear(GL_COLOR_BUFFER_BIT);
        }
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D,src.color);
        glTexSubImage2D(GL_TEXTURE_2D,0,0,0,640,528,GL_RGBA,GL_UNSIGNED_BYTE,input.data());
        glBindFramebuffer(GL_FRAMEBUFFER,src.fbo);
        glDepthMask(GL_TRUE);
        glClearDepthf(0.875f);
        glClear(GL_DEPTH_BUFFER_BIT);
        sTunaSSEfbPf=int(items.front().copyPixFmt);
        im.execute(src,nullptr,nullptr,HudMode::Inline,r);
        GLint bound=0;
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&bound);
        assert(GLuint(bound)==src.fbo);
        std::vector<uint32_t> result(640*528+2);
        glReadPixels(0,0,640,528,GL_RGBA,GL_UNSIGNED_BYTE,result.data());
        glReadPixels(336,303,1,1,GL_DEPTH_STENCIL,GL_UNSIGNED_INT_24_8,&result[input.size()]);
        glReadPixels(1,1,1,1,GL_DEPTH_STENCIL,GL_UNSIGNED_INT_24_8,&result.back());
        for (const Item& it:items) if (it.type==IT_COPY) {
            auto& dst=im.copies.at(copyKey(0,it.copy[3]<<5));
            assert(dst.frame==p.number);
            size_t at=result.size();
            result.resize(at+dst.w*dst.h);
            glBindFramebuffer(GL_FRAMEBUFFER,dst.fbo);
            glReadPixels(0,0,dst.w,dst.h,GL_RGBA,GL_UNSIGNED_BYTE,result.data()+at);
        }
        assert(glGetError()==GL_NO_ERROR);
        return result;
    };
    Item a=make(30000,152,85,1), b=make(33000,42,76,1), c=make(30003,42,76,1);
    run({a},1);
    assert(t.w.direct==0 && t.w.cold==1 && t.w.targets==1);
    auto compare=[&](std::vector<Item> batch,unsigned direct,unsigned pairs) {
        auto base=run(batch,0);
        const unsigned targets=t.w.targets;
        assert(!t.w.direct);
        auto alt=run(batch,1);
        assert(alt==base);
        assert(t.w.targets==targets && t.w.direct==direct && t.w.pairs==(pipe.two.id ? pairs:0));
        assert(!t.w.errors && !t.w.failed);
        checked+=alt.size()-input.size()-2;
    };
    Item marker{}; marker.type=IT_MARKER; marker.marker=MARK_PLAYER_BEGIN;
    Item draw{}; draw.type=IT_DRAW;
    for (unsigned pf:{0u,1u}) {
        a.copyPixFmt=b.copyPixFmt=c.copyPixFmt=pf;
        for (unsigned j=0;j<3;++j) {
            for (auto& word:input) word=seed=1664525u*seed+1013904223u;
            compare({a},1,0);
            compare({a,b},2,1);
            compare({b,a},2,1);
            compare({a,c},2,0);
            compare({a,marker,b,draw,c},3,0);
            Item cleared=b;
            cleared.copy[9]|=ss_copies::clear;
            cleared.copyCmode=24;
            cleared.copyZmode=16;
            cleared.copy[6]=0x9901;
            cleared.copy[7]=0x0a0b;
            cleared.copy[8]=0x123456;
            compare({a,cleared},2,1);
            compare({cleared,a},2,0);
        }
    }
    auto bad=a;
    bad.copy[1]++;
    compare({bad},0,0);
    bad=a; bad.copy[9]|=1u<<9;
    compare({bad},0,0);
    bad=a; bad.copyPixFmt=3;
    compare({bad},0,0);
    bad=a; bad.copy[9]=4u<<4;
    compare({bad},0,0);
    bad=b; bad.copyPixFmt=0;
    compare({a,bad},2,0);
    compare({a,a},1,0);
    ssKeptTest=a.copy[3]<<5;
    compare({a},0,0);
    ssKeptTest=0;
    pipe.two.destroy();
    compare({a,b},2,0);
    pipe.destroy();
    const auto dither=glIsEnabled(GL_DITHER);
    auto damage=[](GLenum type,std::string shader) {
        if (type==GL_FRAGMENT_SHADER) {
            const auto pos=shader.find("if (origin.z!=0)");
            assert(pos!=std::string::npos);
            shader.insert(pos,"c.r=1.0-c.r; ");
        }
        return compileShader(type,shader);
    };
    auto damageMasked=[&](GLenum type,const std::string& shader) {
        return shader.find("#define DIRECT_COLOR 1")!=std::string::npos ?
            compileShader(type,shader):damage(type,shader);
    };
    assert(pipe.init(ss_efb::fetch.api,im.copyVao,kCopyVs,damageMasked,linkProgram));
    assert(pipe.one.withColor && (!pipe.two.id || pipe.two.withColor));
    for (unsigned pf:{0u,1u}) {
        a.copyPixFmt=b.copyPixFmt=pf;
        glEnable(GL_DITHER);
        compare({a,b},2,1);
        assert(glIsEnabled(GL_DITHER));
        glDisable(GL_DITHER);
        compare({b},1,0);
        assert(!glIsEnabled(GL_DITHER));
    }
    if (dither) glEnable(GL_DITHER);
    pipe.destroy();
    // Si ambas variantes alteran los píxeles, la ruta debe quedar desactivada.
    assert(!pipe.init(ss_efb::fetch.api,im.copyVao,kCopyVs,damage,linkProgram));
    assert(!pipe.one.id && !pipe.two.id);
    // No enmascarar un error nuevo de GL con un segundo intento exitoso.
    unsigned programs=0;
    auto glError=[&](GLenum type,const std::string& shader) {
        if (type==GL_FRAGMENT_SHADER && !programs++) glEnable(GLenum(0xffffffffu));
        return compileShader(type,shader);
    };
    assert(!pipe.init(ss_efb::fetch.api,im.copyVao,kCopyVs,glError,linkProgram));
    assert(programs==1 && !pipe.one.id && !pipe.two.id);
    puts("OK 6.1 error previo, reintento de color, rechazo doble y restauración de dither");
    compare({a,b},0,0);
    t.init();
    for (unsigned route:{0,8,8,0}) {
        assert(t.route()==route);
        t.w.eligible=1;
        t.report();
    }
    assert(!t.step);
    t={};
    assert(glGetError()==GL_NO_ERROR);
    printf("OK EFB directo %zu píxeles de destino, alfa, orden, barreras, color y profundidad del EFB\n",checked);
}
