#pragma once
#include "ss_textures.h"
#include "tex_decode.h"
#include <chrono>
#include <condition_variable>
#include <deque>
#include <mutex>
#include <pthread.h>
#include <unordered_set>

namespace ss_tex {
inline bool streaming() {
    static const bool enabled=[] {
        const char* v=std::getenv("TUNA_SS_ASYNC");
        const char* t=std::getenv("TUNA_SS_TEXTURAS");
        return (!v || std::strcmp(v,"0")) && (!t || std::strcmp(t,"0")) && !std::getenv("PETARI_DUMP");
    }();
    return enabled;
}

struct Budget {
    static constexpr size_t limit=8u*1024*1024;
    std::atomic<size_t> pending{0};
    std::atomic<unsigned> hits{0}, late{0}, corrupt{0};
    std::atomic<bool> pressure{false};
    void sample(unsigned long kib) {
        if (kib<144*1024) pressure=true;
        else if (kib>=160*1024) pressure=false;
    }
};

// Solo el lector toca packed hasta publicar ready. El respaldo GX pertenece
// al cuadro, incluida la paleta vigente en el instante de la grabación.
struct Request {
    std::shared_ptr<Budget> budget;
    Entry entry;
    size_t charge;
    std::vector<uint8_t> raw;
    std::vector<uint16_t> palette;
    std::vector<uint32_t> packed;
    enum State { waiting, ready, failed, taken };
    std::atomic<State> state{waiting};
    Request(std::shared_ptr<Budget> b,const Entry& e,size_t bytes)
        : budget(std::move(b)),entry(e),charge(bytes) { budget->pending+=charge; }
    ~Request() { budget->pending-=charge; }
};

// Un único productor (grabador). El lector no mantiene el mutex durante E/S,
// hash o liberación de buffers. Las referencias débiles omiten cuadros caídos.
class Reader {
    std::unique_ptr<Pack> storage;
    std::atomic<const Pack*> index{nullptr};
    std::mutex lock;
    std::condition_variable cv;
    std::deque<std::weak_ptr<Request>> jobs;
    bool stop=false;
    pthread_t worker{};
    bool started=false;
    Hash digest;

    void run(Hash fn) {
        storage=std::make_unique<Pack>(fn);
        index.store(storage.get(),std::memory_order_release);
        if (!storage->available()) return;
        using Clock=std::chrono::steady_clock;
        auto next=Clock::now();
        for (;;) {
            if (Clock::now()>=next) {
                if (FILE* f=std::fopen("/proc/meminfo","r")) {
                    char line[160];
                    unsigned long kib=0;
                    while (std::fgets(line,sizeof line,f))
                        if (std::sscanf(line,"MemAvailable: %lu",&kib)==1) { budget->sample(kib); break; }
                    std::fclose(f);
                }
                next=Clock::now()+std::chrono::seconds(1);
            }
            std::shared_ptr<Request> job;
            {
                std::unique_lock<std::mutex> guard(lock);
                cv.wait_until(guard,next,[&]{return stop || !jobs.empty();});
                if (stop) return;
                if (jobs.empty()) continue;
                job=jobs.front().lock();
                jobs.pop_front();
            }
            if (!job || job->state.load()!=Request::waiting) continue;
            const bool valid=storage->load(job->entry,job->packed);
            if (!valid && !budget->corrupt++)
                std::fprintf(stderr,"[ss-cache] datos TGX dañados, usando GX\n");
            auto expected=Request::waiting;
            job->state.compare_exchange_strong(expected,valid ? Request::ready : Request::failed);
        }
    }
public:
    std::shared_ptr<Budget> budget=std::make_shared<Budget>();
    unsigned queued=0, rejected=0, misses=0;
    size_t peak=0;
    explicit Reader(Hash fn) : digest(fn) {
        started=pthread_create(&worker,nullptr,[](void* arg)->void* {
            auto* self=static_cast<Reader*>(arg);
            self->run(self->digest);
            return nullptr;
        },this)==0;
        if (!started) std::fprintf(stderr,"[ss-cache] sin hilo de lectura, usando GX\n");
    }
    Reader(const Reader&)=delete;
    Reader& operator=(const Reader&)=delete;
    ~Reader() {
        if (!started) return;
        { std::lock_guard<std::mutex> guard(lock); stop=true; }
        cv.notify_one();
        pthread_join(worker,nullptr);
    }
    const Pack* pack() const { return index.load(std::memory_order_acquire); }

