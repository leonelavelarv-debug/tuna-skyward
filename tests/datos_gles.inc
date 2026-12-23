// Comprobar las texturas subidas por el renderer real, incluyendo fin de fila,
// un segundo renglón, el retorno a R32UI y la reutilización de cada búfer.
static void datosGles() {
    Renderer::Impl im;
    auto& fb=im.frameBufs[0];
    glGenBuffers(6,fb.buf);
    GLuint dst=0;
    glGenFramebuffers(1,&dst);
    glBindFramebuffer(GL_FRAMEBUFFER,dst);
    const bool saved=gVsDataTextures;
    gVsDataTextures=true;
    auto& t=ss_flujo::trial;
    t.init();
    for (int expected : {0,12,12,0}) {
        assert(t.mode==11 && t.route()==unsigned(expected) && t.times());
        assert(!t.usesEfb() && !t.usesXfb() && !ss_flujo::narrow && !ss_sinc::enabled);
        assert(ss_datos::compact.load()==(expected==12));
        for (uint32_t high : {65535u,65536u,65535u}) {
            Prepared p{};
            p.frame=std::make_shared<Frame>();
            p.rows.assign(4,0);
            p.recs.assign(kRecWords,0);
            p.states.assign(8,5.f);
            p.ssData.reset(expected==12);
            if (p.ssData.split) p.ssData.pixel.assign(16,42.f);
            p.ssData.append(p.vtxRec,4095,3);
            p.ssData.append(p.vtxRec,1,high);
            p.ssData.append(p.vtxRec,3,4);
            im.upload(p,false,0);
            assert(glGetError()==GL_NO_ERROR);
            assert(p.ssBytes.measured && !p.ssBytes.failed && p.ssBytes.vertices==4099);
            assert(p.ssBytes.narrow==(expected==12 && high==65535));
            assert(p.ssBytes.split==(expected==12));
            glBindBuffer(GL_SHADER_STORAGE_BUFFER,fb.buf[5]);
            auto* memory=(const float*)glMapBufferRange(GL_SHADER_STORAGE_BUFFER,0,
                  p.ssBytes.pixel,GL_MAP_READ_BIT);
            assert(memory && memory[0]==(expected==12 ? 42.f : 5.f));
            assert(glUnmapBuffer(GL_SHADER_STORAGE_BUFFER));
            glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,fb.dtex[3],0);
            assert(glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE);
            for (int offset:{0,4094,4095,4096,4098}) {
                uint32_t result[4]{};
                glReadPixels(offset%4096,offset/4096,1,1,GL_RGBA_INTEGER,GL_UNSIGNED_INT,result);
                assert(glGetError()==GL_NO_ERROR);
                assert(result[0]==(offset<4095 ? 3u : offset==4095 ? high : 4u));
            }
            ss_datos::window.take(p.ssBytes);
            glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,0,0);
        }
        assert(ss_datos::window.n==3 && ss_datos::window.errors==0);
        ss_datos::window.report(t.step,t.route());
        t.w.eligible=1;
        t.report();
    }
    gVsDataTextures=saved;
    glDeleteFramebuffers(1,&dst);
    glDeleteBuffers(6,fb.buf);
    glDeleteTextures(4,fb.dtex);
    puts("OK paso 9 ABBA, subida real de estados, R16UI y R32UI con lectura de píxeles");
}
