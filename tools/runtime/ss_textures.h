// Paquete de tunacook/gpu.py. Solo se consulta al crear una imagen en
// Tuna GX. Tras publicar el índice, buscar una entrada no toca el disco.
#pragma once
#include <algorithm>
#include <atomic>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <memory>
#include <string>
#include <sys/stat.h>
#include <tuple>
#include <unistd.h>
#include <vector>

namespace ss_tex {
enum : uint8_t { RGBA8=0, RGB565=1, ASTC4=4, ETC2=6, RG8=8, R8=9 };
inline std::atomic<bool> astc{false};
inline size_t levelBytes(unsigned code, unsigned w, unsigned h) {
    switch (code) {
    case RGBA8: return w*h*4;
    case RGB565: case RG8: return w*h*2;
    case R8: return w*h;
    case ASTC4: case ETC2: return ((w+3)/4)*((h+3)/4)*(code==ASTC4 ? 16:8);
    default: return 0;
    }
}

struct Header {
    char magic[8];
    uint64_t offset;
    uint32_t count, reserved;
    uint64_t check;
};
struct Entry {
    uint64_t hash, offset, check;
    uint16_t width, height, tag;
    uint8_t levels, codec;
    auto key() const { return std::make_tuple(hash,width,height,tag,levels); }
};
static_assert(sizeof(Header)==32 && sizeof(Entry)==32);
using Hash = uint64_t (*)(const uint8_t*, size_t);

class Pack {
    int fd = -1;
    std::vector<Entry> index;
    uint64_t limit = 0;
    unsigned hits = 0, queries = 0, errors = 0;
    uint64_t sent = 0, original = 0;
    Hash digest;

    bool readAt(void* dst, size_t size, uint64_t off) const {
        auto* p = static_cast<uint8_t*>(dst);
        while (size) {
            const auto n = pread(fd, p, size, off);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) return false;
            off += n;
            p += n;
            size -= n;
        }
        return true;
    }

    bool openIndex() {
        struct stat st{};
        Header h{};
        if (fstat(fd,&st) || !S_ISREG(st.st_mode) || !readAt(&h,sizeof h,0) ||
            std::memcmp(h.magic,"TUNAGX01",8) || !h.count || h.count>262144 || h.reserved ||
            h.offset<sizeof h || h.offset>uint64_t(st.st_size) ||
            uint64_t(st.st_size)-h.offset != h.count*sizeof(Entry)) return false;
        limit = h.offset;
        index.resize(h.count);
        const size_t bytes = index.size()*sizeof(Entry);
        if (!readAt(index.data(),bytes,limit) ||
            digest(reinterpret_cast<const uint8_t*>(index.data()),bytes)!=h.check) return false;
        return std::is_sorted(index.begin(),index.end(),
                              [](const Entry& a,const Entry& b){return a.key()<b.key();});
    }

public:
    explicit Pack(Hash fn) : digest(fn) {
        const char* enabled = std::getenv("TUNA_SS_TEXTURAS");
        if ((enabled && !std::strcmp(enabled,"0")) || std::getenv("PETARI_DUMP")) return;
        const char* root = std::getenv("TUNA_GAMEDIR");
        const auto file = std::string(root && *root ? root : ".")+"/recursos/texturas.tgx";
        fd = open(file.c_str(),O_RDONLY|O_CLOEXEC);
        if (fd<0) {
            std::fprintf(stderr,"[ss-tex] sin paquete, usando GX original\n");
        } else if (!openIndex()) {
            std::fprintf(stderr,"[ss-tex] índice inválido, usando GX original\n");
            close(fd);
            fd = -1;
            std::vector<Entry>().swap(index);
        } else {
            std::fprintf(stderr,"[ss-tex] %zu entradas disponibles\n",index.size());
        }
    }
    Pack(const Pack&) = delete;
    Pack& operator=(const Pack&) = delete;
    ~Pack() { if (fd>=0) close(fd); }

    bool available() const { return fd >= 0; }

