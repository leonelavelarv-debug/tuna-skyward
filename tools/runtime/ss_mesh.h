#pragma once
#include "gx_record.h"
#include <cstring>
#include <cstdlib>
#include <cstdint>
#include <memory>
#include <vector>

namespace ss_mesh {
using Indices = std::vector<uint16_t>;
// El primitivo GX original solo ocupa un byte. La marca interna añade una
// palabra con el índice de la tabla inmutable que retiene el cuadro.
constexpr uint32_t triangles = 0x190;
inline bool enabled() {
    auto flag = [](const char* key) {
        const char* v = std::getenv(key);
        return v && *v && std::strcmp(v, "0") != 0;
    };
    const char* mode = std::getenv("TUNA_SS_MALLAS");
    return (!mode || std::strcmp(mode,"0")) && !flag("TUNA_DEBUG") &&
           !flag("PETARI_GLITEMS") && !std::getenv("PETARI_DLCHECK");
}

struct Mesh {
    std::shared_ptr<const Indices> indices;
    uint32_t original = 0, count = 0, draws = 0, flags = 0;
    unsigned hits = 0;
};

// Solo listas puras de triángulos con un único formato y sin cambios de
// registros. Preparar una vez tras varios aciertos de la caché de listas.
template<class Draw>
bool compact(Mesh& m, gpu::WordBuffer& words, const std::vector<Draw>& draws) {
    if (draws.empty() || m.indices) return false;
    const uint32_t flags = draws.front().flags, stride = gpu::vtxWords(flags);
    const size_t n = words.size() / stride;
    if (n < 48 || n > 65535 || words.size() != n * stride) return false;
    size_t total = 0, ni = 0;
    for (const auto& d : draws) {
        if (d.flags != flags || d.word != total * stride || d.count < 3 || d.count > n-total) return false;
        if (d.prim == 0x90 && d.count % 3 == 0) ni += d.count;
        else if (d.prim == 0x98 || d.prim == 0xa0) ni += 3 * (d.count-2);
        else return false;
        total += d.count;
    }
    if (total != n) return false;
    // Un choque puede perder una oportunidad de reutilización, pero nunca
    // identificar como iguales posiciones, colores, normales, matrices o UV distintas.
    size_t slots = 128;
    while (slots < 2*n) slots *= 2;
    std::vector<uint16_t> table(slots, 0xffff), remap(n);
    gpu::WordBuffer unique;
    unique.reserve(words.size());
    for (size_t i=0; i<n; ++i) {
        const auto* v = words.data() + i*stride;
        uint32_t h = 2166136261u;
        for (uint32_t j=0; j<stride; ++j) h = (h ^ v[j]) * 16777619u;
        h ^= h >> 16;
        h *= 0x7feb352du;
        h ^= h >> 15;
        size_t slot = h & (slots-1);
        for (unsigned probe=0; probe<8; ++probe) {
            const uint16_t k = table[slot];
            if (k == 0xffff || std::memcmp(unique.data()+size_t(k)*stride,v,4*stride)==0) break;
            slot = (slot+1) & (slots-1);
        }
        auto& k = table[slot];
        if (k == 0xffff || std::memcmp(unique.data()+size_t(k)*stride,v,4*stride)!=0) {
            k = uint16_t(unique.size()/stride);
            unique.insert(unique.end(),v,v+stride);
        }
        remap[i] = k;
    }
    // Contar los índices en el coste de caché. Evitar trabajo en modelos con
    // pocos duplicados. No se retiene el bloque original en caso de éxito.
    if ((unique.size()*4 + ni*2)*10 > words.size()*4*9) return false;
    auto out = std::make_shared<Indices>();
    out->reserve(ni);
    size_t base = 0;
    for (const auto& d : draws) {
        const auto* p = remap.data()+base;
        if (d.prim == 0x90) {
            out->insert(out->end(), p, p+d.count);
        } else {
            for (uint32_t i=0; i+2<d.count; ++i) {
                const bool fan = d.prim == 0xa0;
                out->push_back(p[fan ? 0 : i+(i&1)]);
                out->push_back(p[fan ? i+1 : i+1-(i&1)]);
                out->push_back(p[i+2]);
            }
        }
        base += d.count;
    }
    m.original = uint32_t(n);
    m.count = uint32_t(unique.size()/stride);
    m.draws = uint32_t(draws.size());
    m.flags = flags;
    m.indices = std::move(out);
    gpu::WordBuffer(unique.begin(),unique.end()).swap(words);
    return true;
}

inline void append(std::vector<uint32_t>& dst, uint32_t base, const Indices& source) {
    const size_t start = dst.size();
    dst.resize(start + source.size());
    for (size_t i=0; i<source.size(); ++i) dst[start+i] = base + source[i];
}
} // namespace ss_mesh
