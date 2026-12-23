// Imagen con bordes de color distinto, recorte desplazado, repetición y
// borrado diferido. Ejecutar el programa de presentación real en Mesa.
static void xfbCases(Renderer::Impl& im,Renderer& r,EfbTarget& src) {
    auto& test=ss_xfb::trial;
    test={};
    test.mode=2;
    test.next();
    assert(!test.step);
    const auto vs=compileShader(GL_VERTEX_SHADER,R"(#version 300 es
uniform float flip;
out vec2 uv;
void main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
uv=vec2(p.x,flip>0.5?1.0-p.y:p.y);gl_Position=vec4(p*2.0-1.0,0.0,1.0);})");
    assert(vs && ss_xfb::init(vs));
    glDeleteShader(vs);
    auto out=r.createTarget(640,480);
    GLuint vao=0;
    glGenVertexArrays(1,&vao);
    Item a{},marker{};
    marker.type=IT_MARKER;
    a.type=IT_COPY;
    a.copy[1]=16|(32<<10);
    a.copy[2]=607|(455<<10);
    a.copy[6]=0xff11;
    a.copy[7]=0x2233;
    a.copy[8]=0xffffff;
    a.copy[9]=ss_copies::xfb|ss_copies::clear;
    a.copyCmode=24;
    a.copyZmode=16;
    const int bottom=528-32-456;
    auto paint=[&] {
        sTunaSSEfbPf=0;
        glBindFramebuffer(GL_FRAMEBUFFER,src.fbo);
        glDisable(GL_SCISSOR_TEST);
        glColorMask(1,1,1,1);
        glClearColor(0,1,0,1);
        glClear(GL_COLOR_BUFFER_BIT);
        glEnable(GL_SCISSOR_TEST);
        glScissor(16,bottom,608,456);
        glClearColor(1,0,0,1);
        glClear(GL_COLOR_BUFFER_BIT);
        glScissor(16,bottom+228,608,228);
        glClearColor(0,0,1,1);
        glClear(GL_COLOR_BUFFER_BIT);
    };
    auto pixel=[](GLuint fbo,int x,int y,unsigned rgb) {
        unsigned char v[4]{};
        glBindFramebuffer(GL_FRAMEBUFFER,fbo);
        glReadPixels(x,y,1,1,GL_RGBA,GL_UNSIGNED_BYTE,v);
        assert(((v[0]<<16)|(v[1]<<8)|v[2])==int(rgb) && v[3]==255);
    };
    auto display=[&](bool flip) {
        glBindFramebuffer(GL_FRAMEBUFFER,out.fbo);
        glDisable(GL_DEPTH_TEST);
        glDisable(GL_STENCIL_TEST);
        glDisable(GL_BLEND);
        glDisable(GL_CULL_FACE);
        glViewport(0,0,640,480);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D,ss_xfb::view.tex);
        ss_xfb::bind(flip);
        glBindVertexArray(vao);
        glDrawArrays(GL_TRIANGLES,0,3);
        glBindVertexArray(0);
        pixel(out.fbo,0,0,flip ? 255 : 0xff0000);
        pixel(out.fbo,639,479,flip ? 0xff0000 : 255);
        assert(glGetError()==GL_NO_ERROR);
    };
    auto execute=[&](std::initializer_list<Item> items) {
        im.cur->items=items;
        im.execute(src,nullptr,nullptr,HudMode::Inline,r);
        assert(glGetError()==GL_NO_ERROR);
    };
    paint();
    execute({a});
    assert(!ss_xfb::view.tex && test.counts.eligible==1);
    pixel(src.fbo,16,bottom,0x112233);
    test.next();
    paint();
    execute({a,marker});
    assert(ss_xfb::view.tex==src.color && test.counts.direct==1);
    display(false);
    test.next();
    display(true);
    // El segundo cuadro vuelve a copiar el área borrada.
    execute({a});
    assert(test.counts.direct==1 && !test.counts.restored);
    pixel(src.fbo,16,bottom,0x112233);
    test.next();
    execute({});
    assert(!ss_xfb::view.tex && test.counts.restored==1 && !test.active());
    test.mode=1;
    paint();
    execute({a});
    execute({});
    auto& saved=im.copies.at(kXfbCopyKey);
    pixel(saved.fbo,0,0,0xff0000);
    pixel(saved.fbo,607,455,255);
    pixel(src.fbo,16,bottom,0x112233);
    pixel(src.fbo,15,bottom,0x00ff00);
    Item b=a;
    b.copy[9]=ss_copies::xfb;
    paint();
    execute({a,b});
    assert(test.counts.direct==2 && test.counts.displays==3);
    execute({});
    pixel(saved.fbo,0,0,0x112233);
    if (ss_flujo::requested()==9) {
        // Reproducir la selección de la G31, que necesita escribir el color.
        auto onlyColor=[](GLenum kind,const std::string& shader) -> GLuint {
            if (kind==GL_FRAGMENT_SHADER && shader.find("#define DIRECT_COLOR 1")==std::string::npos)
                return 0;
            return compileShader(kind,shader);
        };
        auto& pipe=im.ssDirecto;
        auto& t=ss_flujo::trial;
        t.init();
        assert(t.mode==9 && !ss_flujo::narrow.load() && !ss_sinc::enabled.load());
        test={};
        test.mode=3;
        t.report();
        assert(!t.step);
        const bool enabled=pipe.init(ss_efb::fetch.api,im.copyVao,kCopyVs,onlyColor,linkProgram);
        if (std::getenv("SS_REQUIRE_DIRECT")) assert(enabled);
        if (enabled) {
            assert(pipe.one.withColor);
            Item post{};
            post.type=IT_COPY;
            post.copy[1]=336|(224<<10);
            post.copy[2]=151|(84<<10);
            post.copy[3]=45321;
            post.copy[9]=6<<4;
            post.copyPixFmt=0;
            for (unsigned route:{0,10,8,9,9,8,10,0}) {
                assert(t.route()==route);
                const bool efb=route==8 || route==10,xfb=route==9 || route==10;
                paint();
                ++im.cur->number;
                execute({post,b,marker});
                assert(t.w.targets==1 && t.w.direct==unsigned(efb));
                assert(test.counts.eligible==1 && test.counts.direct==unsigned(xfb));
                auto& texture=im.copies.at(copyKey(0,45321u<<5));
                pixel(texture.fbo,0,0,255);
                pixel(texture.fbo,151,84,0xff0000);
                if (xfb) {
                    assert(ss_xfb::view.tex==src.color);
                    display(false);
                    display(true);
                } else {
                    assert(!ss_xfb::view.tex);
                    auto& screen=im.copies.at(kXfbCopyKey);
                    pixel(screen.fbo,0,0,0xff0000);
                    pixel(screen.fbo,607,455,255);
                }
                test.next();
                t.report(1);
            }
            assert(!t.step && !ss_xfb::view.tex && !t.usesEfb() && !t.usesXfb());
            puts("OK salida H700, control, EFB, XFB, ambas rutas y cambios de ventana");
        }
        pipe.destroy();
        t={};
        test={};
        test.mode=1;
    }
    glUseProgram(0);
    glDeleteProgram(ss_xfb::program);
    ss_xfb::program=0;
    paint();
    execute({b});
    assert(!ss_xfb::view.tex);
    pixel(saved.fbo,0,0,0xff0000);
    test={};
    glDeleteVertexArrays(1,&vao);
    r.destroyTarget(out);
    printf("OK XFB directo, recorte, inversion, repeticiones y copia de respaldo\n");
}
