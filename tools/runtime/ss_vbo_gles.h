#pragma once
#include "ss_vbo.h"
#include <GLES3/gl32.h>

namespace ss_vbo {
// Cada malla compactada crea su propio vector de índices inmutable. Su
// propietario identifica también los vértices de esa versión de la lista.
// La referencia débil distingue direcciones recicladas sin retener geometría.
using Key=std::weak_ptr<const std::vector<uint16_t>>;
struct Range {
    Key key;
    uint32_t offset, words;
};
struct Move {
    size_t item;
    uint32_t old, dst;
    bool keep;
};
struct Slot {
    static constexpr size_t limit=512;
    std::vector<Range> previous;
    std::vector<Move> moves;
    void clear() { previous.clear(); moves.clear(); }

    template<class Items,class Type,class Keys>
    bool upload(Items& items,Type draw,const Keys& keys,const uint32_t* src,size_t words,
                GLuint buffer,size_t& capacity,Sample& sample) {
        if (!buffer || !src || keys.empty() || words<65536 || words>UINT32_MAX/8 ||
            capacity<words*4 || capacity/4>UINT32_MAX) return false;
        moves.clear();
        size_t end=0;
        for (size_t i=0;i<items.size();++i) {
            auto& it=items[i];
            if (it.type!=draw) continue;
            if (it.firstWord<end || it.endWord<=it.firstWord || it.endWord>words) return false;
            end=it.endWord;
            it.ssWord=it.firstWord;
            if (!it.ssMesh || it.draws!=1 || it.endWord-it.firstWord<1024) continue;
            if (it.ssMesh>keys.size() || !keys[it.ssMesh-1] || moves.size()==limit) return false;
            const auto& k=keys[it.ssMesh-1];
            const auto r=std::lower_bound(previous.begin(),previous.end(),k,
                [](const Range& a,const auto& b){return a.key.owner_before(b);});
            const bool match=r!=previous.end() && !k.owner_before(r->key) &&
                             r->words==it.endWord-it.firstWord;
            moves.push_back({i,match ? r->offset : 0u,0,false});
        }
        if (moves.empty()) return false;

        // Colocar las mallas al final del VBO ya reservado. Solo se permite
        // dejar huecos si todos los datos restantes siguen cabiendo al inicio.
        std::sort(moves.begin(),moves.end(),[](const Move& a,const Move& b){
            return a.old!=b.old ? a.old>b.old : a.item<b.item;
        });
        uint32_t top=uint32_t(capacity/4), slack=top-uint32_t(words);
        unsigned hits=0;
        size_t saved=0;
        for (auto& move:moves) {
            const auto& it=items[move.item];
            const uint32_t n=it.endWord-it.firstWord;
            top-=n;
            if (move.old && move.old<=top && top-move.old<=slack) {
                slack-=top-move.old;
                top=move.old;
                move.keep=true;
                ++hits;
                saved+=n;
            }
            move.dst=top;
        }
        std::sort(moves.begin(),moves.end(),[](const Move& a,const Move& b){return a.item<b.item;});
        glBindBuffer(GL_ARRAY_BUFFER,buffer);
        // No invalidar el contenido ni omitir la sincronización del driver.
        auto* dst=static_cast<uint32_t*>(glMapBufferRange(GL_ARRAY_BUFFER,0,
                                GLsizeiptr(capacity),GL_MAP_WRITE_BIT));
        if (!dst) return false;
        previous.clear();
        size_t first=0, removed=0, j=0;
        for (size_t i=0;i<items.size();++i) {
            auto& it=items[i];
            if (it.type!=draw) continue;
            if (j==moves.size() || moves[j].item!=i) {
                it.ssWord=uint32_t(it.firstWord-removed);
                continue;
            }
            const auto& move=moves[j++];
            const uint32_t n=it.endWord-it.firstWord;
            if (it.firstWord>first)
                std::memcpy(dst+(first-removed),src+first,4*(it.firstWord-first));
            if (!move.keep) std::memcpy(dst+move.dst,src+it.firstWord,4*size_t(n));
            it.ssWord=move.dst;
            first=it.endWord;
            removed+=n;
            previous.push_back({keys[it.ssMesh-1],move.dst,n});
        }
        if (first<words) std::memcpy(dst+(first-removed),src+first,4*(words-first));
        if (glUnmapBuffer(GL_ARRAY_BUFFER)!=GL_TRUE) {
            capacity=0; // forzar una nueva reserva antes de la subida completa
            return false;
        }
        std::sort(previous.begin(),previous.end(),[](const Range& a,const Range& b){
            return a.key.owner_before(b.key);
        });
        sample.hits=hits;
        sample.saved=saved*4;
        return true;
    }
};
}