    template<class Key>
    const Entry* find(const Key& k, uint64_t hash) const {
        if (fd<0) return nullptr;
        const auto tag = uint16_t(k.fmt | (k.tlutFmt<<8));
        const auto wanted = std::make_tuple(hash,k.width,k.height,tag,k.levels);
        const auto pos = std::lower_bound(index.begin(),index.end(),wanted,
            [](const Entry& e,const auto& value){return e.key()<value;});
        if (pos==index.end() || pos->key()!=wanted) return nullptr;
        const Entry& e=*pos;
        if (e.codec==ASTC4 && !astc.load(std::memory_order_relaxed)) return nullptr;
        if (!e.width || e.width>1024 || !e.height || e.height>1024 || !e.levels || e.levels>11) return nullptr;
        return &e;
    }

    static size_t size(const Entry& e, unsigned code) {
        size_t bytes=0;
        for (unsigned l=0;l<e.levels;++l)
            bytes+=levelBytes(code,std::max(1u,unsigned(e.width)>>l),std::max(1u,unsigned(e.height)>>l));
        return bytes;
    }

    bool load(const Entry& e, std::vector<uint32_t>& pixels) const {
        const size_t bytes=size(e,e.codec);
        if (!bytes || e.offset<sizeof(Header) || e.offset>limit || bytes>limit-e.offset) return false;
        pixels.resize((bytes+3)/4);
        return readAt(pixels.data(),bytes,e.offset) &&
            digest(reinterpret_cast<const uint8_t*>(pixels.data()),bytes)==e.check;
    }

    template<class Image, class Key>
    bool get(Image& img, const Key& k, uint64_t hash) {
        ++queries;
        const Entry* found=find(k,hash);
        if (!found) return false;
        const Entry& e=*found;
        if (!load(e,img.rgba)) {
            if (!errors++) std::fprintf(stderr,"[ss-tex] datos dañados, recuperando desde GX\n");
            return false;
        }
        const size_t bytes=size(e,e.codec), rgba=size(e,RGBA8);
        img.width=e.width;
        img.height=e.height;
        img.levels=e.levels;
        img.ssCodec=e.codec;
        ++img.version;
        sent+=bytes;
        original+=rgba;
        if (++hits==1 || !(hits%128))
            std::fprintf(stderr,"[ss-tex] aciertos=%u consultas=%u GPU=%llu RGBA8=%llu bytes\n",
                         hits, queries, (unsigned long long)sent, (unsigned long long)original);
        return true;
    }
};

// El mismo material puede aparecer en varias direcciones de la RAM de Wii.
// Conservar únicamente referencias débiles, sin prolongar la vida en la GPU.
template<class Image>
class WeakImages {
    struct Slot {
        std::weak_ptr<Image> image;
        uint64_t hash=0;
        uint32_t fmt=0, palette=0;
    };
    Slot slots[512];

public:
    template<class Key>
    bool reuse(std::shared_ptr<Image>& image, const Key& k, uint64_t hash) {
        auto& slot = slots[hash % 512];
        if (slot.hash==hash && slot.fmt==k.fmt && slot.palette==k.tlutFmt) {
            auto live=slot.image.lock();
            if (live && live->width==k.width && live->height==k.height && live->levels==k.levels) {
                image=std::move(live);
                return true;
            }
        }
        image=std::make_shared<Image>();
        return false;
    }
    template<class Key>
    void keep(const std::shared_ptr<Image>& image, const Key& k, uint64_t hash) {
        slots[hash % 512]={image,hash,k.fmt,k.tlutFmt};
    }
};

template<class Image>
class SharedPack {
    Pack pack;
    WeakImages<Image> slots;
public:
    explicit SharedPack(Hash fn) : pack(fn) {}
    template<class Key>
    bool get(std::shared_ptr<Image>& image, const Key& k, uint64_t hash) {
        if (slots.reuse(image,k,hash)) return true;
        if (!pack.get(*image,k,hash)) return false;
        slots.keep(image,k,hash);
        return true;
    }
};
} // namespace ss_tex
