#include "datos_gles.inc"
extern "C" int64_t port_host_time_ns() {
    using namespace std::chrono;
    return duration_cast<nanoseconds>(steady_clock::now().time_since_epoch()).count();
}
namespace gpu {
static u32 ssKeptTest=0;
bool isKeptEfbCopy(u32 address) { return ssKeptTest && address==ssKeptTest; }
}

// Forzar contenido anterior distinto y comparar cada píxel con la ruta base.
static void postFxCases(Renderer::Impl& im,Renderer& r,EfbTarget& src) {
    auto& test=ss_postfx::test;
    test.start("10");
    assert(!test.mode);
    test.start("1");
    assert(test.active());
    test.next();
    assert(test.active());
    struct Shape { unsigned w,h,pf,fmt,half; };
    const Shape cases[]={{152,85,1,6,0},{152,85,0,6,0},{152,85,1,3,0},
                         {42,76,0,6,0},{84,152,0,6,1},{85,152,0,6,0}};
    for (auto s:cases) {
        Item it{};
        it.type=IT_COPY;
        it.copy[1]=336|(224<<10);
        it.copy[2]=(s.w-1)|((s.h-1)<<10);
        it.copy[3]=0x88444;
        it.copy[9]=(s.fmt<<4)|(s.half<<9)|ss_copies::clear;
        it.copyCmode=24;
        it.copyPixFmt=s.pf;
        assert(ss_postfx::eligible(it,640,528));
        assert(!ss_postfx::eligible(it,320,264));
        for (unsigned bit:{1u<<9,1u<<14,1u<<15}) {
            auto other=it;
            other.copy[9]^=bit;
            assert(!ss_postfx::eligible(other,640,528));
        }
        auto other=it;
        other.copyPixFmt=3;
        assert(!ss_postfx::eligible(other,640,528));
        other=it;
        ++other.copy[1];
        assert(!ss_postfx::eligible(other,640,528));
        other=it;
        ++other.copy[2];
        assert(!ss_postfx::eligible(other,640,528));
        test.start("2");
        std::vector<unsigned> ref;
        im.cur->items={it};
        for (unsigned phase=0;phase<4;phase++) {
            assert(test.active()==(phase==1 || phase==2));
            // La imagen inyectada ya está en el formato de esta copia.
            sTunaSSEfbPf=s.pf;
            glBindFramebuffer(GL_FRAMEBUFFER,src.fbo);
            glDisable(GL_SCISSOR_TEST);
            glColorMask(1,1,1,1);
            glClearColor(.7f,.4f,.2f,.8f);
            glClear(GL_COLOR_BUFFER_BIT);
            glEnable(GL_SCISSOR_TEST);
            glScissor(341,528-224-28,14,16);
            glClearColor(.1f,.7f,.9f,.1f);
            glClear(GL_COLOR_BUFFER_BIT);
            im.execute(src,nullptr,nullptr,HudMode::Inline,r);
            const bool direct=ss_copies::direct(it,ss_copies::batches(),640,528);
            auto& c=test.counts;
            assert(c.frames==1 && c.copies==unsigned(!direct));
            assert(c.saved==unsigned(test.active() && !direct));
            assert(c.total>=c.bind+c.hint);
            unsigned after=~0u;
            glReadPixels(341,528-224-15,1,1,GL_RGBA,GL_UNSIGNED_BYTE,&after);
            assert(after==0);
            auto& dst=im.copies.at(copyKey(0,it.copy[3]<<5));
            glBindFramebuffer(GL_FRAMEBUFFER,dst.fbo);
            std::vector<unsigned> pixels(dst.w*dst.h);
            glReadPixels(0,0,dst.w,dst.h,GL_RGBA,GL_UNSIGNED_BYTE,pixels.data());
            if (!phase) {
                ref=pixels;
                assert(std::any_of(ref.begin(),ref.end(),[&](unsigned x){return x!=ref.front();}));
            } else assert(ref==pixels);
            glDisable(GL_SCISSOR_TEST);
            glColorMask(1,1,1,1);
            glClearColor(0,1,0,1);
            glClear(GL_COLOR_BUFFER_BIT);
            assert(glGetError()==GL_NO_ERROR);
            test.next();
            assert(!test.counts.frames && !test.counts.saved);
        }
        assert(!test.active() && !test.step);
    }
    test.start(nullptr);
    puts("OK POSTFX, 6 combinaciones, píxeles y borrado del EFB");
}

