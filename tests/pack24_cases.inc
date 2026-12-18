// Ejecutar en el banco de pruebas GLES. Las lecturas completas no se
// incluyen en el runtime ni se necesitan archivos del juego.
static void allColors(GLuint vao) {
    constexpr int w=1024,h=256;
    Renderer r;
    auto t=r.createTarget(w,h);
    std::vector<uint8_t> input(4*w*h), readback(input.size());
    for (unsigned block=0;block<64;++block) {
        for (unsigned i=0;i<w*h;++i) {
            const unsigned rgb=block*w*h+i;
            input[i*4]=uint8_t(rgb>>16);
            input[i*4+1]=uint8_t(rgb>>8);
            input[i*4+2]=uint8_t(rgb);
            input[i*4+3]=uint8_t(rgb*23);
        }
        glBindTexture(GL_TEXTURE_2D,t.color);
        glTexSubImage2D(GL_TEXTURE_2D,0,0,0,w,h,GL_RGBA,GL_UNSIGNED_BYTE,input.data());
        TunaSSReinterpretEfb(t,vao,true);
        glReadPixels(0,0,w,h,GL_RGBA,GL_UNSIGNED_BYTE,readback.data());
        for (unsigned i=0;i<w*h;++i) {
            const unsigned rgb=block*w*h+i;
            for (unsigned c=0;c<4;++c) {
                const auto v=(rgb>>(18-c*6))&63u;
                assert(readback[4*i+c]==((v<<2)|(v>>4)));
            }
        }
        TunaSSReinterpretEfb(t,vao,false);
        glReadPixels(0,0,w,h,GL_RGBA,GL_UNSIGNED_BYTE,readback.data());
        for (unsigned i=0;i<input.size();++i)
            assert(readback[i]==((i%4==3) ? 255u : input[i]));
        assert(glGetError()==GL_NO_ERROR);
    }
    r.destroyTarget(t);
    puts("OK PACK24 16777216 colores RGB y regreso, sin diferencias");
}

static void pack24Cases() {
    auto& test=ss_pack24::trial;
    GLuint vao=0;
    glGenVertexArrays(1,&vao);
    setenv("TUNA_SS_PACK24","2",1);
    setenv("TUNA_SS_REGION","1",1);
    assert(!ss_pack24::requested());
    setenv("TUNA_SS_REGION","0",1);
    setenv("TUNA_SS_VBO","2",1);
    assert(!ss_pack24::requested());
    setenv("TUNA_SS_VBO","1",1);
    setenv("TUNA_SS_Z2","0",1);
    ss_efb::initPack(vao,kCopyVs,kTunaSSReinterpretFs,compileShader,linkProgram);
    if (ss_efb::fetchMode()!=1 || !ss_efb::fetch.enabled()) {
        assert(!test.mode && !test.active());
    } else {
        assert(test.mode==2 && ss_efb::packedFetch.program);
        test.next();
        assert(test.step==0);
        for (unsigned i=0;i<4;++i) {
            const bool packed=i==1 || i==2;
            assert(test.active()==packed);
            pixels(640,528);
            pixels(37,29);
            assert(test.counts.to6==10 && test.counts.from6==10);
            assert(test.counts.packed==(packed ? 20u : 0u));
            test.next();
        }
        assert(test.step==0);
        test.mode=1;
        assert(test.active());
        if (std::getenv("SS_ALL_COLORS")) {
            allColors(vao);
            assert(test.counts.packed==128);
        }
        puts("OK PACK24 alternancia, alfa, profundidad y stencil");
        glDeleteProgram(ss_efb::packedFetch.program);
        ss_efb::packedFetch={};
    }
    glDeleteVertexArrays(1,&vao);
    test={};
    unsetenv("TUNA_SS_PACK24");
}
