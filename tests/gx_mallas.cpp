// Se compila con el grabador y el constructor reales de la copia generada.
#include <cassert>
#include <cstdio>
#include "gx_recorder.cpp"
#include "gl_renderer.cpp"
extern "C" void port_log(const char*, ...) {}
extern "C" void port_host_alloc_scope_enter() {}
extern "C" void port_host_alloc_scope_leave() {}
extern "C" int64_t port_host_time_ns() { return 0; }
extern "C" void port_perf_prepare(int64_t) {}
namespace gpu {
GpuState g{};
u64 gSyncEpoch=0, gStreamSerial=0;
bool gArraysBigEndian=false;
static u8 source[64]{};
const u8* memPtr(u32 addr) { assert(addr==32); return source; }
}
using namespace gpu;

static DlEntry model(u32 flags) {
    DlEntry e{};
    e.valid = e.drawsOnly = true;
    for (unsigned i=0; i<90; ++i) {
        const u32 prim = i%3 == 0 ? 0x90 : i%3 == 1 ? 0x98 : 0xa0;
        const u32 n = i%3 == 0 ? 6 : 8;
        e.draws.push_back({prim, u32(e.words.size()), n, flags});
        for (unsigned j=0; j<n; ++j) {
            const unsigned v = (i*3+j)%113;
            for (unsigned a=0; a<vtxWords(flags); ++a)
                e.words.push_back(a<3 ? v%11 : (v*31+a) << (a%7));
        }
    }
    return e;
}

static Prepared build(Recorder& r, DlEntry& e) {
    r.frame->clear();
    r.snapshot();
    r.replayDraws(e);
    r.replayDraws(e);
    r.frame->cmds.insert(r.frame->cmds.end(), {CMD_BP, 0xe0000001});
    r.replayDraws(e);
    Prepared p{};
    Builder b{};
    b.build(std::make_shared<Frame>(*r.frame), p);
    return p;
}

static void invalidate(Recorder& r) {
    const u8 bytes[4]={1,2,3,4};
    auto& ways = r.dlCache[(u64(128)<<32)|4].ways;
    auto e = model(0x2a);
    e.state.capture();
    e.bytes.assign(bytes,bytes+4);
    e.deps.push_back({32,64,r.arrayHash(32,64)});
    ways.emplace_back(std::move(e));
    r.frame->clear();
    for (int i=0;i<4;++i) assert(r.displayListBegin(128,bytes,4));
    assert(r.frame->ssIndices.size()==2);
    std::weak_ptr<const ss_mesh::Indices> ref = r.frame->ssIndices.front();
    auto queued = std::make_shared<Frame>(*r.frame);
    r.frame->clear();
    source[7] ^= 1;
    ++gStreamSerial;
    ++gSyncEpoch;
    assert(!r.displayListBegin(128,bytes,4));
    assert(r.dlEntry && !r.dlEntry->mesh.indices);
    r.displayListEnd();
    ways.clear();
    assert(!ref.expired());
    Prepared p{};
    Builder b{};
    b.build(queued,p);
    assert(p.indices.size()==5040 && p.vtxRec.size()==1546);
    p.frame.reset();
    queued.reset();
    assert(ref.expired());
}

int main() {
    auto r = std::make_unique<Recorder>();
    for (u32 flags : {0x2au, 0x202bu, 0x28u, 0x20u, 0x3fffu}) {
        auto e = model(flags);
        auto slow = e;
        slow.mesh.hits = 3;  // mantener la ruta original para comparar
        auto a = build(*r, slow);
        auto cold = build(*r, e);
        auto b = build(*r, e);
        assert(e.mesh.indices && b.frame->ssIndices.size()==3);
        assert(a.frame->draws==b.frame->draws && a.frame->draws==270);
        assert(b.frame->verts.size() < a.frame->verts.size());
        assert(b.frame->cmds.size() < a.frame->cmds.size());
        std::weak_ptr<const ss_mesh::Indices> held = e.mesh.indices;
        e = DlEntry{};
        r->frame->clear();
        assert(!held.expired());
        for (const auto* p : {&cold,&b}) {
            assert(a.items.size()==p->items.size() && !a.items.empty());
            assert(a.indices.size()==p->indices.size() && !a.indices.empty());
            assert(a.recs==p->recs && a.uids==p->uids);
            for (size_t i=0; i<a.indices.size(); ++i) {
                const auto x = a.indices[i], y = p->indices[i];
                assert(a.vtxRec.at(x)==p->vtxRec.at(y));
                const size_t w = vtxWords(flags);
                assert(!memcmp(&a.frame->verts.at(w*x),&p->frame->verts.at(w*y),w*4));
            }
        }
        printf("flags=%x vertices=%zu->%zu indices=%zu comandos=%zu->%zu palabras\n",
               flags,a.vtxRec.size(),b.vtxRec.size(),a.indices.size(),a.frame->cmds.size(),b.frame->cmds.size());
        cold.frame.reset();
        b.frame.reset();
        assert(held.expired());
    }
    auto e=model(42);
    auto verifySkip = [](DlEntry x) {
        const auto old=x.words;
        assert(!ss_mesh::compact(x.mesh,x.words,x.draws));
        assert(!x.mesh.indices && old==x.words);
    };
    e.draws[1].prim=0x80;
    verifySkip(e);
    e=model(42);
    e.draws[2].flags=0;
    verifySkip(e);
    e=model(42);
    for (u32 i=0;i<e.words.size();i++) e.words[i]=i;
    verifySkip(e);
    e.words.resize(65536*vtxWords(42));
    verifySkip(e);
    invalidate(*r);
    setenv("TUNA_SS_MALLAS","0",1);
    assert(!ss_mesh::enabled());
    puts("OK mallas GX");
}