// Comparar los píxeles muestreados (incluido el alfa) con el shader original.
// Misma dirección reciclada en varios formatos y tamaños del registro H700.
static void batchCases(Renderer::Impl& im, Renderer& r, EfbTarget& src) {
    const unsigned mode=ss_copies::batches();
    Item x{},y{};
    x.type=y.type=IT_DRAW;
    y.depthWrite=1;
    assert(sameBatchState(x,y)==bool(mode&1));
    x.depthTest=y.depthTest=1;
    assert(!sameBatchState(x,y));
    y=x;
    y.copyPixFmt=1;
    assert(!sameBatchState(x,y));
    auto out=r.createTarget(608,340);
    std::vector<uint32_t> noise(640*528);
    uint32_t seed=42;
    for (auto& value:noise) value=seed=1664525u*seed+1013904223u;
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D,src.color);
    glTexSubImage2D(GL_TEXTURE_2D,0,0,0,640,528,GL_RGBA,GL_UNSIGNED_BYTE,noise.data());
    for (int w:{32,152,600,608,152,32}) {
        const bool tile=w==32, large=w>=600;
        const int h=large?340:tile?32:85, left=large?0:tile?160:336, top=large?58:tile?456:224;
        Item it{};
        it.type=IT_COPY;
        it.copy[1]=left|(top<<10);
        it.copy[2]=(w-1)|((h-1)<<10);
        it.copy[3]=0x4d6cd;
        it.copy[9]=(large?4:6)<<4;
        it.copyPixFmt=tile?0:1;
        assert(ss_copies::direct(it,7,640,528)==!large);
        assert(ss_copies::largePost(it,640,528)==large);
        assert(!ss_copies::largePost(it,320,264));
        if (large) {
            auto other=it;
            other.copy[1]++;
            assert(!ss_copies::largePost(other,640,528));
            other=it;
            other.copy[2]--;
            assert(!ss_copies::largePost(other,640,528));
            other=it;
            other.copy[9]|=ss_copies::clear;
            assert(ss_copies::largePost(other,640,528));
        }
        assert(!ss_copies::direct(it,0,640,528));
        assert(!ss_copies::direct(it,7,320,264));
        for (unsigned bit:{1u<<9,1u<<14,1u<<15,1u<<4}) {
            auto other=it;
            other.copy[9]|=bit;
            assert(!ss_copies::direct(other,7,640,528));
            assert(!ss_copies::largePost(other,640,528));
        }
        auto depth=it;
        depth.copyPixFmt=3;
        assert(!ss_copies::direct(depth,7,640,528));
        assert(!ss_copies::largePost(depth,640,528));
        auto read=[&](bool blit) {
            glEnable(GL_SCISSOR_TEST);
            glScissor(0,0,1,1);
            glColorMask(0,0,0,0);
            ss_copies::Trace trace;
            im.doCopy(it,src,r,false,false,blit,&trace);
            assert(trace.bound && trace.bound<=trace.ready && trace.ready<=trace.submitted);
            auto& c=im.copies.at(copyKey(0,it.copy[3]<<5));
            const bool opaque=(blit && tile) || (large && (blit || ss_copies::postMode()==2));
            assert(c.format==(opaque?ss_render::opaque:GL_RGBA8));
            glColorMask(1,1,1,1);
            glBindFramebuffer(GL_FRAMEBUFFER,out.fbo);
            glViewport(0,0,w,h);
            glUseProgram(im.copyProgram);
            glBindVertexArray(im.copyVao);
            glActiveTexture(GL_TEXTURE0);
            glBindSampler(0,0);
            glBindTexture(GL_TEXTURE_2D,c.tex);
            glUniform4f(im.copyRectLoc,0,0,1,1);
            glUniform1i(im.copyDepthLoc,0);
            glUniform1i(im.copyModeLoc,0);
            glUniform1i(im.ssPairLoc,0);
            glUniform1i(sTunaSSAlphaOneLoc,0);
            glDrawArrays(GL_TRIANGLE_STRIP,0,4);
            std::vector<uint32_t> result(w*h);
            glReadPixels(0,0,w,h,GL_RGBA,GL_UNSIGNED_BYTE,result.data());
            assert(glGetError()==GL_NO_ERROR);
            return result;
        };
        auto ref=read(false), fast=read(true);
        assert(ref==fast);
        for (int j=0;j<h;++j) for (int i=0;i<w;++i)
            assert(fast[j*w+i]==(noise[(528-top-h+j)*640+left+i]|((tile || large)?0xff000000u:0u)));
    }
    r.destroyTarget(out);
    Item tile{},post{};
    tile.type=post.type=IT_COPY;
    tile.copy[1]=160|(456<<10);
    tile.copy[2]=31|(31<<10);
    tile.copy[3]=77;
    tile.copy[9]=(6<<4)|ss_copies::clear;
    tile.copyCmode=24;
    post.copy[1]=336|(224<<10);
    post.copy[2]=151|(84<<10);
    post.copy[3]=78;
    post.copy[9]=6<<4;
    post.copyPixFmt=1;
    im.cur->items={tile};
    im.execute(src,nullptr,nullptr,HudMode::Inline,r);
    GLint fbo=-1;
    glGetIntegerv(GL_FRAMEBUFFER_BINDING,&fbo);
    assert(GLuint(fbo)==src.fbo);
    uint32_t pixel=~0u;
    glReadPixels(160,50,1,1,GL_RGBA,GL_UNSIGNED_BYTE,&pixel);
    assert(pixel==0);
    im.cur->items={post};
    im.execute(src,nullptr,nullptr,HudMode::Inline,r);
    auto& stats=ss_copies::stats;
    assert(stats.tiles==unsigned(bool(mode&4)) && stats.post==unsigned(bool(mode&2)));
    assert(stats.keptState==((mode&1)?stats.tiles+stats.post:0));
    assert(glGetError()==GL_NO_ERROR);
    // Dos dibujos iguales en torno a un blit con borrado parcial. Comprobar
    // el programa reutilizado y el recorte y la máscara restaurados.
    const char* vs=R"(#version 320 es
