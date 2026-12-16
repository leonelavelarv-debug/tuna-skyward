extern "C" int64_t port_host_time_ns() {
    using namespace std::chrono;
    return duration_cast<nanoseconds>(steady_clock::now().time_since_epoch()).count();
}
namespace gpu {
bool isKeptEfbCopy(u32) { return false; }
}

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
