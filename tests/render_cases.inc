// Se compara la lectura como textura, porque glReadPixels por sí solo
// no aplica el swizzle del sampler.
extern "C" void port_headless_write_png(const char*,const unsigned char*,int,int) { assert(false); }
static void renderCases() {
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
            auto read=[&](bool reference) {
                im.doCopy(it,src,r,reference); // El camino VR conserva RGBA8.
                auto& c=im.copies.at(copyKey(0,it.copy[3]<<5));
                assert(glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE);
                if (reference || !(ss_render::flags()&1)) assert(c.format==GL_RGBA8);
                if (c.format!=GL_RGBA8) ++small;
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
            ++count;
        }
    assert(count==192 && (small!=0)==bool(ss_render::flags()&1));
    assert(im.ssPool.bytes<=ss_efb::Pool::limit);
    printf("OK equivalencia GLES %u casos, %u de formato reducido\n",count,small);
    im.ssPool.trim(123);
    r.destroyTarget(src);
    r.destroyTarget(out);
}