layout(location=0) in vec3 pos;
void main(){gl_Position=vec4(pos,1.0);})";
    const char* fs=R"(#version 320 es
precision highp float;
out vec4 c;
void main(){c=vec4(1,0,0,1);})";
    GLuint program=linkProgram(compileShader(GL_VERTEX_SHADER,vs),compileShader(GL_FRAGMENT_SHADER,fs));
    assert(program);
    im.cur->uids.resize(1);
    glGenBuffers(1,&im.vbo);
    glGenBuffers(1,&im.ibo);
    float verts[]={-1,-1,0,3,-1,0,-1,3,0};
    uint32_t idx[]={0,1,2};
    glBindVertexArray(0);
    glBindBuffer(GL_ARRAY_BUFFER,im.vbo);
    glBufferData(GL_ARRAY_BUFFER,sizeof(verts),verts,GL_STATIC_DRAW);
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,im.ibo);
    glBufferData(GL_ELEMENT_ARRAY_BUFFER,sizeof(idx),idx,GL_STATIC_DRAW);
    Item draw{};
    draw.type=IT_DRAW;
    draw.prim=GL_TRIANGLES;
    draw.program=program;
    draw.idxCount=3;
    draw.copyPixFmt=1;
    draw.vp[2]=640;
    draw.vp[3]=528;
    draw.sc[0]=336;
    draw.sc[1]=224;
    draw.sc[2]=340;
    draw.sc[3]=228;
    draw.colorMask=15;
    post.copy[9]|=ss_copies::clear;
    post.copyCmode=8;
    im.cur->items={draw,post,draw};
    const auto before=ss_render::profile.programs;
    im.execute(src,nullptr,nullptr,HudMode::Inline,r);
    assert(ss_render::profile.programs-before==((mode&3)==3 ? 1u : 2u));
    unsigned char rgba[8]{};
    glReadPixels(339,302,2,1,GL_RGBA,GL_UNSIGNED_BYTE,rgba);
    assert(rgba[0]==255 && rgba[1]==0 && rgba[2]==0 && rgba[3]==255);
    assert(rgba[4]==0 && rgba[5]==0 && rgba[6]==0);
    assert(glGetError()==GL_NO_ERROR);
    glDeleteBuffers(1,&im.ibo);
    glDeleteBuffers(1,&im.vbo);
    glDeleteProgram(program);
    for(int j=stats.frames;j<120;++j) stats.finish();
    // Ejecutar la ruta real de copias grandes, incluido el borrado y el
    // cambio A/B. El shader y el blit deben conservar los mismos destinos.
    Item large{};
    large.type=IT_COPY;
    large.copy[1]=58<<10;
    large.copy[2]=599|(339<<10);
    large.copy[3]=0x8f4772;
    large.copy[9]=(4<<4)|ss_copies::clear;
    large.copyPixFmt=1;
    large.copyCmode=24;
    im.cur->items={large};
    GLuint savedFbo=0;
    for (unsigned phase=0;phase<3;++phase) {
        const unsigned route=ss_copies::postMode()==2 ? phase%2 : ss_copies::postMode();
        assert(stats.postBlit()==bool(route));
        im.execute(src,nullptr,nullptr,HudMode::Inline,r);
        assert(stats.large600==1 && stats.large608==0 && stats.largeBlits==route && !stats.post);
        const auto& c=im.copies.at(copyKey(0,large.copy[3]<<5));
        if (phase) assert(savedFbo==c.fbo);
        savedFbo=c.fbo;
        assert(c.format==(ss_copies::postMode()?ss_render::opaque:GL_RGBA8));
        GLint bound=-1;
        glGetIntegerv(GL_FRAMEBUFFER_BINDING,&bound);
        assert(GLuint(bound)==src.fbo);
        uint32_t cleared=~0u;
        glReadPixels(1,150,1,1,GL_RGBA,GL_UNSIGNED_BYTE,&cleared);
        assert(!cleared && glGetError()==GL_NO_ERROR);
        stats.frames=119;
        stats.finish();
        assert(!stats.large600 && !stats.largeBlits && !stats.largeTime);
        stats.frames=119;
        stats.finish(); // bloque vacío
    }
    printf("OK post 600/608 modo=%u, píxeles, alfa y borrado\n",ss_copies::postMode());
    printf("OK blit y muestreo exacto, lotes=%u\n",mode);
}

