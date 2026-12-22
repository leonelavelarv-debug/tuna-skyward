// Usar el mismo patrón de 13 regiones y 20 copias que en el registro de pausa.
// Cambiar una textura y verificar que el destino nuevo se ve en ese cuadro.
static void menuCases(Renderer::Impl& im,Renderer& r,EfbTarget& src) {
    auto& p=*im.cur;
    auto frame=std::make_shared<Frame>();
    p.frame=frame;
    const unsigned mode=ss_menu::mode();
    const char* vs=R"(#version 320 es
layout(location=0) in vec3 pos;
void main(){gl_Position=vec4(pos,1.0);})";
    const char* fs=R"(#version 320 es
precision highp float;
layout(binding=0) uniform sampler2D tex;
out vec4 c;
void main(){c=texture(tex,vec2(.5));})";
    GLuint prog=linkProgram(compileShader(GL_VERTEX_SHADER,vs),compileShader(GL_FRAGMENT_SHADER,fs));
    assert(prog);
    auto image=std::make_shared<TexImage>();
    frame->textures.push_back(image);
    glGenTextures(1,&image->glTex);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D,image->glTex);
    glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,1,1);
    auto upload=[&](unsigned char red) {
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D,image->glTex);
        unsigned char data[]={red,18,37,255};
        glTexSubImage2D(GL_TEXTURE_2D,0,0,0,1,1,GL_RGBA,GL_UNSIGNED_BYTE,data);
        image->glVersion=++image->version;
    };
    upload(99);
    float v[]={-1,-1,0, 1,-1,0, 1,1,0, -1,1,0};
    frame->verts.resize(12);
    memcpy(frame->verts.data(),v,sizeof(v));
    p.indices={0,1,2,0,2,3};
    glGenBuffers(1,&im.vbo);
    glGenBuffers(1,&im.ibo);
    glBindVertexArray(0);
    glBindBuffer(GL_ARRAY_BUFFER,im.vbo);
    glBufferData(GL_ARRAY_BUFFER,sizeof(v),v,GL_STATIC_DRAW);
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,im.ibo);
    glBufferData(GL_ELEMENT_ARRAY_BUFFER,24,p.indices.data(),GL_STATIC_DRAW);
    p.rows.assign(12,0);
    p.states.assign(4*(5+44)+sizeof(PixelState)/4,0);
    for (int k:{0,5,10}) p.rows[k]=p.states[k]=1;
    p.states[15]=1;
    p.states[17]=8000000;
    p.vtxRec.assign(4,0);
    p.recs.assign(kRecWords,0);
    p.recs[kRecLights]=5;
    p.recs[kRecPixel]=49;
    p.uids.assign(1,ShaderUid{});
    p.uids[0].alphaFunc=63;
    p.uids[0].numTexGens=1;
    p.items.clear();
    for (unsigned i=0;i<20;++i) {
        Item d{},c{};
        unsigned slot=i==12 ? 2:i;
        unsigned x=slot*32;
        if (i<13) {
            d.type=IT_DRAW;
            d.program=prog;
            d.colorMask=7;
            d.prim=GL_TRIANGLES;
            d.endWord=12;
            d.idxCount=6;
            d.texMask=1;
            d.vp[0]=x; d.vp[1]=456;
            d.vp[2]=d.vp[3]=32;
            d.sc[0]=x; d.sc[1]=456;
            d.sc[2]=x+32; d.sc[3]=488;
            p.items.push_back(d);
        }
        c.type=IT_COPY;
        c.copy[1]=i<13 ? x|(456u<<10) : 0;
        c.copy[2]=i<13 ? 31|(31<<10) : 7|(7<<10);
        c.copy[3]=slot+100;
        c.copy[9]=(6<<4)|ss_copies::clear;
        c.copyCmode=24;
        c.copyZmode=16;
        c.copy[8]=0x600000;
        p.items.push_back(c);
    }
    #include "region_cases.inc"
    im.ssMenu={};
    auto run=[&](unsigned hits,unsigned char expected) {
        auto before=im.ssMenu.hits;
        ++p.number;
        im.execute(src,nullptr,nullptr,HudMode::Inline,r);
        assert(im.ssMenu.hits-before==((mode&2)?hits:0));
        uint32_t z=0, pixel=~0u;
        glReadPixels(1,52,1,1,GL_RGBA,GL_UNSIGNED_BYTE,&pixel);
        glReadPixels(1,52,1,1,GL_DEPTH_STENCIL,GL_UNSIGNED_INT_24_8,&z);
        assert(pixel==0 && std::abs(int(z>>8)-0x600000)<=1);
        auto& dst=im.copies.at(copyKey(0,100u<<5));
        assert(dst.frame==p.number);
        glBindFramebuffer(GL_FRAMEBUFFER,dst.fbo);
        unsigned char rgba[4]{};
        glReadPixels(2,2,1,1,GL_RGBA,GL_UNSIGNED_BYTE,rgba);
        assert(rgba[0]==expected && rgba[1]==18 && rgba[2]==37);
        assert(glGetError()==GL_NO_ERROR);
    };
    run(0,99);
    assert(im.ssMenu.avoided==((mode&1)?13u:0u));
    run(11,99);
    upload(193);
    run(0,193);
    run(11,193);
    p.items[0].sc[2]=30;
    run(10,193);
    p.items[0].sc[2]=32;
    run(10,193);
    p.states[49*4]=1;
    run(0,193);
    run(11,193);
    p.items[0].blend=1;
    p.items[0].srcRGB=GL_SRC_ALPHA;
    p.items[0].dstRGB=GL_ONE_MINUS_SRC_ALPHA;
    p.items[0].eq=GL_FUNC_ADD;
    run(10,193);
    auto last=p.items.back();
    p.items.pop_back();
    run(0,193);
    assert(!im.ssMenu.active);
    p.items.push_back(last);
    run(0,193);
    run(10,193);
    assert(im.ssMenu.duplicates==((mode&2)?22u:0u));
    auto& rejected=im.ssMenu.rejected;
    if (mode&2) {
        auto count=[&](const char* why) {
            for (unsigned i=0;i<rejected.used;++i)
                if (!strcmp(why,rejected.entries[i].reason)) return rejected.entries[i].count;
            return 0u;
        };
        assert(count("duplicada")==22 && count("recorte")==1 && count("mezcla")==3);
        assert(im.ssMenu.unknown==4 && rejected.used==3);
    } else assert(!rejected.used);
    auto item=p.items[2];
    ss_menu::Key k;
    item.tex[0]=0x80000001u;
    assert(strcmp(ss_menu::batchFailure(k,p,item,32,true),"lectura_efb")==0);
    item=p.items[2];
    item.depthTest=1; item.depthFunc=GL_LESS;
    assert(strcmp(ss_menu::batchFailure(k,p,item,32,true),"profundidad")==0);
    item=p.items[2]; p.recs[kRecFlags]=4;
    assert(strcmp(ss_menu::batchFailure(k,p,item,32,true),"cursor")==0);
    p.recs[kRecFlags]=0;
    im.ssMenu.begin(p,false,640,528,3);
    assert(!im.ssMenu.active);
    im.ssMenu.begin(p,true,320,264,3);
    assert(!im.ssMenu.active);
    printf("OK menú modo=%u aciertos=%u invalidaciones evitadas=%u\n",
           mode,im.ssMenu.hits,im.ssMenu.avoided);
    im.ssMenu.frames=119;
    im.ssMenu.finish();
    assert(!rejected.used && !rejected.overflow && !im.ssMenu.unknown);
    rejected.add("duplicada",0,100,0);
    rejected.add("duplicada",224,107,0);
    assert(rejected.used==1 && rejected.entries[0].columns==0x81 &&
           rejected.entries[0].count==2 && rejected.entries[0].dst==100);
    rejected={};
    // Verificar los dos triángulos, incluidas las orientaciones opuestas.
    item=p.items[2];
    item.cull=1;
    item.cullFace=GL_BACK;
    auto reason=[&](GLenum front) {
        k.count=k.used=0;
        return ss_menu::batchFailure(k,p,item,32,true,front);
    };
    assert(!reason(GL_CCW));
    {
        // La misma entrada debe tener la misma clave entre cuadros I32/I16.
        ss_menu::Key wide,packed;
        assert(!ss_menu::batchFailure(wide,p,item,32,true,GL_CCW));
        const auto original=p.indices;
        p.indices.clear();
        p.ssCompact={65534,0,1,2,0,2,3};
        item.idxOffset=1;
        assert(!ss_menu::batchFailure(packed,p,item,32,true,GL_CCW));
        assert(wide.same(packed));
        item.idxOffset=2;
        assert(!strcmp(reason(GL_CCW),"rango"));
        item.idxOffset=~0u;
        assert(!strcmp(reason(GL_CCW),"rango"));
        item.idxOffset=1;
        p.ssCompact.back()=65535;
        assert(!strcmp(reason(GL_CCW),"indice"));
        p.ssCompact.clear();
        item.idxOffset=0;
        assert(!strcmp(reason(GL_CCW),"rango"));
        p.indices=original;
    }
    assert(!strcmp(reason(GL_CW),"cull_oculta"));
    assert(!strcmp(reason(0),"cull"));
    item.cullFace=GL_FRONT;
    assert(!reason(GL_CW));
    assert(!strcmp(reason(GL_CCW),"cull_oculta"));
    item.cullFace=GL_FRONT_AND_BACK;
    assert(!strcmp(reason(GL_CCW),"cull_ambas"));
    item.cullFace=GL_BACK;
    std::swap(p.indices[4],p.indices[5]);
    assert(!strcmp(reason(GL_CCW),"cull_oculta"));
    std::swap(p.indices[4],p.indices[5]);
    if (ss_menu::tilesEnabled() && (mode&2)) {
        p.items[0].blend=0;
        for (auto& d:p.items) if (d.type==IT_DRAW) {
            d.cull=1;
            d.cullFace=GL_BACK;
        }
        if (ss_menu::rowMode()) {
            auto saved=p.items;
            while (p.items.size()<43) {
                auto extra=last;
                extra.copy[3]=500+p.items.size();
                p.items.push_back(extra);
            }
            ss_menu::Row row;
            ss_copies::Plan actions{};
            auto plan=[&]() { row.plan(p,1,0,actions); return row.end; };
            assert(plan()==24 && row.count==12);
            for (unsigned j=0;j<12;++j) assert(row.order[11+j]==&p.items[2*j+1]);
            auto& log=ss_menu::rowStats.plan;
            log={};
            // Simular cambios de BP 0x43 que no cambian el formato EFB.
            // Un dibujo y una copia pueden tener otros bits superiores.
            for (unsigned bit=3;bit<24;++bit) {
                p.items[2].copyPixFmt=1u<<bit;
                assert(plan()==24 && row.count==12);
                p.items[2].copyPixFmt=0;
                p.items[3].copyPixFmt=1u<<bit;
                assert(plan()==24 && row.count==12);
                p.items[3].copyPixFmt=0;
            }
            assert(log.starts==42 && log.rescued==42 && log.mixed==42 && log.bits==0xfffff8);
            log={};
            p.items[4].copyPixFmt=64;
            assert(plan()==24 && log.mixed==1 && !log.rescued);
            p.items[4].copyPixFmt=0;
            for (unsigned pf=1;pf<=7;++pf) {
                p.items[2].copyPixFmt=0x40|pf;
                assert(plan()==1);
                p.items[2].copyPixFmt=0;
                p.items[3].copyPixFmt=0x40|pf;
                assert(plan()==1);
                p.items[3].copyPixFmt=0;
            }
            assert(log.format==14);
            log={};
            // Volver a usar las pruebas de píxeles, profundidad y lecturas
            // con registros distintos, tanto en el control como en la fila.
            for (unsigned j=0;j<13;++j) {
                p.items[j*2].copyPixFmt=0x40;
                p.items[j*2+1].copyPixFmt=(j&1)?0x80:0;
            }
            auto orig=p.items[2];
            p.items[2].tex[0]=0xc0000064; // lee el primer destino
            assert(plan()==1);
            p.items[2]=orig;
            p.items[2].sc[0]=0;
            assert(plan()==24); // viewport de triángulos disjunto
            p.items[2].prim=GL_LINES;
            assert(plan()==1);
            p.items[2].prim=GL_TRIANGLES;
            p.items[2].vp[0]=0;
            assert(plan()==1);
            p.items[2]=orig;
            p.items[2].copyPixFmt=1;
            assert(plan()==1);
            p.items[2].type=IT_MARKER;
            assert(plan()==1);
            p.items[2]=orig;
            actions.actions[1]=ss_copies::Dead;
            assert(plan()==1);
            actions.actions[1]=ss_copies::Write;
            p.items[3].copy[3]=100;
            assert(plan()==1);
            p.items[3].copy[3]=101;
            assert(log.read==1 && log.overlap==2 && log.format==1 && log.marker==1);
            assert(log.action==1 && log.duplicate==1 && log.starts==8);
            // Repetir con los destinos calientes y una textura modificada.
            // Comprobar todos los colores y los borrados de profundidad.
            auto& rs=ss_menu::rowStats;
            rs={};
            im.ssMenu={};
            const auto wide=p.indices;
            auto useIndexWidth=[&](bool compact) {
                glBindVertexArray(0);
                glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,im.ibo);
                p.ssSmall=compact;
                if (compact) {
                    p.ssCompact.assign(wide.begin(),wide.end());
                    p.indices.clear();
                    glBufferData(GL_ELEMENT_ARRAY_BUFFER,p.ssCompact.size()*2,p.ssCompact.data(),GL_STATIC_DRAW);
                } else {
                    p.indices=wide;
                    p.ssCompact.clear();
                    glBufferData(GL_ELEMENT_ARRAY_BUFFER,p.indices.size()*4,p.indices.data(),GL_STATIC_DRAW);
                }
            };
            const bool compareI16=ss_flujo::requested()==5;
            auto& flow=ss_flujo::trial;
            if (compareI16) flow.init();
            for (unsigned round=0;round<3;++round) {
                const bool active=ss_menu::rowMode()==1 || round==1;
                assert(rs.active()==active);
                for (unsigned pass=0;pass<2;++pass) {
                    unsigned char red=55+round;
                    if (!pass) upload(red);
                    if (compareI16) {
                        flow.w={};
                        useIndexWidth(pass==1);
                    }
                    run(0,red);
                    if (compareI16) {
                        assert(flow.w.frames==1 && flow.w.narrowFrames==pass);
                        assert(flow.w.rowFrames==1 && flow.w.tileHits==pass*11);
                        assert(flow.w.colorCalls>0 && flow.w.colorNs>0);
                    }
                    assert(rs.groups==(active ? pass+1 : 0));
                    assert(rs.plan.rescued==rs.groups && rs.plan.mixed==rs.groups);
                    assert(rs.plan.bits==(active ? 0xc0u : 0u));
                    assert(rs.issued==(active ? 12+pass : 0));
                    assert(rs.clears==(active ? 12*(pass+1) : 0));
                    for (unsigned j=0;j<12;++j) {
                        auto& c=im.copies.at(copyKey(0,(100+j)<<5));
                        glBindFramebuffer(GL_FRAMEBUFFER,c.fbo);
                        unsigned char px[4]{};
                        glReadPixels(31,31,1,1,GL_RGBA,GL_UNSIGNED_BYTE,px);
                        assert(px[0]==red && px[1]==18 && px[2]==37);
                        glBindFramebuffer(GL_FRAMEBUFFER,src.fbo);
                        uint32_t color=~0u,z=0;
                        glReadPixels(j*32+4,52,1,1,GL_RGBA,GL_UNSIGNED_BYTE,&color);
                        glReadPixels(j*32+4,52,1,1,GL_DEPTH_STENCIL,GL_UNSIGNED_INT_24_8,&z);
                        assert(!color && std::abs(int(z>>8)-0x600000)<=1);
                    }
                    assert(glGetError()==GL_NO_ERROR);
                }
                while (rs.frames) rs.finish();
                assert(!rs.plan.starts && !rs.plan.rescued && !rs.plan.bits);
                bool prev=rs.active();
                for (unsigned i=0;i<120;++i) rs.finish();
                assert(rs.active()==prev);
            }
            if (compareI16) {
                useIndexWidth(false);
                flow={};
                puts("OK paso 4.1 con 11 aciertos al cambiar de I32 a I16 y una fila por cuadro");
            }
            // Una región sin borrado debe sobrevivir al resto de la fila.
            p.items[3].copy[9]&=~ss_copies::clear;
            upload(87);
            run(0,87);
            glBindFramebuffer(GL_FRAMEBUFFER,src.fbo);
            unsigned char kept[4]{};
            glReadPixels(33,52,1,1,GL_RGBA,GL_UNSIGNED_BYTE,kept);
            assert(kept[0]==87 && kept[1]==18 && kept[2]==37 && rs.clears==11);
            p.items[3].copy[9]|=ss_copies::clear;
            // Un consumidor del primer destino tiene que verlo actualizado.
            upload(193);
            p.items[2].tex[0]=0x80000064u;
            run(0,193);
            assert(rs.reads>0);
            auto& dep=im.copies.at(copyKey(0,101u<<5));
            glBindFramebuffer(GL_FRAMEBUFFER,dep.fbo);
            unsigned char px[4]{};
            glReadPixels(1,1,1,1,GL_RGBA,GL_UNSIGNED_BYTE,px);
            assert(px[0]==193 && glGetError()==GL_NO_ERROR);
            // Todas las regiones comparten viewport y recorte. Usar geometría
            // distinta por columna y verificar el contenido completo en GLES.
            const char* stripeFs=R"(#version 320 es
precision highp float;
out vec4 c;
void main(){c=vec4(floor(gl_FragCoord.x/32.0)*17.0,mod(floor(gl_FragCoord.x),32.0),99.0,255.0)/255.0;})";
            GLuint stripe=linkProgram(compileShader(GL_VERTEX_SHADER,vs),compileShader(GL_FRAGMENT_SHADER,stripeFs));
            assert(stripe);
            const auto originalVerts=frame->verts;
            frame->verts.resize(12*12);
            for (unsigned j=0;j<13;++j) {
                const unsigned slot=j==12 ? 2 : j;
                Item& d=p.items[j*2];
                d.texMask=0;
                d.program=stripe;
                d.vp[0]=0; d.vp[2]=384;
                d.sc[0]=0; d.sc[2]=384;
                d.firstWord=slot*12; d.endWord=d.firstWord+12;
                float quad[12];
                memcpy(quad,v,sizeof(v));
                for (unsigned k=0;k<12;k+=3)
                    quad[k]=(slot+(quad[k]+1)*.5f)/6.f-1.f;
                memcpy(frame->verts.data()+d.firstWord,quad,sizeof(quad));
            }
            assert(plan()==24 && row.count==12);
            assert(log.separate>=11);
            // Una invasión de un píxel, un índice no válido o un cambio de
            // proyección deben conservar la barrera entre las dos copias.
            auto& d=p.items[2];
            log={};
            p.rows[3]=-1.f/192.f;
            assert(plan()==1);
            assert(log.intersects==1 && log.firstX==0 && fabsf(log.left-31.f)<.01f);
            p.rows[3]=0;
            p.states[15]=0;
            assert(plan()==1);
            p.states[15]=1;
            p.vtxRec[1]=99;
            assert(plan()==1);
            p.vtxRec[1]=0;
            p.indices[5]=4;
            assert(plan()==1);
            p.indices[5]=3;
            assert(log.unknown==3);
            d.vp[0]=-.125f;
            assert(plan()==24);
            d.vp[0]=0;
            // El último índice puede utilizar otro registro o seleccionar
            // otra matriz. No basta con proyectar el primer vértice.
            const auto oldRows=p.rows;
            const auto oldRecs=p.recs;
            p.rows.insert(p.rows.end(),oldRows.begin(),oldRows.end());
            p.rows[12+3]=-1.f/192.f;
            p.recs.insert(p.recs.end(),oldRecs.begin(),oldRecs.end());
            p.recs[kRecWords+kRecPosSlots]=3;
            p.vtxRec[3]=1;
            assert(plan()==1);
            p.vtxRec[3]=0;
            p.recs=oldRecs;
            p.recs[kRecPosSlots+1]=3;
            const auto quadVerts=frame->verts;
            d.flags=VF_POSMTX;
            d.firstWord=12*12;
            d.endWord=d.firstWord+16;
            for (unsigned j=0;j<4;++j) {
                auto start=quadVerts.begin()+12+3*j;
                frame->verts.insert(frame->verts.end(),start,start+3);
                frame->verts.push_back(j==3?3u:0u);
            }
            assert(plan()==1);
            frame->verts.back()=0;
            assert(plan()==24);
            frame->verts=quadVerts;
            p.recs=oldRecs;
            p.rows=oldRows;
            d.flags=0; d.firstWord=12; d.endWord=24;
            d.texMask=1;
            assert(plan()==1); // La lectura de la primera copia siempre bloquea.
            d.texMask=0;
            assert(plan()==24);
            glBindBuffer(GL_ARRAY_BUFFER,im.vbo);
            glBufferData(GL_ARRAY_BUFFER,frame->verts.size()*4,frame->verts.data(),GL_STATIC_DRAW);
            // Las 12 columnas comparten viewport. Solo la geometría puede
            // probar que no hay cruce. Comprobar también el IBO real de GLES.
            useIndexWidth(true);
            assert(plan()==24 && row.count==12);
            p.ssCompact.back()=4;
            assert(plan()==1);
            p.ssCompact.back()=3;
            d.idxOffset=1;
            assert(plan()==1);
            d.idxOffset=0;
            p.rows[3]=-1.f/192.f;
            assert(plan()==1);
            p.rows[3]=0;
            for (unsigned pass=0;pass<4;++pass) {
                useIndexWidth(pass>=2);
                rs={};
                rs.alternate=pass%2!=0;
                im.ssMenu={};
                ++p.number;
                im.execute(src,nullptr,nullptr,HudMode::Inline,r);
                assert(rs.groups==unsigned(rs.active()));
                assert(rs.clears==(rs.active()?12u:0u));
                assert(rs.plan.separate==(rs.active()?11u:0u));
                for (unsigned j=0;j<12;++j) {
                    auto& dest=im.copies.at(copyKey(0,(100+j)<<5));
                    glBindFramebuffer(GL_FRAMEBUFFER,dest.fbo);
                    unsigned char pixels[32*32*4];
                    glReadPixels(0,0,32,32,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
                    for (unsigned k=0;k<1024;++k) {
                        assert(pixels[k*4]==17*j && pixels[k*4+1]==k%32 && pixels[k*4+2]==99);
                    }
                    glBindFramebuffer(GL_FRAMEBUFFER,src.fbo);
                    uint32_t color=~0u,z=0;
                    glReadPixels(j*32+2,52,1,1,GL_RGBA,GL_UNSIGNED_BYTE,&color);
                    glReadPixels(j*32+2,52,1,1,GL_DEPTH_STENCIL,GL_UNSIGNED_INT_24_8,&z);
                    assert(!color && std::abs(int(z>>8)-0x600000)<=1);
                }
                assert(glGetError()==GL_NO_ERROR);
            }
            useIndexWidth(false);
            puts("OK EFB I16/I32 con 12 columnas, claves iguales, color y profundidad");
            glDeleteProgram(stripe);
            frame->verts=originalVerts;
            glBindBuffer(GL_ARRAY_BUFFER,im.vbo);
            glBufferData(GL_ARRAY_BUFFER,sizeof(v),v,GL_STATIC_DRAW);
            puts("OK fila con viewport compartido, 12288 píxeles por pasada y solapamiento real");
            p.items=saved;
            im.ssMenu={};
            rs={};
            puts("OK fila con BP 0x43 mixto, dependencias, borrados, caché y alternancia");
        }
        if (ss_menu::rowMode()==1 && !ss_menu::pairsEnabled() &&
            ss_efb::fetchMode()!=2 && ss_copies::postMode()!=2) {
            const auto saved=p.items;
            auto& t=ss_z2::trial;
            t.start("2");
            assert(t.mode==2 && !t.active());
            t.next();
            assert(t.step==0);
            while (p.items.size()<31+13) {
                auto extra=last;
                extra.copy[3]=500+p.items.size();
                p.items.push_back(extra);
            }
            auto depth=last;
            depth.copyPixFmt=3;
            depth.copy[3]=900;
            p.items.push_back(depth);
            depth.copy[3]=901;
            p.items.push_back(depth);
            ss_menu::rowStats={};
            im.ssMenu={};
            upload(193);
            for(unsigned pass=0;pass<4;++pass) {
                const bool fast=pass==1 || pass==2;
                assert(t.active()==fast);
                run(0,193);
                run(0,193);
                assert(im.ssMenu.twoDepth && im.ssMenu.wide==fast && im.ssMenu.count==33);
                assert(t.counts.matched==2 && t.counts.frames==2);
                assert(t.counts.groups==(fast ? 2u : 0u));
                assert(t.counts.hits==(fast ? (pass==1 ? 11u : 22u) : 0u));
                for(unsigned key:{900u,901u}) {
                    auto& c=im.copies.at(copyKey(0,key<<5));
                    assert(c.frame==p.number);
                }
                t.next();
            }
            assert(!t.step);
            t.start("1");
            #include "mrt_cases.inc"
            upload(91);
            run(0,91);
            assert(!t.counts.hits);
            // Un destino de profundidad repetido también bloquea la reutilización.
            p.items.back().copy[3]=100;
            im.ssMenu.begin(p,true,640,528,mode);
            unsigned batch=0;
            assert(!strcmp(im.ssMenu.check(p,p.items[1],im.ssMenu.store->scratch,batch),"duplicada"));
            p.items.back()=depth;
            p.items.push_back(depth);
            im.ssMenu.begin(p,true,640,528,mode);
            assert(!im.ssMenu.wide && !im.ssMenu.twoDepth);
            p.items.pop_back();
            p.items.erase(p.items.end()-3);
            im.ssMenu.begin(p,true,640,528,mode);
            assert(!im.ssMenu.wide && !im.ssMenu.twoDepth);
            p.items=saved;
            t.start(nullptr);
            ss_menu::rowStats={};
            im.ssMenu={};
            puts("OK Z2 control y prueba, continuidad, color, dos Z y límites");
        }
        if (ss_menu::pairsEnabled()) {
            im.ssMenu={};
            while (p.items.size()<30+13) {
                auto extra=last;
                extra.copy[3]=500+p.items.size();
                p.items.push_back(extra);
            }
            // El generador usa las posiciones 2 y 12 para el mismo origen.
            auto& lastDraw=p.items[24];
            auto& lastCopy=p.items[25];
            assert(lastCopy.copy[3]==102 && p.items[5].copy[3]==102);
            auto read=[&](unsigned key,unsigned red) {
                auto& out=im.copies.at(copyKey(0,key<<5));
                glBindFramebuffer(GL_FRAMEBUFFER,out.fbo);
                unsigned char rgba[4]{};
                glReadPixels(2,2,1,1,GL_RGBA,GL_UNSIGNED_BYTE,rgba);
                assert(rgba[0]==red && rgba[1]==18 && rgba[2]==37 && glGetError()==GL_NO_ERROR);
            };
            auto& stats=im.ssMenu.extra;
            auto checkHits=[&](unsigned hits) {
                const unsigned before=stats.pairHits;
                run(0,193);
                assert(stats.pairHits-before==hits);
            };
            // El destino es válido entre dos escrituras idénticas.
            checkHits(1);
            checkHits(2);
            read(102,193);
            assert(stats.shared==2 && stats.separate==0);
            auto other=std::make_shared<TexImage>();
            frame->textures.push_back(other);
            glGenTextures(1,&other->glTex);
            glActiveTexture(GL_TEXTURE0);
            glBindTexture(GL_TEXTURE_2D,other->glTex);
            glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,1,1);
            unsigned char pixel[]={57,18,37,255};
            glTexSubImage2D(GL_TEXTURE_2D,0,0,0,1,1,GL_RGBA,GL_UNSIGNED_BYTE,pixel);
            other->glVersion=++other->version;
            lastDraw.tex[0]=1;
            checkHits(1);
            read(102,57);
            checkHits(0);
            read(102,57);
            // Una escritura rechazada no debe dejar una clave válida.
            lastDraw.sc[2]--;
            checkHits(0);
            lastDraw.sc[2]++;
            lastDraw.tex[0]=0;
            checkHits(1);
            read(102,193);
            // Mismo origen, destinos distintos. Colores independientes.
            lastCopy.copy[3]=800;
            lastDraw.tex[0]=1;
            checkHits(1);
            checkHits(2);
            read(102,193);
            read(800,57);
            assert(stats.separate==2);
            // Una tercera escritura al destino, incluso de otra región,
            // cancela la excepción. Al volver hay que llenar ambas entradas.
            auto saved=p.items.back();
            p.items.back().copy[3]=800;
            checkHits(0);
            assert(im.ssMenu.pair.first==ss_menu::Pair::none);
            p.items.back()=saved;
            checkHits(0);
            checkHits(2);
            read(102,193);
            read(800,57);
            // Sin prueba de la primera, la segunda nunca usa el cuadro previo.
            lastCopy.copy[3]=102;
            im.ssMenu.begin(p,true,640,528,mode);
            assert(im.ssMenu.pair.shared && !im.ssMenu.reuse(p,lastCopy,true));
            im.ssMenu.begin(p,true,640,528,mode);
            assert(!im.ssMenu.reuse(p,p.items[5],true));
            assert(im.ssMenu.pair.pending);
            im.ssMenu.begin(p,true,640,528,mode);
            assert(!im.ssMenu.reuse(p,p.items[5],true));
            im.ssMenu.frames=119;
            im.ssMenu.finish();
            assert(!stats.shared && !stats.separate && !stats.pairHits);
            glDeleteTextures(1,&other->glTex);
            other->glTex=0;
            puts("OK pares, destinos independientes, contenido alternado y tercera escritura");
            glDeleteBuffers(1,&im.ibo);
            glDeleteBuffers(1,&im.vbo);
            glDeleteProgram(prog);
            return;
        }
        for (unsigned n:{28u,30u,31u,32u}) {
            im.ssMenu={};
            while (p.items.size()<n+13) {
                auto extra=last;
                extra.copy[3]=500+p.items.size();
                p.items.push_back(extra);
            }
            upload(193);
            run(0,193);
            assert(im.ssMenu.wide && !im.ssMenu.pattern && !im.ssMenu.extra.hits);
            run(0,193);
            assert(im.ssMenu.extra.hits==11 && im.ssMenu.extra.duplicates==4);
            upload(76);
            run(0,76);
            assert(im.ssMenu.extra.hits==11);
            run(0,76);
            assert(im.ssMenu.extra.hits==22 && !im.ssMenu.avoided);
            // Un cuadro sin el patrón invalida toda continuidad.
            p.items.resize(27+13);
            run(0,76);
            assert(!im.ssMenu.active && im.ssMenu.extra.hits==22);
            while (p.items.size()<n+13) {
                auto extra=last;
                extra.copy[3]=500+p.items.size();
                p.items.push_back(extra);
            }
            run(0,76);
            assert(im.ssMenu.extra.hits==22);
            im.ssMenu.frames=119;
            im.ssMenu.finish();
            assert(!im.ssMenu.extra.frames && !im.ssMenu.extra.hits);
        }
        // Dos lotes por región en la captura. Un primer lote oculto
        // invalida la prueba aunque el segundo escriba el color esperado.
        im.ssMenu={};
        auto overlay=p.items[0];
        p.items.insert(p.items.begin()+1,overlay);
        run(0,76);
        run(0,76);
        assert(im.ssMenu.extra.hits==11);
        p.items[0].cullFace=GL_FRONT;
        run(0,76);
        assert(im.ssMenu.extra.hits==21 && im.ssMenu.extra.unknown==1);
        p.items[0].cullFace=GL_BACK;
        run(0,76);
        assert(im.ssMenu.extra.hits==31);
        run(0,76);
        assert(im.ssMenu.extra.hits==42);
        // Un lote superpuesto con dos rectángulos y dos estados de píxel.
        // El primero de los dos lotes de la región mantiene su prueba de cobertura.
        im.ssMenu={};
        frame->verts.resize(24);
        memcpy(frame->verts.data()+12,v,sizeof(v));
        p.indices={0,1,2,0,2,3,4,5,6,4,6,7};
        p.vtxRec.resize(8,1);
        p.recs.resize(kRecWords*2);
        std::copy_n(p.recs.data(),kRecWords,p.recs.data()+kRecWords);
        const auto pixelBase=p.states.size();
        p.recs[kRecWords+kRecPixel]=pixelBase/4;
        p.states.resize(pixelBase+sizeof(PixelState)/4);
        auto& merged=p.items[1];
        merged.idxCount=12;
        merged.endWord=24;
        merged.draws=2;
        glBindVertexArray(0);
        glBindBuffer(GL_ARRAY_BUFFER,im.vbo);
        glBufferData(GL_ARRAY_BUFFER,96,frame->verts.data(),GL_STATIC_DRAW);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,im.ibo);
        glBufferData(GL_ELEMENT_ARRAY_BUFFER,48,p.indices.data(),GL_STATIC_DRAW);
        const unsigned enabled=ss_menu::multiEnabled() ? 1u : 0u;
        run(0,76);
        run(0,76);
        assert(im.ssMenu.extra.hits==10+enabled && im.ssMenu.extra.multiHits==enabled);
        p.states[pixelBase]=0.75f;
        run(0,76);
        assert(im.ssMenu.extra.multiHits==enabled && im.ssMenu.extra.hits==20+enabled);
        run(0,76);
        assert(im.ssMenu.extra.multiHits==2*enabled);
        upload(141);
        run(0,141);
        assert(im.ssMenu.extra.multiHits==2*enabled);
        if (enabled) {
            bool multi=false;
            auto inspect=[&](bool first=false) {
                multi=false;
                k.used=k.count=0;
                return ss_menu::batchFailure(k,p,merged,0,first,GL_CCW,&multi);
            };
            assert(!inspect() && multi);
            ss_menu::Key saved;
            saved.save(k);
            assert(!strcmp(inspect(true),"registros"));
            p.recs[kRecWords+kRecFlags]=4;
            assert(!strcmp(inspect(),"cursor"));
            p.recs[kRecWords+kRecFlags]=0;
            p.vtxRec[4]=0;
            assert(!strcmp(inspect(),"registro_mixto"));
            p.vtxRec[4]=1;
            p.vtxRec[7]=2;
            assert(!strcmp(inspect(),"registro_mixto"));
            p.vtxRec[7]=1;
            std::fill_n(p.vtxRec.data()+4,4,99);
            assert(!strcmp(inspect(),"registro"));
            std::fill_n(p.vtxRec.data()+4,4,1);
            p.recs[kRecWords+kRecProj]=~0u;
            assert(!strcmp(inspect(),"estado"));
            p.recs[kRecWords+kRecProj]=0;
            assert(!inspect() && saved.same(k));
            // Triángulos con secuencia A-B-A y un corte distinto A-B-B-B.
            p.indices={0,1,2,4,6,7,0,2,3,4,5,6};
            assert(!strcmp(inspect(),"mas_de_dos_tramos"));
            p.indices={0,1,2,4,6,7,4,5,6,4,6,7};
            assert(!inspect() && !saved.same(k));
            p.indices={0,1,2,0,2,3,4,5,6,4,6,7};
            assert(!inspect() && saved.same(k));
            p.recs[kRecWords+kRecMtxIdxA]=3;
            p.rows.resize(24);
            p.recs[kRecWords+kRecPosSlots+1]=3;
            assert(!inspect() && !saved.same(k));
        }
        assert(im.ssMenu.extra.multiEligible==5*enabled);
        im.ssMenu.frames=119;
        im.ssMenu.finish();
        assert(!im.ssMenu.extra.multiEligible && !im.ssMenu.extra.multiHits);
        printf("OK dos registros modo=%u y rechazo de cambios de estado\n",enabled);
        p.items.erase(p.items.begin()+1);
        auto zcopy=last;
        zcopy.copyPixFmt=3;
        zcopy.copy[3]=900;
        p.items.push_back(zcopy);
        im.ssMenu.begin(p,true,640,528,mode);
        assert(im.ssMenu.count==33 && im.ssMenu.wide);
        p.items.push_back(zcopy);
        im.ssMenu.begin(p,true,640,528,mode);
        assert(!im.ssMenu.active && !im.ssMenu.wide);
        printf("OK caché 28/30/31/32 con descarte de caras y actualización de textura\n");
    } else {
        // Fuera del patrón, incluso dos ejecuciones idénticas copian de verdad.
        // El píxel leído en run() también debe cambiar al actualizar la entrada.
        im.ssMenu={};
        p.items[0].blend=0;
        for (unsigned n:{28u,30u,31u,32u}) {
            while (p.items.size()<n+13) {
                auto extra=last;
                extra.copy[3]=500+p.items.size();
                p.items.push_back(extra);
            }
            im.ssMenu.frames=(n==28?0:n==30?30:n==31?60:90);
            run(0,193);
            assert(!im.ssMenu.active && !im.ssMenu.pattern && !im.ssMenu.store);
            assert(im.ssMenu.probe.active==bool(mode&2));
            run(0,193);
            assert(!im.ssMenu.probe.active);
        }
        upload(52);
        run(0,52);
        auto& probe=im.ssMenu.probe;
        assert(!im.ssMenu.eligible && !im.ssMenu.unknown && !im.ssMenu.duplicates && !im.ssMenu.avoided);
        if (mode&2) {
            assert(probe.sampled==4 && probe.checked==52 && probe.eligible==44);
            assert(probe.rejected.used==1 && probe.rejected.entries[0].count==8);
        } else assert(!probe.checked && !probe.sampled);
        im.ssMenu.frames=119;
        im.ssMenu.finish();
        assert(!probe.checked && !probe.sampled && !probe.rejected.used);
        // 32 copias de color más una de Z. La sonda puede medir 33, la caché no.
        auto zcopy=last;
        zcopy.copyPixFmt=3;
        p.items.push_back(zcopy);
        im.ssMenu.begin(p,true,640,528,3);
        assert(probe.active && !im.ssMenu.active && probe.color[0]==32 && probe.tiles[0]==13);
        while (p.items.size()<65+13) p.items.push_back(zcopy);
        im.ssMenu.begin(p,true,640,528,3);
        assert(!probe.active && !im.ssMenu.active && probe.excess==1);
        im.ssMenu.begin(p,false,640,528,3);
        assert(!probe.active && !im.ssMenu.active && probe.blocked==1);
    }
    glDeleteBuffers(1,&im.ibo);
    glDeleteBuffers(1,&im.vbo);
    glDeleteProgram(prog);
}
