#pragma once
// Incluido dentro de gpu, después de Prepared. Solo lo usa el hilo de render.
namespace ss_menu {
inline unsigned mode() {
    static const unsigned bits=[] {
        const char* e=std::getenv("TUNA_SS_MENU");
        return e && *e>='0' && *e<='3' && !e[1] ? unsigned(*e-'0') : 3u;
    }();
    return bits;
}

// Activación explícita durante las pruebas en H700. El modo anterior
// sigue disponible sin cambiar el resto de la configuración.
inline bool tilesEnabled() {
    static const bool enabled=[] {
        const char* v=std::getenv("TUNA_SS_TILES");
        return v && v[0]=='1' && !v[1];
    }();
    return enabled;
}

inline bool multiEnabled() {
    static const bool enabled=[] {
        const char* v=std::getenv("TUNA_SS_MULTIREC");
        return !v || (v[0]=='1' && !v[1]);
    }();
    return tilesEnabled() && enabled;
}

inline bool pairsEnabled() {
    static const bool enabled=[] {
        const char* v=std::getenv("TUNA_SS_PARES");
        return v && (v[0]=='1' && !v[1]);
    }();
    return tilesEnabled() && enabled;
}

// No conservar los recursos del juego ni confiar en hashes de contenido.
// Comparamos los datos de entrada y la identidad de las texturas vivas.
struct Key {
    unsigned char data[12288];
    size_t used=0, count=0;
    std::weak_ptr<TexImage> refs[12];
    bool bytes(const void* src,size_t n) {
        if (n>sizeof(data)-used) return false;
        memcpy(data+used,src,n);
        used+=n;
        return true;
    }
    template<class T> bool add(const T& v) { return bytes(&v,sizeof(v)); }
    bool texture(const std::shared_ptr<TexImage>& t) {
        if (!t || !t->glTex || t->glVersion!=t->version || count>=12) return false;
        refs[count++]=t;
        return add(t->glTex) && add(t->glVersion) && add(t->levels);
    }
    bool same(const Key& o) const {
        if (used!=o.used || count!=o.count || memcmp(data,o.data,used)) return false;
        for (size_t i=0;i<count;++i)
            if (refs[i].expired() || refs[i].owner_before(o.refs[i]) || o.refs[i].owner_before(refs[i])) return false;
        return true;
    }
    void save(const Key& o) {
        memcpy(data,o.data,o.used);
        used=o.used;
        for (size_t i=0;i<o.count;++i) refs[i]=o.refs[i];
        for (size_t i=o.count;i<count;++i) refs[i].reset();
        count=o.count;
    }
};
struct Slot { Key key; uint64_t epoch=0; };
struct Store { Slot tile[12], second; Key scratch; };
static_assert(sizeof(Store)<176*1024);

// Prueba conservadora de cobertura. El primer quad debe sobrescribir todos
// los centros de píxel, sin depender del fondo, del Z anterior ni del alfa.
// Solo se aceptan las dos triangulaciones habituales de un rectángulo GX.
// nullptr indica que se comprobó la independencia. Al fallar se conserva
// la primera causa, sin evaluar accesos que requieren comprobaciones previas.
inline const char* coverageFailure(const Item& d,const ShaderUid& uid,const u32* indices,
                   const u32* verts,unsigned stride,const float* matrix,const float* proj,int x,GLenum front) {
    if (d.idxCount!=6) return "primer_quad";
    if (d.cull) {
        if (front!=GL_CCW && front!=GL_CW) return "cull";
        if (d.cullFace!=GL_BACK && d.cullFace!=GL_FRONT) return "cull_ambas";
    }
    if ((d.colorMask&7)!=7) return "mascara_color";
    if ((uid.alphaFunc&63)!=63) return "alfa";
    if (d.blend && !(d.srcRGB==GL_ONE && d.dstRGB==GL_ZERO && d.eq==GL_FUNC_ADD)) return "mezcla";
    if (d.sc[0]>x || d.sc[1]>456 || d.sc[2]<x+32 || d.sc[3]<488) return "recorte";
    if (proj[12]!=0 || proj[13]!=0 || proj[14]!=0 || proj[15]!=1) return "proyeccion";
    int vx=int(lroundf(d.vp[0])),vy=int(lroundf(d.vp[1]));
    int vw=int(lroundf(d.vp[2])),vh=int(lroundf(d.vp[3]));
    if (vw<32 || vh<32 || vw>640 || vh>528) return "viewport";
    unsigned tri[2]{};
    float tx[3],ty[3];
    u32 corners[4]={~0u,~0u,~0u,~0u};
    for (unsigned i=0;i<6;++i) {
        const u32 id=indices[i];
        const u32* v=verts+id*stride;
        float a=bitsToFloat(v[0]),b=bitsToFloat(v[1]),c=bitsToFloat(v[2]);
        auto dot=[](const float* r,float u,float v,float w) {
            return r[0]*u+r[1]*v+r[2]*w+r[3];
        };
        float m=dot(matrix,a,b,c),n=dot(matrix+4,a,b,c),p=dot(matrix+8,a,b,c);
        float cx=dot(proj,m,n,p),cy=dot(proj+4,m,n,p),cz=dot(proj+8,m,n,p);
        float z=cz*proj[16]+proj[17];
        if (!(z>=0 && z<=16777215.f && fabsf(cx)<=1.0001f && fabsf(cy)<=1.0001f)) return "clip";
        if (d.cull) {
            // W es 1 y la escala de ambos ejes es positiva. Usar Y de GL
            // antes de pasar al origen superior izquierdo de la Wii.
            tx[i%3]=cx;
            ty[i%3]=cy;
            if (i%3==2) {
                const float area=(tx[1]-tx[0])*(ty[2]-ty[0])-(ty[1]-ty[0])*(tx[2]-tx[0]);
                if (!(fabsf(area)>1.e-5f)) return "cull_degenerada";
                const bool facing=(area>0)==(front==GL_CCW);
                if (facing==(d.cullFace==GL_FRONT)) return "cull_oculta";
            }
        }
        float px=vx+(1+cx)*vw*.5f,py=vy+(1-cy)*vh*.5f;
        // Margen de 0.4 píxeles como mínimo entre el borde y el centro.
        if (!((px<=x+.1f || px>=x+31.9f) && (py<=456.1f || py>=487.9f))) return "cobertura";
        unsigned corner=(px>x+16 ? 1:0)|(py>472 ? 2:0);
        if (corners[corner]!=~0u && corners[corner]!=id) return "esquina";
        corners[corner]=id;
        tri[i/3]|=1u<<corner;
    }
    const unsigned shared=tri[0]&tri[1];
    return (tri[0]|tri[1])==15 && (shared==6 || shared==9) ? nullptr : "triangulacion";
}

inline const float* block(const std::vector<float>& vec,size_t start,size_t words) {
    const size_t off=size_t(start)*4;
    return off<=vec.size() && words<=vec.size()-off ? vec.data()+off : nullptr;
}
// La numeración de registros cambia al reconstruir un cuadro. Comparar
// los datos resueltos de cada tramo y guardar el corte en la clave.
inline const char* appendRecord(Key& key,const Prepared& p,const Item& d,const ShaderUid& uid,
        const u32* idx,unsigned count,const u32* verts,unsigned stride,u32 recId,
        int x,bool first,GLenum front) {
    if (recId>=p.recs.size()/kRecWords) return "registro";
    const auto* rec=p.recs.data()+size_t(recId)*kRecWords;
    if (rec[kRecFlags]&4) return "cursor"; // cursor
    const auto* pr=block(p.states,rec[kRecProj],sizeof(ProjState)/4);
    const auto* light=block(p.states,rec[kRecLights],sizeof(LightState)/4);
    const auto* pix=block(p.states,rec[kRecPixel],sizeof(PixelState)/4);
    u32 pos=rec[kRecMtxIdxA]&63;
    if (d.flags&VF_POSMTX) {
        pos=verts[idx[0]*stride+3];
        for (unsigned j=1;j<count;++j)
            if (verts[idx[j]*stride+3]!=pos) return "matrices";
    }
    if (pos>61) return "posicion";
    const auto* m=block(p.rows,size_t(rec[kRecPosSlots+pos/3])+pos%3,12);
    if (!pr || !light || !pix || !m) return "estado";
    if (first) {
        if (auto why=coverageFailure(d,uid,idx,verts,stride,m,pr,x,front)) return why;
    }
    if (!key.bytes(rec+kRecMtxIdxA,3*4) || !key.bytes(m,12*4) || !key.bytes(pr,sizeof(ProjState)) ||
        !key.bytes(light,sizeof(LightState)) || !key.bytes(pix,sizeof(PixelState))) return "capacidad";
    if (d.flags&(VF_NRM|VF_NBT)) {
        const unsigned normal=pos&31;
        const auto* nm=block(p.rows,size_t(rec[kRecNrmSlots+normal/3])+normal%3,12);
        if (!nm || !key.bytes(nm,48)) return "normal";
    }
    for (unsigned u=0;u<uid.numTexGens;++u) {
        unsigned midx=(u<4 ? rec[kRecMtxIdxA]>>(6*(u+1)) : rec[kRecMtxIdxB]>>(6*(u-4)))&63;
        const auto* tm=block(p.rows,size_t(rec[kRecPosSlots+midx/3])+midx%3,12);
        if (!tm || !key.bytes(tm,48)) return "matriz_tex";
        if (uid.dualTex) {
            const auto* post=block(p.rows,rec[kRecPost+u],12);
            if (!post || !key.bytes(post,48)) return "post";
        }
    }
    return nullptr;
}

// Se consulta el cuadro ya preparado. La ruta global puede haber cambiado
// mientras el cuadro estaba en cola. Las claves siempre usan palabras de
// 32 bits, incluso al pasar de un formato a otro entre cuadros.
template<class P>
inline const u32* tileIndices(const P& p,const Item& d,u32 (&small)[36]) {
    const size_t at=d.idxOffset,n=d.idxCount;
    if (!n || n>36) return nullptr;
    // El generador también puede producir el renderer anterior sin ssCompact.
    if constexpr (requires { p.ssCompact; }) {
        if (!p.ssCompact.empty()) {
            const auto& src=p.ssCompact;
            if (at>src.size() || n>src.size()-at) return nullptr;
            for (size_t i=0;i<n;++i) small[i]=src[at+i];
            return small;
        }
    }
    if (at>p.indices.size() || n>p.indices.size()-at) return nullptr;
    return p.indices.data()+at;
}

inline const char* batchFailure(Key& key,const Prepared& p,const Item& d,int x,bool first,GLenum front=0,
                                bool* multi=nullptr) {
    if (!d.program || d.uid>=p.uids.size()) return "programa";
    if (d.prim!=GL_TRIANGLES || !d.idxCount || d.idxCount>36) return "primitiva";
    if ((d.copyPixFmt&7)!=0) return "formato";
    if (d.depthTest && d.depthFunc!=GL_ALWAYS) return "profundidad";
    if (d.flags&VF_TEXMTX) return "indice_matriz_tex";
    u32 small[36];
    const auto* idx=tileIndices(p,d,small);
    if (!idx || !p.frame || d.firstWord>=d.endWord || d.endWord>p.frame->verts.size()) return "rango";
    const auto& uid=p.uids[d.uid];
    if (uid.logicOr8 || uid.cutaway || uid.numTexGens>8) return "shader";
    const auto stride=vtxWords(d.flags);
    const auto* verts=p.frame->verts.data()+d.firstWord;
    const size_t words=d.endWord-d.firstWord;
    if (words>1024) return "vertices";
    u32 ids[2]{};
    unsigned split=0;
    for (unsigned i=0;i<d.idxCount;++i) {
        size_t ordinal=size_t(d.firstOrdinal)+idx[i];
        if (idx[i]>=words/stride || ordinal>=p.vtxRec.size()) return "indice";
        const u32 id=p.vtxRec[ordinal];
        if (!i) ids[0]=id;
        if (id==ids[split!=0]) continue;
        // El primer dibujo demuestra la cobertura con una sola matriz.
        // En otro lote aceptar solo A...A B...B, con triángulos completos.
        if (!multi || first) return "registros";
        if (i%3 || d.idxCount%3) return "registro_mixto";
        if (split) return "mas_de_dos_tramos";
        ids[1]=id;
        split=i;
    }
    // Los desplazamientos y números de textura temporales pueden cambiar
    // entre cuadros. Se comparan las referencias resueltas de cada lote.
    Item state=d;
    state.uid=state.idxOffset=state.firstOrdinal=state.firstWord=0;
    state.ssWord=state.ssMesh=state.ssRecord=0; // El contenido se compara con los registros resueltos.
    state.endWord=u32(words);
    for (unsigned u=0;u<8;++u) {
        if (!(d.texMask&(1u<<u))) continue;
        u32 t=d.tex[u];
        if (t&0x80000000u) return "lectura_efb";
        if (t>=p.frame->textures.size()) return "indice_textura";
        if (!key.texture(p.frame->textures[t])) return "textura";
        state.tex[u]=0;
    }
    if (!key.add(state) || !key.add(uid) || !key.bytes(idx,d.idxCount*4) || !key.bytes(verts,words*4) ||
        !key.add(split)) return "capacidad";
    if (auto why=appendRecord(key,p,d,uid,idx,split ? split : d.idxCount,verts,stride,ids[0],x,first,front))
        return why;
    if (split) {
        if (auto why=appendRecord(key,p,d,uid,idx+split,d.idxCount-split,verts,stride,ids[1],x,false,front))
            return why;
        *multi=true;
    }
    return nullptr;
}

struct Rejections {
    struct Entry {
        const char* reason;
        unsigned count, columns, dst, batch;
    };
    Entry entries[48]{};
    unsigned used=0, overflow=0;
    void add(const char* why, unsigned x, unsigned dst, unsigned batch) {
        // tile() limita x a 0..383. Una columna representa una región de 32 px.
        for (unsigned i=0;i<used;++i) {
            auto& e=entries[i];
            if (e.reason!=why && strcmp(e.reason,why)!=0) continue;
            ++e.count;
            e.columns|=1u<<(x/32);
            return;
        }
        if (used>=sizeof(entries)/sizeof(*entries)) { ++overflow; return; }
        entries[used++]={why,1,1u<<(x/32),dst,batch};
    }
    void flush(bool sample=false,bool wide=false) {
        for (unsigned i=0;i<used;++i) {
            const auto& e=entries[i];
            port_log(wide ? "[ss-tiles-rechazo] motivo=%s n=%u columnas=%03x primer_dst=%06x primer_lote=%u" :
                     sample ? "[ss-sonda-rechazo] motivo=%s n=%u columnas=%03x primer_dst=%06x primer_lote=%u" :
                              "[ss-menu-rechazo] motivo=%s n=%u columnas=%03x primer_dst=%06x primer_lote=%u",
                     e.reason,e.count,e.columns,e.dst,e.batch);
        }
        if (overflow) port_log(wide ? "[ss-tiles-rechazo] motivo=otros n=%u" : sample ? "[ss-sonda-rechazo] motivo=otros n=%u" :
                                         "[ss-menu-rechazo] motivo=otros n=%u",overflow);
        used=overflow=0;
    }
};

// Una muestra fuera del patrón cada 30 cuadros. Nunca toca las entradas
// de la caché real ni decide si se hace una transferencia.
struct Probe {
    Rejections rejected;
    Key scratch;
    unsigned sampled=0, blocked=0, excess=0, exact=0, checked=0, eligible=0;
    unsigned color[4]{}, tiles[4]{};
    bool active=false;
    void finish() {
        port_log("[ss-sonda] v=1 muestras=%u bloqueadas=%u exceso=%u patron=%u "
                 "color_tiles=%u/%u,%u/%u,%u/%u,%u/%u evaluadas=%u aptas=%u",
                 sampled,blocked,excess,exact,color[0],tiles[0],color[1],tiles[1],
                 color[2],tiles[2],color[3],tiles[3],checked,eligible);
        rejected.flush(true);
        sampled=blocked=excess=exact=checked=eligible=0;
        for (auto& v:color) v=0;
        for (auto& v:tiles) v=0;
        active=false;
    }
};

struct Pair {
    static constexpr size_t none=~size_t(0);
    size_t first=none,last=none;
    bool shared=false,pending=false;
    bool contains(size_t index) const { return index==first || index==last; }
};

struct TileStats {
    unsigned shared=0,separate=0,pairEligible=0,pairHits=0;
    unsigned multiEligible=0,multiHits=0;
    Rejections rejected;
    unsigned frames=0,eligible=0,hits=0,duplicates=0,unknown=0;
    void finish() {
        port_log("[ss-tiles] modo=%u n=120 patron=%u aptas=%u aciertos=%u duplicadas=%u sin_prueba=%u",
                 unsigned(tilesEnabled()),frames,eligible,hits,duplicates,unknown);
        port_log("[ss-multirec] modo=%u aptas=%u aciertos=%u",
                 unsigned(multiEnabled()),multiEligible,multiHits);
        port_log("[ss-pares] modo=%u mismo=%u distintos=%u aptas=%u aciertos=%u",
                 unsigned(pairsEnabled()),shared,separate,pairEligible,pairHits);
        shared=separate=pairEligible=pairHits=0;
        multiEligible=multiHits=0;
        rejected.flush(false,true);
        frames=eligible=hits=duplicates=unknown=0;
    }
};

struct Cache {
    TileStats extra;
    Pair pair;
    bool wide=false, twoDepth=false;
    GLint front=0;
    Probe probe;
    Rejections rejected;
    std::unique_ptr<Store> store;
    uint64_t epoch=0;
    unsigned frames=0,matched=0,eligible=0,hits=0,duplicates=0,unknown=0,avoided=0;
    int64_t cost=0;
    unsigned active=0;
    size_t copies[64]{};
    bool pattern=false;
    int64_t bindTime=0,invalidTime=0;
    void invalidate(GLenum target,const GLenum* color,bool measure,bool skip,int64_t start,int64_t bound) {
        if (measure) bindTime+=bound-start;
        if (!skip) {
            glInvalidateFramebuffer(target,1,color);
            if (measure) invalidTime+=port_host_time_ns()-bound;
        }
    }
    unsigned count=0;