#include "menu_efb_cases.inc"
#include "cs_cases.inc"
#include "efb_directo_cases.inc"
#include "flujo_cases.inc"
#include "xfb_cases.inc"

// Ejecutar la lista real. El primer destino se sobrescribe, el segundo se
// usa dos veces y un borrado entre copias debe modificar el color posterior.
static void replayCases(Renderer::Impl& im,Renderer& r,EfbTarget& src) {
    im.cur->frame=std::make_shared<Frame>();
    im.cur->clearAR=0xff80;
    im.cur->clearGB=0x4020;
    glGenBuffers(8,im.eyeUbos);
    for (auto b:im.eyeUbos) {
        glBindBuffer(GL_UNIFORM_BUFFER,b);
        glBufferData(GL_UNIFORM_BUFFER,sizeof(EyeBlock),nullptr,GL_DYNAMIC_DRAW);
    }
    Item a{};
    a.type=IT_COPY;
    a.copyPixFmt=1;
    a.copy[3]=1;
    a.copy[2]=7|(7<<10);
    a.copy[9]=6<<4;
    Item b=a,c=a,zero=a,after=a;
    b.copy[3]=2;
    c.copy[1]=16;
    zero.copy[3]=3;
    zero.copy[9]|=ss_copies::clear;
    zero.copyCmode=24;
    after.copy[3]=4;
    im.cur->items={a,b,c,c,zero,after};
    im.execute(src,nullptr,nullptr,HudMode::Inline,r);
    assert(glGetError()==GL_NO_ERROR);
    const auto mode=ss_copies::flags();
    auto& stats=ss_copies::stats;
    const unsigned saved=(mode&1 ? (mode&2 ? 1 : 2) : 0)+(mode&2 ? 1 : 0);
    assert(stats.issued==6-saved && stats.dead+stats.reused==saved);
    assert(bool(stats.grouped)==bool(mode&4));
    for (unsigned key=1;key<=4;++key) {
        auto& dst=im.copies.at(copyKey(0,key<<5));
        glBindFramebuffer(GL_FRAMEBUFFER,dst.fbo);
        unsigned char pixel[4]{};
        glReadPixels(0,0,1,1,GL_RGBA,GL_UNSIGNED_BYTE,pixel);
        assert(glGetError()==GL_NO_ERROR);
        if (key==4) assert(!pixel[0] && !pixel[1] && !pixel[2] && !pixel[3]);
        else assert(pixel[0]==128 && pixel[1]==64 && pixel[2]==32 && pixel[3]==255);
    }
    printf("OK replay GLES modo=%u emitidas=%u omitidas=%u reutilizadas=%u agrupadas=%u\n",
           mode,stats.issued,stats.dead,stats.reused,stats.grouped);
    batchCases(im,r,src);
    menuCases(im,r,src);
    postFxCases(im,r,src);
    xfbCases(im,r,src);
    csCases(im,r,src);
    if (ss_flujo::requested()==11) datosGles();
    else if (ss_flujo::requested()==10) {
        auto& t=ss_flujo::trial;
        t.init();
        for (unsigned route:{0,11,11,0}) {
            assert(t.mode==10 && t.route()==route && ss_prepara::measuring);
            assert(!t.usesEfb() && !t.usesXfb() && !ss_flujo::narrow);
            assert(ss_sinc::enabled.load()==(route==11));
            t.w.eligible=1;
            t.report();
        }
        puts("OK paso 8 ABBA, EFB y XFB habituales");
    } else if (ss_flujo::requested()==8) directCases(im,r,src);
    else if (ss_flujo::requested()!=9) flowCases(im,r,src);
    glDeleteBuffers(8,im.eyeUbos);
}
// Se compara la lectura como textura, porque glReadPixels por sí solo
// no aplica el swizzle del sampler.
extern "C" void port_headless_write_png(const char*,const unsigned char*,int,int) { assert(false); }
static void planCases() {
    using namespace ss_copies;
    Item a{},d{},marker{};
    a.type=IT_COPY;
    a.copy[3]=0x8eb00a;
    a.copy[2]=607|(339<<10);
    a.copy[9]=6<<4;
    Item b=a;
    b.copy[9]|=1<<9;
    marker.type=IT_MARKER;
    d.type=IT_DRAW;
    d.colorMask=8;
    d.texMask=128;
    d.tex[7]=0xc0000000u|a.copy[3];
    Item write=d;
    write.tex[7]=~0u;
    Item sample=d;
    sample.colorMask=0;
    Plan p;
    auto run=[&](std::vector<Item> v,unsigned mode=7,unsigned protect=0) {
        p.prepare(v,IT_DRAW,IT_COPY,mode,[=](unsigned addr){return addr==protect;});
    };
    run({a,b});
    assert(p.at(0)==Dead && p.at(1)==Write);
    run({a,d,b});
    assert(p.at(0)==Write && p.at(1)==Write);
    run({a,sample,a});
    assert(p.at(0)==Write && p.at(1)==Reuse);
    run({a,sample,a,b});
    assert(p.at(0)==Write && p.at(1)==Reuse && p.at(2)==Write);
    run({a,a,write,b});
    assert(p.at(0)==Dead && p.at(1)==Reuse && p.at(2)==Write);
    run({a,d,a});
    assert(p.at(0)==Write && p.at(1)==Write);
    run({a,write,a});
    assert(p.at(0)==Dead && p.at(1)==Write);
    run({a,marker,a});
    assert(p.at(0)==Write && p.at(1)==Write);
    run({a,a},7,a.copy[3]<<5);
    assert(p.at(0)==Write && p.at(1)==Write);
    for (unsigned mode=0;mode<=7;++mode) {
        run({a,a},mode);
        assert(p.at(0)==((mode&3)==1 ? Dead : Write));
        assert(p.at(1)==((mode&2) ? Reuse : Write));
    }
    Item special=a;
    special.copy[9]|=clear;
    run({special,a});
    assert(p.at(0)==Write && p.at(1)==Write);
    run({a,special});
    assert(p.at(0)==Dead && p.at(1)==Write);
    special=a;
    special.copy[9]|=xfb;
    run({a,special,a});
    assert(p.at(0)==Write && p.at(1)==Write && p.at(2)==Write);
    special=a;
    special.copyPixFmt=3;
    run({a,special,a});
    assert(p.at(0)==Write && p.at(1)==Write && p.at(2)==Write);
    special=sample;
    special.copyPixFmt=1;
    run({a,special,a});
    assert(p.at(0)==Write && p.at(1)==Write);
    run(std::vector<Item>(130,a));
    assert(p.at(127)==Reuse && p.at(128)==Write && p.at(129)==Write);
    run({a});
    assert(p.at(0)==Write && p.at(1)==Write);
    // Comparar todas las lecturas y los destinos que hereda el siguiente cuadro.
    uint32_t state=42;
    auto rand32=[&](){state=1664525u*state+1013904223u; return state>>8;};
    for (int k=0;k<1000;++k) {
        std::vector<Item> v;
        for (int j=0;j<200;++j) {
            unsigned key=rand32()%8+1;
            Item t{};
            t.copyPixFmt=rand32()%16==0 ? 1 : 0;
            if (rand32()%2) {
                t.type=IT_DRAW;
                t.colorMask=rand32()%2 ? 8 : 0;
                const auto u=rand32()%8;
                t.texMask=1u<<u;
                t.tex[u]=key|0x80000000u;
            } else {
                t.type=IT_COPY;
                t.copy[3]=key;
                t.copy[9]=(rand32()%2)<<9;
                if (rand32()%8==0) t.copy[9]|=clear;
            }
            v.push_back(t);
        }
        run(v,k%8);
        unsigned ref[9]{},actual[9]{},version=1,pf=0,n=0;
        for (const auto& it:v) {
            if (pf!=it.copyPixFmt) { ++version; pf=it.copyPixFmt; }
            if (it.type==IT_DRAW) {
                for (unsigned u=0;u<8;++u) if (it.texMask&(1u<<u)) {
                    unsigned key=it.tex[u]&mask;
                    assert(ref[key]==actual[key]);
                }
                if (it.colorMask) ++version;
            } else {
                unsigned key=it.copy[3];
                ref[key]=(version<<16)|it.copy[9];
                if (p.at(n++)==Write) actual[key]=ref[key];
                else assert(!(it.copy[9]&clear));
                if (it.copy[9]&clear) ++version;
            }
        }
        assert(std::equal(ref,ref+9,actual));
    }
    puts("OK plan de copias, 1000 secuencias de 200 operaciones");
}

