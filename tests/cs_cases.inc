// Comparar las rutas sobre el renderer generado, incluidas las dependencias
// de una lectura posterior, borrados y regiones no múltiplo de 8.
static void csCases(Renderer::Impl& im, Renderer& r, EfbTarget& src) {
    if (!ss_cs::requested()) return;
    auto& t=ss_cs::trial;
    auto& p=*im.cur;
    assert(ss_copies::batches()==0 && ss_cs::requested()==2);
    assert(!im.ssCs.program && im.ssCs.init());
    ss_cs::Batch guard;
    assert(!guard.add(4,4,0,0,1,1,false));
    assert(guard.add(4,5,0,0,1,1,false));
    assert(!guard.add(4,5,0,0,1,1,false));
    t={}; t.mode=2;
    t.report(); assert(t.step==0);
    std::vector<uint32_t> input(640*528);
    uint32_t seed=172;
    for (auto& word:input) word=seed=1664525u*seed+1013904223u;
    auto run=[&](const std::vector<Item>& items) {
        p.items=items;
        ++p.number;
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D,src.color);
        glTexSubImage2D(GL_TEXTURE_2D,0,0,0,640,528,GL_RGBA,GL_UNSIGNED_BYTE,input.data());
        glBindFramebuffer(GL_FRAMEBUFFER,src.fbo);
        glDisable(GL_SCISSOR_TEST);
        glDepthMask(GL_TRUE);
        glClearDepthf(0.75f);
        glClear(GL_DEPTH_BUFFER_BIT);
        sTunaSSEfbPf=int(items.front().copyPixFmt);
        im.execute(src,nullptr,nullptr,HudMode::Inline,r);
        GLint bound=0;
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&bound);
        assert(GLuint(bound)==src.fbo);
        assert(glGetError()==GL_NO_ERROR);
    };
    auto read=[&](const Item& it) {
        const auto& dst=im.copies.at(copyKey(0,it.copy[3]<<5));
        assert(dst.frame==p.number);
        glBindFramebuffer(GL_FRAMEBUFFER,dst.fbo);
        std::vector<uint32_t> pixels(dst.w*dst.h);
        glReadPixels(0,0,dst.w,dst.h,GL_RGBA,GL_UNSIGNED_BYTE,pixels.data());
        assert(glGetError()==GL_NO_ERROR);
        return pixels;
    };
    auto item=[](unsigned id,unsigned w,unsigned h,unsigned pf=1,unsigned fmt=6) {
        Item v{};
        v.type=IT_COPY;
        v.copyPixFmt=pf;
        v.copy[1]=w>=600 ? (58<<10) : (336|(224<<10));
        v.copy[2]=(w-1)|((h-1)<<10);
        v.copy[3]=id;
        v.copy[9]=fmt<<4;
        return v;
    };
    auto a=item(10101,152,85), b=item(10102,42,76), c=item(10103,170,304), d=item(10104,152,85);
    for (unsigned bit:{1u<<9,1u<<14,1u<<15}) {
        auto bad=a; bad.copy[9]|=bit;
        assert(!ss_cs::region(bad));
    }
    assert(!ss_cs::region(item(0,152,85,1,3)));
    assert(!ss_cs::region(item(0,152,85,3)) && !ss_cs::region(item(0,32,32,0)));
    auto dclear=d;
    dclear.copy[9]|=ss_copies::clear;
    dclear.copyCmode=24;
    dclear.copyZmode=16;
    dclear.copy[8]=0x600000;
    auto e=item(10105,152,85);
    std::vector<Item> items={a,b,c,dclear,e};
    t.mode=1;
    run(items);
    assert(!t.w.outputs && t.w.miss==5);
    t={};t.mode=2;
    std::vector<std::vector<uint32_t>> ref;
    size_t checked=0;
    for (unsigned phase=0;phase<4;++phase) {
        run(items);
        const bool active=phase==1 || phase==2;
        assert(t.active()==active && t.w.eligible==1 && t.w.candidates==5);
        assert(t.w.outputs==(active?5u:0u) && t.w.calls==(active?2u:0u));
        uint32_t z;
        glReadPixels(337,225,1,1,GL_DEPTH_STENCIL,GL_UNSIGNED_INT_24_8,&z);
        assert(std::abs(int(z>>8)-0x600000)<=1);
        for (unsigned j=0;j<items.size();++j) {
            auto buffer=read(items[j]);
            if (!phase) ref.push_back(buffer);
            if (active) checked+=buffer.size();
            assert(buffer==ref[j]);
            if (j==4) assert(std::all_of(buffer.begin(),buffer.end(),[](uint32_t u){return !u;}));
            else assert(buffer[0]!=buffer[1]);
        }
        t.report();
    }
    assert(t.step==0);
    for (auto it:{item(10106,152,85,0),item(10106,42,76,0),item(10106,600,340,1,4),
                  item(10106,608,340),item(10106,608,340,1,4),item(10106,152,85)}) {
        t={};t.mode=2;
        run({it});
        auto expected=read(it);
        t.step=1;
        t.w={};
        // Dejar en el destino un contenido distinto al esperado.
        glDisable(GL_SCISSOR_TEST);
        glColorMask(1,1,1,1);
        glClearColor(0,0,0,0);
        glClear(GL_COLOR_BUFFER_BIT);
        run({it});
        assert(t.w.outputs==1 && read(it)==expected);
        checked+=expected.size();
    }
    // Marcador, otra conversión, otro formato y dibujo rompen el grupo.
    Item marker{};marker.type=IT_MARKER;marker.marker=MARK_PLAYER_BEGIN;
    Item draw{};draw.type=IT_DRAW;
    auto non=item(10107,152,85,1,3);
    t={};t.mode=1;
    run({a,marker,b,draw,c,non,d});
    assert(t.w.calls==4 && t.w.outputs==4);
    assert(read(a)==ref[0] && read(b)==ref[1] && read(c)==ref[2]);
    t.w={}; auto change=item(10102,42,76,0);
    run({a,change});
    assert(t.w.calls==2 && t.w.outputs==2);
    t.w={};
    run({a,a});
    assert(t.w.outputs==1 && read(a)==ref[0]);
    t={};
    im.ssCs.destroy();
    assert(glGetError()==GL_NO_ERROR);
    printf("OK CS %zu píxeles, alfa, dos formatos, lotes, Z, límites y ruta fría\n",checked);
}