    static bool tile(const Item& it) {
        return it.type==IT_COPY && ss_copies::direct(it,4,640,528) && (it.copy[1]&1023)<384;
    }
    void findPair(const Prepared& p) {
        // Solo la columna repetida observada en la RG35XX H. El inventario
        // incluye escrituras de profundidad y copias no aptas para la caché.
        const Item *a=nullptr,*b=nullptr;
        for (unsigned i=0;i<count;++i) {
            const auto& it=p.items[copies[i]];
            if ((it.copy[1]&1023)!=64 || !tile(it)) continue;
            if (b) return;
            if (a) b=&it;
            else a=&it;
        }
        if (!b) return;
        const u32 ka=a->copy[3]&ss_copies::mask,kb=b->copy[3]&ss_copies::mask;
        for (unsigned i=0;i<count;++i) {
            const auto& other=p.items[copies[i]];
            if (&other==a || &other==b) continue;
            const u32 dest=other.copy[3]&ss_copies::mask;
            if (dest==ka || dest==kb) return;
        }
        pair={size_t(a-p.items.data()),size_t(b-p.items.data()),ka==kb,false};
        ++(pair.shared ? extra.shared : extra.separate);
    }
    void begin(const Prepared& p,bool flat,int width,int height,unsigned bits) {
        ++epoch;
        active=count=0;
        pattern=wide=twoDepth=false;
        pair={};
        const bool extend=(bits&2) && tilesEnabled();
        probe.active=false;
        const bool sample=(bits&2) && frames%30==0;
        if (!flat || width!=640 || height!=528 || !p.frame || p.pendingDraws) {
            if (sample) ++probe.blocked;
            return;
        }
        unsigned color=0,tiles=0;
        for (const auto& item:p.items) {
            if (item.type!=IT_COPY || (item.copy[9]&ss_copies::xfb)) continue;
            if (count>=(sample ? 64u : extend ? 33u : 32u)) {
                if (sample) ++probe.excess;
                return;
            }
            copies[count++]=size_t(&item-p.items.data());
            if ((item.copyPixFmt&7)!=3 && ++color>(extend ? 32u : 20u) && !sample) return;
            if (tile(item)) ++tiles;
        }
        // El límite de 33 sigue intacto. Exigir el inventario completo,
        // incluidas las dos Z al comprobar destinos repetidos.
        twoDepth=extend && tiles==13 && color==31 && count==33;
        wide=extend && tiles==13 && count<=color+1 &&
             (color==28 || color==30 || color==31 || color==32);
        if (twoDepth && ss_z2::trial.active()) wide=true;
        pattern=count<=32 && color==20 && tiles==13;
        if (!pattern && !wide) {
            if (sample && probe.sampled<4) {
                probe.color[probe.sampled]=color;
                probe.tiles[probe.sampled++]=tiles;
                probe.active=tiles!=0;
            }
            return;
        }
        if (sample) ++probe.exact;
        // El renderer no cambia glFrontFace. Consultar una vez por contexto,
        // sin imponer cambios de estado a los dibujos del juego.
        if (extend && !front) glGetIntegerv(GL_FRONT_FACE,&front);
        if (wide && pairsEnabled()) findPair(p);
        if (wide) ++extra.frames;
        else ++matched;
        // Las escenas adicionales mantienen la invalidación normal al fallar.
        active=wide ? 2u : bits;
        if ((bits&2) && !store) store=std::make_unique<Store>();
    }
    const char* check(const Prepared& p,const Item& it,Key& next,unsigned& batch,bool* multi=nullptr) const {
        const unsigned x=it.copy[1]&1023;
        const u32 key=it.copy[3]&ss_copies::mask;
        const bool paired=pair.contains(size_t(&it-p.items.data()));
        for (unsigned i=0;i<count;++i) {
            const auto& other=p.items[copies[i]];
            if (paired && pair.contains(copies[i])) continue;
            if (&other!=&it && ((other.copy[3]&ss_copies::mask)==key ||
                    (tile(other) && (other.copy[1]&1023)==x))) {
                return "duplicada";
            }
        }
        const auto* first=&it;
        while (first!=p.items.data() && first[-1].type==IT_DRAW && &it-first<4) --first;
        if (first==&it || (first!=p.items.data() && first[-1].type==IT_DRAW)) {
            return first==&it ? "sin_dibujo" : "mas_de_cuatro";
        }
        next.used=next.count=0;
        if (!next.add(key) || !next.add(it.copy[9]) || !next.add(it.copyPixFmt)) return "capacidad";
        for (auto* d=first;d!=&it;++d) {
            batch=unsigned(d-first)+1;
            if (auto why=batchFailure(next,p,*d,int(x),d==first,probe.active ? 0 : GLenum(front),multi)) return why;
        }
        return nullptr;
    }
    void observe(const Prepared& p,const Item& it) {
        unsigned batch=0;
        ++probe.checked;
        if (auto why=check(p,it,probe.scratch,batch))
            probe.rejected.add(why,it.copy[1]&1023,it.copy[3]&ss_copies::mask,batch);
        else ++probe.eligible;
    }
    bool reuse(const Prepared& p,const Item& it,bool resident) {
        unsigned batch=0;
        auto& next=store->scratch;
        const unsigned x=it.copy[1]&1023;
        const size_t index=size_t(&it-p.items.data());
        const bool paired=pair.contains(index);
        const bool last=index==pair.last;
        auto& slot=last && !pair.shared ? store->second : store->tile[x/32];
        bool multi=false;
        if (auto why=check(p,it,next,batch,wide && multiEnabled() ? &multi : nullptr)) {
            // La escritura real sustituirá el contenido que se estaba comparando.
            if (paired) {
                slot.epoch=0;
                pair.pending=false;
            }
            (wide ? extra.rejected : rejected).add(why,x,it.copy[3]&ss_copies::mask,batch);
            if (!strcmp(why,"duplicada")) ++(wide ? extra.duplicates : duplicates);
            else ++(wide ? extra.unknown : unknown);
            return false;
        }
        ++(wide ? extra.eligible : eligible);
        // Con un solo destino, la segunda transferencia solo puede ver el
        // resultado verificado de la primera. Sin esa prueba siempre se copia.
        const bool previous=last && pair.shared ? pair.pending : slot.epoch && slot.epoch+1==epoch;
        const bool hit=resident && previous && next.same(slot.key);
        if (paired) {
            ++extra.pairEligible;
            if (hit) ++extra.pairHits;
        }
        if (multi) {
            ++extra.multiEligible;
            if (hit) ++extra.multiHits;
        }
        if (hit) ++(wide ? extra.hits : hits);
        else slot.key.save(next);
        // Si la última operación se omite por otro camino, nunca publicar
        // la primera como resultado final de un destino compartido.
        if (pair.shared && index==pair.first) {
            pair.pending=true;
            slot.epoch=0;
        } else {
            if (last) pair.pending=false;
            slot.epoch=epoch;
        }
        return hit;
    }
    void finish() {
        if (++frames<120) return;
        port_log("[ss-menu] modo=%u n=%u patron=%u aptas=%u aciertos=%u duplicadas=%u sin_prueba=%u "
                 "invalidaciones_evitadas=%u analisis_ms=%.3f enlace_ms=%.3f invalidar_ms=%.3f",
                 mode(),frames,matched,eligible,hits,duplicates,unknown,avoided,cost/(1e6*frames),
                 matched ? bindTime/(1e6*matched) : 0.,matched ? invalidTime/(1e6*matched) : 0.);
        rejected.flush();
        extra.finish();
        probe.finish();
        frames=matched=eligible=hits=duplicates=unknown=avoided=0;
        cost=bindTime=invalidTime=0;
    }
};

// En la fila de 32x32, completar primero los dibujos independientes,
// luego transferir los destinos y al final aplicar los borrados. El orden
// de cada clase se conserva. Los punteros pertenecen al Prepared original.
inline unsigned rowMode() {
    static const unsigned mode=[] {
        const char* v=std::getenv("TUNA_SS_FILA");
        return v && (*v=='1' || *v=='2') && !v[1] ? unsigned(*v-'0') : 0u;
    }();
    return mode;
}
// Una causa por intento fallido. Un grupo válido puede terminar ante una
// dependencia, por lo que lecturas/cruces también se cuentan por separado.
struct RowPlanStats {
    unsigned separate=0, intersects=0, unknown=0;
    int firstX=0;
    float left=0,right=0;
    unsigned starts=0, noDraw=0, mixed=0, rescued=0, bits=0;
    unsigned format=0, marker=0, draw=0, vr=0, logic=0, read=0, overlap=0;
    unsigned tile=0, action=0, kept=0, duplicate=0, shortRun=0;
    void log() const {
        port_log("[ss-fila-plan] intentos=%u sin_previo=%u mixtos=%u recuperados=%u bits=%u "
                 "formato=%u marca=%u dibujo=%u vr=%u logica=%u lectura=%u cruce=%u "
                 "otra_copia=%u accion=%u protegida=%u repetida=%u corta=%u",
                 starts,noDraw,mixed,rescued,bits,format,marker,draw,vr,logic,read,
                 overlap,tile,action,kept,duplicate,shortRun);
        port_log("[ss-fila-geo] separados=%u solapados=%u sin_prueba=%u primer_x=%d min_x=%.3f max_x=%.3f",
                 separate,intersects,unknown,firstX,left,right);
    }
};
struct RowStats {
    RowPlanStats plan{};
    unsigned frames=0, eligible=0, groups=0, copies=0, issued=0, clears=0;
    unsigned reads=0, overlaps=0;
    bool alternate=false;
    bool active() const { return rowMode()==1 || (rowMode()==2 && alternate); }
    void finish() {
        if (++frames<120) return;
        if (rowMode())
            port_log("[ss-fila] modo=%u ruta=%u n=%u aptos=%u grupos=%u copias=%u emitidas=%u borrados=%u lecturas=%u cruces=%u",
                     rowMode(),unsigned(active()),frames,eligible,groups,copies,issued,clears,reads,overlaps);
        if (rowMode() && active() && eligible) plan.log();
        plan={};
        if (rowMode()==2 && eligible) alternate=!alternate;
        frames=eligible=groups=copies=issued=clears=reads=overlaps=0;
    }
};
inline RowStats rowStats;

namespace {
struct Row {
    static constexpr unsigned capacity=64;
    const Item* order[capacity];
    const Item* pending[12];
    size_t begin=0,end=0;
    unsigned count=0;

