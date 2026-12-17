#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>

// Intervalos RGB8 -> RGBA6 -> RGB8 dentro del mismo cuadro. Solo FETCH
// conserva los píxeles que quedan fuera de la región del shader.
namespace ss_region {
struct Box {
    int left=640, top=528, right=0, bottom=0;
    int width() const { return right-left; }
    int height() const { return bottom-top; }
    bool valid() const { return width()>0 && height()>0; }
    void include(int x,int y,int r,int b) {
        if (x>=r || y>=b) return;
        left=std::min(left,x); top=std::min(top,y);
        right=std::max(right,r); bottom=std::max(bottom,b);
    }
};

struct Counts {
    unsigned frames=0, changes=0, pairs=0, clipped=0;
    uint64_t saved=0, render=0, batches=0, indices=0;
};
struct Trial {
    unsigned mode=0, step=0;
    Counts counts{};
    void start(const char* v) {
        *this={};
        if (v && !std::strcmp(v,"1")) mode=1;
        if (!v || std::strcmp(v,"2")) return;
        for (auto key:{"TUNA_SS_VBO","TUNA_SS_Z2","TUNA_SS_REGISTRO","TUNA_SS_POSTFX",
                       "TUNA_SS_PRESENTA","TUNA_SS_FETCH","TUNA_SS_FILA","TUNA_SS_POST"}) {
            const char* s=std::getenv(key);
            if (s && !std::strcmp(s,"2")) return;
        }
        mode=2;
    }
    bool active() const { return mode==1 || (mode==2 && (step==1 || step==2)); }
    void next() {
        if (mode==2 && counts.pairs) step=(step+1)%4;
        counts={};
    }
};
inline Trial trial;

// La unión incluye lecturas, escrituras y borrados. Se rechaza el intervalo
// entero si no aparece un regreso seguro a RGB8 antes de acabar el recorrido.
template<class Items,class Type>
Box bounds(const Items& items,size_t start,Type draw,Type copy,unsigned triangles) {
    Box box;
    for (size_t i=start;i<items.size() && i-start<128;++i) {
        const auto& it=items[i];
        if (it.type!=copy && it.type!=draw) return {};
        if (it.type==draw && (!it.program || !it.idxCount)) return {};
        const auto format=it.copyPixFmt&7u;
        if (!format) {
            if (!box.valid()) return {};
            // Margen para el filtrado lineal y los bordes de rasterización.
            box.left=std::max(0,box.left-2); box.top=std::max(0,box.top-2);
            box.right=std::min(640,box.right+2); box.bottom=std::min(528,box.bottom+2);
            return box.width()*box.height()<=640*528/2 ? box : Box{};
        }
        if (format!=1) return {};
        if (it.type==copy) {
            if (it.copy[9]&(1u<<14)) return {};
            const int x=it.copy[1]&1023, y=(it.copy[1]>>10)&1023;
            const int r=x+1+(it.copy[2]&1023), b=y+1+((it.copy[2]>>10)&1023);
            if (r>640 || b>528) return {};
            box.include(x,y,r,b);
        } else {
            if (it.prim!=triangles) return {};
            for (unsigned j=0;j<4;++j)
                if (!std::isfinite(it.vp[j]) || std::abs(it.vp[j])>4096) return {};
            const int x=int(std::lround(it.vp[0])), y=int(std::lround(it.vp[1]));
            const int w=int(std::lround(it.vp[2])), h=int(std::lround(it.vp[3]));
            if (w<=0 || h<=0) return {};
            box.include(std::max({0,x,it.sc[0]}),std::max({0,y,it.sc[1]}),
                        std::min({640,x+w,it.sc[2]}),std::min({528,y+h,it.sc[3]}));
        }
    }
    return {};
}
}
