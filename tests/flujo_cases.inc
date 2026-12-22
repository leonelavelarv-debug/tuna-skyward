// Datos sintéticos. Comparar el resultado del dibujo base y el de los
// destinos alternados, pasando varias veces por cada posición de la reserva.
static void flowCases(Renderer::Impl& im,Renderer& r,EfbTarget& src) {
    if (!ss_flujo::requested()) return;
    auto& t=ss_flujo::trial;
    t.init();
    assert((t.mode==4 || t.mode==5 || t.syncTrial()) && !ss_cs::requested());
    if (t.mode==5) {
        for (unsigned route:{0,3,3,0}) {
            assert(t.route()==route && ss_flujo::narrow.load()==(route==3));
            t.w.eligible=1;
            t.report();
        }
        assert(t.step==0);
        t={};
        puts("OK flujo ABBA de índices directos");
        return;
    }
    auto& p=*im.cur;
    std::vector<uint32_t> data(640*528);
    uint32_t seed=789;
    auto make=[](unsigned id,int w,int h,int pf) {
        Item a{};
        a.type=IT_COPY;
        a.copyPixFmt=pf;
        a.copy[1]=336|(224<<10);
        a.copy[2]=(w-1)|((h-1)<<10);
        a.copy[3]=id;
        a.copy[9]=6<<4;
        return a;
    };
    auto a=make(901,152,85,1),b=make(902,42,76,0),c=make(903,152,85,0);
    for (unsigned flag:{1u<<9,1u<<15,1u<<14}) {
        auto excluded=a;
        excluded.copy[9]|=flag;
        assert(!ss_flujo::target(excluded,152,85));
    }
    auto depth=a;
    depth.copyPixFmt=3;
    assert(!ss_flujo::target(depth,152,85));
    auto other=a;
    other.copy[9]=3<<4;
    assert(!ss_flujo::target(other,152,85));
    auto run=[&](const Item& it,unsigned route) {
        const int w=1+(it.copy[2]&1023),h=1+((it.copy[2]>>10)&1023);
        t.step=route;
        const unsigned n=t.w.targets,sw=t.w.swapped;
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D,src.color);
        glTexSubImage2D(GL_TEXTURE_2D,0,0,0,640,528,GL_RGBA,GL_UNSIGNED_BYTE,data.data());
        glBindFramebuffer(GL_FRAMEBUFFER,src.fbo);
        glDepthMask(GL_TRUE);
        glDisable(GL_SCISSOR_TEST);
        glClearDepthf(.5f);
        glClear(GL_DEPTH_BUFFER_BIT);
        p.items={it};
        ++p.number;
        sTunaSSEfbPf=it.copyPixFmt;
        im.execute(src,nullptr,nullptr,HudMode::Inline,r);
        assert(t.w.targets==n+1 && t.w.swapped==sw+unsigned(t.route()==2));
        GLint f=0;
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&f);
        assert(GLuint(f)==src.fbo);
        const auto& dst=im.copies.at(copyKey(0,it.copy[3]<<5));
        assert(dst.frame==p.number && dst.w==w && dst.h==h);
        std::vector<uint32_t> pixels(w*h+1);
        glReadPixels(336,528-225,1,1,GL_RGBA,GL_UNSIGNED_BYTE,&pixels.back());
        glBindFramebuffer(GL_FRAMEBUFFER,dst.fbo);
        glReadPixels(0,0,w,h,GL_RGBA,GL_UNSIGNED_BYTE,pixels.data());
        assert(glGetError()==GL_NO_ERROR);
        return pixels;
    };
    size_t checked=0;
    if (t.syncTrial()) {
        for (auto& x:data) x=(seed=1664525*seed+1013904223);
        for (unsigned step=0;step<4;++step) {
            assert(t.step==(t.mode==6?step:0));
            assert(t.route()==((t.mode==7 || step==1 || step==2)?6u:0u));
            assert(ss_sinc::enabled.load()==(t.route()==6));
            assert(!ss_flujo::narrow.load());
            auto before=run(a,t.step);
            assert(before==run(a,t.step));
            run(b,t.step);
            run(c,t.step);
            assert(ss_sinc::stats.probes==2 && !t.w.swapped && !t.w.errors);
            t.report(4);
        }
        assert(t.step==0);
        ss_sinc::enabled=false;
        t={};
        puts("OK sincronía, 152x85, formato, tiempos y secuencia");
        return;
    }
    for (unsigned pass=0;pass<11;++pass) {
        for (auto& x:data) x=(seed=1664525*seed+1013904223);
        for (auto it:{a,b,c}) {
            if (pass%2) {
                it.copy[9]|=ss_copies::clear;
                it.copyCmode=24;
                it.copyZmode=16;
                it.copy[6]=0x53cf;
            }
            auto control=run(it,0);
            auto key=copyKey(0,it.copy[3]<<5);
            const GLuint old=im.copies.at(key).tex;
            assert(control==run(it,pass%2?4:3));
            assert(old!=im.copies.at(key).tex);
            checked+=control.size()-1;
        }
    }
    assert(t.w.targets==66 && t.w.swapped==33 && !t.w.errors && !t.w.failed && t.w.probes==3);
    for (const auto& alt:im.ssBank.slots) {
        assert(alt.tex && alt.fbo);
        for (const auto& x:im.copies) assert(alt.tex!=x.second.tex && alt.fbo!=x.second.fbo);
    }
    im.ssBank.disabled=true;
    const auto ref=run(a,0);
    im.ssBank.disabled=false;
    assert(ref==run(a,3));
    im.ssBank.destroy();
    assert(glGetError()==GL_NO_ERROR);
    t={};
    printf("OK flujo %zu píxeles RGBA, tres destinos, dos formatos y reserva sin alias\n",checked);
}