    template<class Image, class Key>
    bool submit(Image& img,const Key& k,uint64_t hash,const uint8_t* src,size_t total,
                const uint8_t* palette,size_t paletteBytes) {
        const auto* p=pack();
        const Entry* e=p ? p->find(k,hash) : nullptr;
        if (!e) { ++misses; return false; }
        const size_t data=Pack::size(*e,e->codec);
        const size_t charge=total+paletteBytes+((data+3)&~size_t(3));
        if (!data || budget->pressure || charge>Budget::limit-budget->pending.load()) {
            ++rejected;
            return false;
        }
        auto job=std::make_shared<Request>(budget,*e,charge);
        job->raw.assign(src,src+total);
        if (paletteBytes) {
            job->palette.resize(paletteBytes/2);
            std::memcpy(job->palette.data(),palette,paletteBytes);
        }
        {
            std::lock_guard<std::mutex> guard(lock);
            if (jobs.size()>=256) { ++rejected; return false; }
            jobs.emplace_back(job);
        }
        cv.notify_one();
        img.width=k.width; img.height=k.height; img.levels=k.levels;
        ++img.version;
        img.ssRequest=std::move(job);
        ++queued;
        peak=std::max(peak,budget->pending.load());
        return true;
    }
};

// En el hilo que ya realiza la primera subida GL. Nunca espera al lector.
// Una solicitud atrasada no puede modificar una imagen subida previamente.
template<class Image>
void finish(Image& img) {
    auto job=std::move(img.ssRequest);
    if (!job) return;
    const Entry& e=job->entry;
    const auto state=job->state.exchange(Request::taken);
    if (state==Request::ready) {
        img.rgba.swap(job->packed);
        img.ssCodec=e.codec;
        ++job->budget->hits;
    } else {
        if (state==Request::waiting) ++job->budget->late;
        img.ssCodec=RGBA8;
        img.rgba.resize(Pack::size(e,RGBA8)/4);
        auto* dst=reinterpret_cast<uint8_t*>(img.rgba.data());
        const auto* src=job->raw.data();
        const unsigned fmt=e.tag&255;
        unsigned w=e.width,h=e.height;
        for (unsigned l=0;l<e.levels;++l) {
            gpu::decodeTexture(dst,src,fmt,w,h,job->palette.data(),e.tag>>8);
            src+=gpu::texLevelSize(fmt,w,h);
            dst+=w*h*4;
            w=std::max(1u,w/2); h=std::max(1u,h/2);
        }
    }
    img.ssBytes.store(Pack::size(e,img.ssCodec),std::memory_order_relaxed);
}

// El grabador solo lee ssBytes, nunca los vectores del hilo GL. Cada imagen
// compartida cuenta una vez. Un cuadro en vuelo conserva sus propios shared_ptr.
struct Retention {
    size_t active=0,idle=0,evicted=0;
};
template<class Map>
Retention trim(Map& cache,uint64_t frame,size_t allowance) {
    using Row=typename Map::value_type;
    std::vector<Row*> cold;
    std::unordered_set<const void*> retained;
    Retention stats;
    for (auto& row:cache) {
        auto& e=row.second;
        if (frame-e.checkedFrame>1) cold.push_back(&row);
        else if (retained.insert(e.image.get()).second) stats.active+=e.image->ssBytes.load();
    }
    std::sort(cold.begin(),cold.end(),[](auto* a,auto* b){
        return a->second.checkedFrame>b->second.checkedFrame;
    });
    size_t kept=0;
    for (auto* row:cold) {
        const auto& e=row->second;
        const size_t cost=e.image->ssBytes.load();
        const bool shared=retained.count(e.image.get());
        if (frame-e.checkedFrame>180 || kept>=1024 || !cost || (!shared && cost>allowance-stats.idle)) {
            cache.erase(row->first);
            ++stats.evicted;
        } else {
            ++kept;
            if (!shared) { retained.insert(e.image.get()); stats.idle+=cost; }
        }
    }
    return stats;
}

template<class Image>
class Stream {
    Reader reader;
    WeakImages<Image> slots;
    size_t evicted=0;
public:
    explicit Stream(Hash fn):reader(fn) {
        std::fprintf(stderr,"[ss-cache] modo asíncrono, cola de 8 MiB\n");
    }
    template<class Key>
    bool request(std::shared_ptr<Image>& img,const Key& k,uint64_t hash,const uint8_t* src,
                 size_t total,const uint8_t* palette,size_t paletteBytes) {
        if (slots.reuse(img,k,hash)) return true;
        if (!reader.submit(*img,k,hash,src,total,palette,paletteBytes)) return false;
        slots.keep(img,k,hash);
        return true;
    }
    template<class Map>
    void sweep(Map& cache,uint64_t frame) {
        if (frame%15) return;
        auto& b=*reader.budget;
        const size_t pending=b.pending.load();
        const auto r=trim(cache,frame,b.pressure ? 0 : Budget::limit-pending);
        evicted+=r.evicted;
        if (frame%120==0)
            std::fprintf(stderr,"[ss-cache] frame=%llu pedidos=%u listos=%u tarde=%u sin_TGX=%u descartes=%u errores=%u "
                "pend_KiB=%zu pico_KiB=%zu activas_KiB=%zu inactivas_KiB=%zu expulsiones=%zu presion=%u\n",
                (unsigned long long)frame,reader.queued,b.hits.load(),b.late.load(),reader.misses,reader.rejected,
                b.corrupt.load(),pending/1024,reader.peak/1024,r.active/1024,r.idle/1024,evicted,unsigned(b.pressure.load()));
    }
};
} // namespace ss_tex