static void renderCases() {
    planCases();
    std::vector<uint16_t> packed;
    assert(ss_render::pack({2,65534,1,0},packed) && packed[1]==65534);
    assert(!ss_render::pack({65535},packed) && !ss_render::pack({0,65536},packed));
    int sc[4]={-10,58,608,398};
    auto rect=ss_render::clipped(sc,640,528,1,1);
    assert(rect.x==0 && rect.y==130 && rect.w==608 && rect.h==340);
    int empty[4]={340,220,331,220};
    rect=ss_render::clipped(empty,640,528,1,1);
    assert(!rect.w && !rect.h);

    Renderer r;
    auto src=r.createTarget(640,528),out=r.createTarget(37,29);
    Renderer::Impl im;
    im.cur=std::make_unique<Prepared>();
    im.cur->number=1;
    auto p=im.copyProgram=linkProgram(compileShader(GL_VERTEX_SHADER,kCopyVs),compileShader(GL_FRAGMENT_SHADER,kCopyFs));
    assert(p);
    im.copyRectLoc=glGetUniformLocation(p,"u_rect");
    im.copyModeLoc=glGetUniformLocation(p,"u_mode");
    im.copyDepthLoc=glGetUniformLocation(p,"u_depth_copy");
    sTunaSSAlphaOneLoc=glGetUniformLocation(p,"u_alpha_one");
    im.ssPairLoc=glGetUniformLocation(p,"u_ss_pair");
    glGenVertexArrays(1,&im.copyVao);
    glBindFramebuffer(GL_FRAMEBUFFER,src.fbo);
    glDisable(GL_STENCIL_TEST);
    glEnable(GL_SCISSOR_TEST);
    glColorMask(1,1,1,1);
    glDepthMask(GL_TRUE);
    for (int i=0;i<37;++i) {
        glScissor(i,499,1,29);
        glClearColor(i/37.f,0.7f,0.23f,1-i/38.f);
        glClearDepthf((i+1)/39.f);
        glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
    }
    glDisable(GL_SCISSOR_TEST);
    Item it{};
    it.copy[2]=36|(28u<<10);
    it.copy[3]=0x12345;
    unsigned count=0,small=0;
    for (int pf:{0,1,3}) for (int fmt=0;fmt<16;++fmt)
        for (int intensity:{0,1}) for (int half:{0,1}) {
            it.copyPixFmt=pf;
            it.copy[9]=((fmt&7)<<4)|(fmt&8)|(intensity<<15)|(half<<9);
            auto read=[&](bool reference,bool group=false) {
                if (group) {
                    Item first=it;
                    first.copy[3]=0x555;
                    first.copy[9]=0;
                    im.doCopy(first,src,r,false);
                }
                im.doCopy(it,src,r,reference,group); // El camino VR conserva RGBA8.
                auto& c=im.copies.at(copyKey(0,it.copy[3]<<5));
                assert(glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE);
                if (reference || !(ss_render::flags()&1)) assert(c.format==GL_RGBA8);
                if (!group && c.format!=GL_RGBA8) ++small;
                glBindFramebuffer(GL_FRAMEBUFFER,out.fbo);
                glViewport(0,0,c.w,c.h);
                glActiveTexture(GL_TEXTURE0);
                glBindTexture(GL_TEXTURE_2D,c.tex);
                glUniform4f(im.copyRectLoc,0,0,1,1);
                glUniform1i(im.copyDepthLoc,0);
                glUniform1i(im.copyModeLoc,0);
                glUniform1i(im.ssPairLoc,0);
                glUniform1i(sTunaSSAlphaOneLoc,0);
                glDrawArrays(GL_TRIANGLE_STRIP,0,4);
                std::vector<uint32_t> result(c.w*c.h);
                glReadPixels(0,0,c.w,c.h,GL_RGBA,GL_UNSIGNED_BYTE,result.data());
                assert(glGetError()==GL_NO_ERROR);
                return result;
            };
            auto a=read(true),b=read(false);
            if (a!=b) std::fprintf(stderr,"Diferencia pf=%d fmt=%d intensidad=%d mitad=%d\n",pf,fmt,intensity,half);
            assert(a==b);
            if (pf!=3) assert(a==read(false,true));
            ++count;
        }
    assert(count==192 && (small!=0)==bool(ss_render::flags()&1));
    assert(im.ssPool.bytes<=ss_efb::Pool::limit);
    printf("OK equivalencia GLES %u casos, %u de formato reducido\n",count,small);
    im.ssPool.trim(123);
    replayCases(im,r,src);
    r.destroyTarget(src);
    r.destroyTarget(out);
}
