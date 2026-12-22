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

static void records(Recorder& r) {
    r.frame->clear();
    r.snapshot();
    const u32 n=3*vtxWords(0);
    r.frame->verts.assign(6*n,0);
    r.frame->cmds.insert(r.frame->cmds.end(),{
        CMD_DRAW,0x90,0,0,3,
        CMD_XF,0x1018,1,3, // mismo programa, otra matriz
        CMD_DRAW,0x90,0,n,3,
        CMD_DRAW,0x90,0,2*n,3,
        CMD_DRAW,0x90,0,4*n,3, // salto de VBO, nuevo lote
        CMD_DRAW,0x90,0,5*n,3});
    Prepared p{};
    Builder b{};
    b.build(std::make_shared<Frame>(*r.frame),p);
    assert(p.items.size()==2 && p.vtxRec.size()==15);
    assert(p.vtxRec[0]!=p.vtxRec[3]);
    assert(p.items[0].ssRecord==ss_record::mixed);
    assert(p.items[1].firstOrdinal==9 && p.items[1].ssRecord==p.vtxRec[9]);
    ss_record::Window w;
    assert(w.uniform(0,p.items[0].ssRecord,9,true)==0);
    assert(w.uniform(9,p.items[1].ssRecord,6,false)==9);
    assert(w.uniform(9,p.items[1].ssRecord,6,true)==(ss_record::direct|p.vtxRec[9]));
    assert(w.draws==3 && w.eligible==2 && w.sent==1 && w.eligibleIndices==12);
    for (int i=0;i<4;++i) {
        assert(w.active()==(i==1 || i==2));
        w.next();
        assert(!w.draws && !w.indices && !w.sent);
    }
    assert(!w.step);
    puts("OK registro directo, lote mixto y salto de VBO");
}

static void queueCases() {
    Renderer::Impl im;
    auto a=std::make_shared<Frame>(),b=std::make_shared<Frame>();
    a->number=10; b->number=11;
    a->copyAddrs={1,2}; b->copyAddrs={1};
    im.wanted=a;
    im.stash=b;
    im.ssStashAt=9;
    assert(!im.requestLatest(true));
    assert(im.wanted==a && im.stash==b && !im.wantedMust);
    assert(!im.requestLatest());
    assert(im.wanted==a && im.wantedMust && im.stash==b);
    assert(!im.requestLatest(true) && im.wanted==a);
    auto first=std::move(im.wanted);
    im.wantedMust=false;
    assert(im.requestLatest(true));
    assert(first==a && im.wanted==b && !im.stash && im.ssEarly && im.ssWantedAt==9);
    assert(!im.requestLatest(true));
    ss_cs::Trial v;
    v.mode=2;
    v.lastStart=120;
    v.lastEnd=155;
    v.take({100,110,140,145,7,0,1},150);
    assert(v.w.samples==1 && v.w.queue==10 && v.w.prepare==30 && v.w.fence==7);
    assert(v.w.overlap==20 && v.w.take==5 && v.w.early==1);
    v.take({110,90,200,200},220);
    assert(v.w.samples==1);
    v.take({115,180,210,220,5,1,0},250);
    assert(v.w.overlap==20 && v.w.timeouts==1);
    puts("OK CS cola anticipada, cuadro obligatorio y marcas de tiempo");
}

int main() {
    queueCases();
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
        // El constructor debe identificar el propietario de cada malla
        // incluso si el lote anterior usa otro formato o se separa por un salto.
        {
            r->frame->clear();
            r->snapshot();
            r->replayDraws(e);
            r->frame->verts.push_back(0);
            r->replayDraws(e);
            Prepared split{};
            Builder builder{};
            builder.build(std::make_shared<Frame>(*r->frame),split);
            assert(split.items.size()==2 && split.frame->ssIndices.size()==2);
            for (unsigned i=0;i<2;++i) {
                const auto& d=split.items[i];
                assert(d.draws==1 && d.ssMesh==i+1);
                assert(split.frame->ssIndices.at(d.ssMesh-1)==e.mesh.indices);
                assert(d.endWord-d.firstWord==e.words.size());
                assert(!memcmp(split.frame->verts.data()+d.firstWord,e.words.data(),e.words.size()*4));
            }
        }
        std::weak_ptr<const ss_mesh::Indices> held = e.mesh.indices;
        e = DlEntry{};
        r->frame->clear();
        assert(!held.expired());
        for (const auto* p : {&cold,&b}) {
            assert(a.items.size()==p->items.size() && !a.items.empty());
            assert(a.indices.size()==p->indices.size() && !a.indices.empty());
            assert(a.recs==p->recs && a.uids==p->uids);
            for (const auto& item : p->items) {
                if (item.type!=IT_DRAW || item.ssRecord==ss_record::mixed) continue;
                for (size_t i=0; i<item.idxCount; ++i) {
                    auto vi=item.firstOrdinal+p->indices.at(item.idxOffset+i);
                    assert(p->vtxRec.at(vi)==item.ssRecord);
                }
            }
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
    records(*r);
    invalidate(*r);
    setenv("TUNA_SS_MALLAS","0",1);
    assert(!ss_mesh::enabled());
    puts("OK mallas GX");
}