    // GLES recorta los triángulos al viewport. Para líneas o puntos solo
    // el scissor garantiza que la cobertura no alcanza otra columna.
    static bool outside(const Item& d,int x) {
        if (d.sc[2]<=x || d.sc[0]>=x+32 || d.sc[3]<=456 || d.sc[1]>=488) return true;
        if (d.prim!=GL_TRIANGLES) return false;
        for (float v:d.vp) if (!(v>=0 && v<=640)) return false;
        int left=int(lroundf(d.vp[0])),top=int(lroundf(d.vp[1]));
        int w=int(lroundf(d.vp[2])),h=int(lroundf(d.vp[3]));
        return w>0 && h>0 && (left+w<=x || left>=x+32 || top+h<=456 || top>=488);
    }
    // Si el viewport y el scissor cubren la fila completa, aún podemos
    // demostrar separación en X. Con W=1 todo triángulo queda dentro del
    // intervalo de sus vértices, incluso después del recorte. Una sola
    // proyección del lote sirve para todas las columnas pendientes.
    struct Span {
        float left=0,right=0;
        bool project(const Prepared& p,const Item& d) {
            if (!p.frame || d.prim!=GL_TRIANGLES || !d.idxCount || d.idxCount>36 ||
                d.idxCount%3 || d.firstWord>=d.endWord ||
                d.endWord>p.frame->verts.size() || d.uid>=p.uids.size() ||
                p.uids[d.uid].cutaway || d.useVr) return false;
            // El origen puede incluir un desplazamiento fraccional de GX.
            // Redondearlo igual que el viewport del renderer a escala 1.
            if (!(fabsf(d.vp[0])<=640 && fabsf(d.vp[1])<=528 &&
                  d.vp[2]>0 && d.vp[2]<=640 && d.vp[3]>0 && d.vp[3]<=528)) return false;
            const int vx=int(lroundf(d.vp[0])),vw=int(lroundf(d.vp[2]));
            if (vw<1) return false;
            const unsigned stride=vtxWords(d.flags);
            const auto* verts=p.frame->verts.data()+d.firstWord;
            u32 small[36];
            const auto* idx=tileIndices(p,d,small);
            if (!idx) return false;
            for (unsigned i=0;i<d.idxCount;++i) {
                const size_t ordinal=size_t(d.firstOrdinal)+idx[i];
                if (idx[i]>=(d.endWord-d.firstWord)/stride || ordinal>=p.vtxRec.size()) return false;
                const u32 recId=p.vtxRec[ordinal];
                if (recId>=p.recs.size()/kRecWords) return false;
                const auto* rec=p.recs.data()+size_t(recId)*kRecWords;
                if (rec[kRecFlags]&7u) return false;
                const auto* proj=block(p.states,rec[kRecProj],sizeof(ProjState)/4);
                if (!proj || proj[12]!=0 || proj[13]!=0 || proj[14]!=0 || proj[15]!=1 ||
                    proj[1]!=0 || proj[2]!=0) return false;
                const auto* v=verts+size_t(idx[i])*stride;
                const u32 pos=(d.flags&VF_POSMTX) ? v[3] : (rec[kRecMtxIdxA]&63u);
                if (pos>61) return false;
                const auto* m=block(p.rows,size_t(rec[kRecPosSlots+pos/3])+pos%3,12);
                if (!m) return false;
                const float a=bitsToFloat(v[0]),b=bitsToFloat(v[1]),c=bitsToFloat(v[2]);
                // Rechazar datos no finitos y cancelaciones grandes antes
                // de comparar el redondeo de la CPU con el del shader.
                if (!(fabsf(a)<=1.e6f && fabsf(b)<=1.e6f && fabsf(c)<=1.e6f)) return false;
                for (int k=0;k<12;++k) if (!(fabsf(m[k])<=1.e6f)) return false;
                const float x=m[0]*a,y=m[1]*b,z=m[2]*c;
                const float scale=fabsf(x)+fabsf(y)+fabsf(z)+fabsf(m[3]);
                if (!(scale*fabsf(proj[0])+fabsf(proj[3])<=32.f)) return false;
                const float cx=proj[0]*(x+y+z+m[3])+proj[3];
                if (!(fabsf(cx)<=2.f)) return false;
                const float px=vx+(1.f+cx)*vw*.5f;
                if (!i || px<left) left=px;
                if (!i || px>right) right=px;
            }
            return true;
        }
        bool disjoint(int x) const {
            // EFB sin MSAA. Mantener 0.4 px de margen hasta el primer
            // centro de píxel, igual que en la prueba de cobertura.
            return right<=x+.1f || left>=x+31.9f;
        }
    };
    bool independent(const Prepared& p,const Item& d) const {
        Span span;
        bool projected=false;
        auto& stat=rowStats.plan;
        for (unsigned j=0;j<count;++j) {
            const auto* c=pending[j]->copy;
            for (unsigned u=0;u<8;++u) {
                if (!(d.texMask&(1u<<u))) continue;
                const auto t=d.tex[u];
                if (t!=~0u && (t&0x80000000u) && (t&ss_copies::mask)==(c[3]&ss_copies::mask)) {
                    ++rowStats.reads;
                    return false;
                }
            }
        }
        for (unsigned j=0;j<count;++j) {
            const int x=int(pending[j]->copy[1]&1023);
            if (outside(d,x)) continue;
            if (!projected) {
                if (!span.project(p,d)) {
                    ++stat.unknown;
                    ++rowStats.overlaps;
                    return false;
                }
                projected=true;
            }
            if (!span.disjoint(x)) {
                if (!stat.intersects) {
                    stat.firstX=x;
                    stat.left=span.left;
                    stat.right=span.right;
                }
                ++stat.intersects;
                ++rowStats.overlaps;
                return false;
            }
        }
        if (projected) ++stat.separate;
        return true;
    }
    void plan(const Prepared& p,size_t start,unsigned ordinal,const ss_copies::Plan& actions) {
        const auto& items=p.items;
        begin=end=start;
        count=0;
        unsigned draws=0,accepted=0;
        auto& stat=rowStats.plan;
        ++stat.starts;
        unsigned* stop=&stat.shortRun;
        const auto bp=items[start].copyPixFmt;
        unsigned changed=0,acceptedBits=0;
        bool rescued=false;
        for (size_t i=start;i<items.size() && i-start<capacity && count<12;++i) {
            const auto& it=items[i];
            if (it.type==IT_MARKER) { stop=&stat.marker; break; }
            // copyPixFmt guarda TODO BP 0x43. Al reinterpretar el EFB y al
            // copiar, el renderer usa solo los tres bits de formato. Los
            // dibujos mantienen su propio estado y el orden relativo.
            const auto diff=it.copyPixFmt^bp;
            if (diff&7u) { stop=&stat.format; break; }
            changed|=diff;
            if (it.type==IT_DRAW) {
                if (!it.program || !it.idxCount || it.uid>=p.uids.size()) { stop=&stat.draw; break; }
                if (it.useVr) { stop=&stat.vr; break; }
                if (p.uids[it.uid].logicOr8) { stop=&stat.logic; break; }
                const unsigned reads=rowStats.reads;
                if (!independent(p,it)) {
                    stop=rowStats.reads!=reads ? &stat.read : &stat.overlap;
                    break;
                }
                order[draws++]=&it;
                continue;
            }
            if (!Cache::tile(it)) { stop=&stat.tile; break; }
            if (actions.at(ordinal+count)!=ss_copies::Write) { stop=&stat.action; break; }
            if (isKeptEfbCopy((it.copy[3]&ss_copies::mask)<<5)) { stop=&stat.kept; break; }
            bool duplicate=false;
            for (unsigned j=0;j<count;++j) {
                const auto* c=pending[j]->copy;
                if ((c[1]&1023)==(it.copy[1]&1023) ||
                    (c[3]&ss_copies::mask)==(it.copy[3]&ss_copies::mask)) duplicate=true;
            }
            if (duplicate) { stop=&stat.duplicate; break; }
            // La comparación anterior se habría detenido antes de tener
            // dos destinos con al menos un dibujo intermedio.
            if (changed && (count<2 || !accepted)) rescued=true;
            pending[count++]=&it;
            accepted=draws;
            acceptedBits=changed;
        }
        // Los dibujos tras la última copia aceptada conservan su posición.
        if (count<2 || !accepted) { ++*stop; return; }
        stat.mixed+=unsigned(acceptedBits!=0);
        stat.rescued+=unsigned(rescued);
        stat.bits|=acceptedBits;
        for (unsigned j=0;j<count;++j) order[accepted+j]=pending[j];
        end=start+accepted+count;
        ++rowStats.groups;
        rowStats.copies+=count;
    }
};
} // namespace
} // namespace ss_menu
