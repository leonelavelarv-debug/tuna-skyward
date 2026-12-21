// En el patrón de 31 colores y dos Z, comprobar la misma escena con las
// mismas claves de caché. Conservar la fila de 12 y la columna repetida.
if (!(ss_copies::batches()&4)) {
    auto& trial=ss_mrt::trial;
    auto& pipe=im.ssMrt;
    glViewport(2,3,41,47);
    glEnable(GL_SCISSOR_TEST);
    glColorMask(0,1,0,1);
    assert(pipe.init(im.copyVao,kCopyVs,compileShader,linkProgram));
    GLint vp[4]; GLboolean mask[4];
    glGetIntegerv(GL_VIEWPORT,vp);
    glGetBooleanv(GL_COLOR_WRITEMASK,mask);
    assert(vp[0]==2 && vp[1]==3 && vp[2]==41 && vp[3]==47);
    assert(glIsEnabled(GL_SCISSOR_TEST) && !mask[0] && mask[1] && !mask[2] && mask[3]);
    glColorMask(1,1,1,1);
    glDisable(GL_SCISSOR_TEST);
    // No avanzar A/B sin trabajo. Verificar repartos parciales y salida de emergencia.
    trial={};
    trial.mode=2;
    trial.next();
    assert(trial.step==0 && !trial.active());
    for (unsigned count=0;count<=12;++count) {
        for (bool ok:{true,false}) {
            ss_mrt::Batch<Item> batch;
            for (unsigned j=0;j<count;++j) batch.items[batch.size++]=&p.items[2*j+1];
            unsigned pos=0;
            batch.finish(true,[&](const Item* const* items,unsigned n) {
                assert(n>=2 && n<=4);
                for(unsigned j=0;j<n;++j) assert(items[j]==&p.items[2*(pos+j)+1]);
                if (ok) pos+=n;
                return ok;
            },[&](const Item& it) {assert(&it==&p.items[2*pos+1]);++pos;});
            assert(pos==count && !batch.size && batch.eligible==(count>=2));
        }
    }
    trial.counts={};
    // Un patrón espacial distinto por columna detecta inversión, desplazamiento
    // y orden incorrecto, que una textura uniforme no puede revelar.
    const char* pattern=R"(#version 320 es
precision highp float;
out vec4 c;
void main(){
    ivec2 xy=ivec2(gl_FragCoord.xy);
    c=vec4(float(xy.x&255),float(xy.y&255),float((xy.x*7+xy.y*3)&255),0.)/255.;
})";
    GLuint prog2=linkProgram(compileShader(GL_VERTEX_SHADER,vs),compileShader(GL_FRAGMENT_SHADER,pattern));
    assert(prog2);
    auto before=p.items;
    for (unsigned j=0;j<13;++j) p.items[j*2].program=prog2;
    std::vector<uint32_t> base;
    for (unsigned pass=0;pass<4;++pass) {
        const bool active=pass==1 || pass==2;
        assert(trial.active()==active);
        im.ssMenu={}; ++p.number;
        im.execute(src,nullptr,nullptr,HudMode::Inline,r);
        auto& c=trial.counts;
        assert(c.eligible==1 && c.frames==1 && c.rows==1 && c.tiles==12);
        assert(c.draws==(active?3u:0u) && c.outputs==(active?12u:0u) && !c.failed);
        std::vector<uint32_t> result(12*1024);
        for (unsigned j=0;j<12;++j) {
            auto& tile=im.copies.at(copyKey(0,(100+j)<<5));
            assert(tile.frame==p.number);
            glBindFramebuffer(GL_FRAMEBUFFER,tile.fbo);
            glReadPixels(0,0,32,32,GL_RGBA,GL_UNSIGNED_BYTE,&result[1024*j]);
        }
        if (!pass) {
            base=result;
            assert(base[0]!=base[1] && base[0]!=base[32] && base[0]!=base[1024]);
        } else assert(base==result);
        for(unsigned key:{900u,901u})
            assert(im.copies.at(copyKey(0,key<<5)).frame==p.number);
        glBindFramebuffer(GL_FRAMEBUFFER,src.fbo);
        unsigned char color[4]; uint32_t z;
        glReadPixels(257,52,1,1,GL_RGBA,GL_UNSIGNED_BYTE,color);
        glReadPixels(257,52,1,1,GL_DEPTH_STENCIL,GL_UNSIGNED_INT_24_8,&z);
        assert(!color[0] && !color[1] && !color[2] && !color[3]);
        assert(std::abs(int(z>>8)-0x600000)<=1 && glGetError()==GL_NO_ERROR);
        trial.next();
    }
    p.items=before;
    glDeleteProgram(prog2);
    trial.mode=1;
    im.ssMenu={};
    upload(136);
    run(0,136);
    assert(trial.counts.outputs==12 && trial.counts.draws==3);
    trial.next();
    // Once aciertos de caché, el último también. La copia restante debe emitirse.
    run(0,136);
    assert(!trial.counts.eligible && !trial.counts.outputs);
    // Forzar un destino sin FBO MRT: los doce resultados originales deben sobrevivir.
    auto fbo=pipe.fbo;
    pipe.fbo=0;
    trial.next();
    upload(157);
    run(0,157);
    assert(trial.counts.failed==3 && trial.counts.outputs==0);
    pipe.fbo=fbo;
    // Una lectura intermedia impide aplazar la primera copia.
    p.items[2].tex[0]=0x80000064u;
    upload(168);
    run(0,168);
    auto& dep=im.copies.at(copyKey(0,101u<<5));
    glBindFramebuffer(GL_FRAMEBUFFER,dep.fbo);
    uint8_t value[4]{};
    glReadPixels(7,7,1,1,GL_RGBA,GL_UNSIGNED_BYTE,value);
    assert(value[0]==168 && value[1]==18 && value[2]==37 && value[3]==255);
    p.items=before;
    im.ssMenu={};
    pipe.destroy();
    t.counts={}; // Aislar la siguiente prueba de continuidad Z2.
    trial={};
    assert(glGetError()==GL_NO_ERROR);
    puts("OK MRT 12 destinos en 3 dibujos, 12288 píxeles idénticos, caché, dos Z, barrera y respaldo");
}
