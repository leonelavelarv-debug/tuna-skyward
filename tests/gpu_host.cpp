// Lector compilado en PC. El test prepara un BRRES con dos niveles R8.
#include "ss_textures.h"
#include <cassert>
#include "gxhash.c"

struct Image {
    uint32_t width=0,height=0,levels=0,version=0,ssCodec=0;
    std::vector<uint32_t> rgba;
};
struct Key { uint32_t width, height, fmt, tlutFmt, levels; };

int main(int argc, char**) {
    ss_tex::Pack pack(gxhash);
    Image img;
    uint8_t bytes[64];
    for (int i=0;i<64;i++) bytes[i]=uint8_t(i);
    Key k{8,4,1,0,2};
    const bool hit=pack.get(img,k,gxhash(bytes,sizeof bytes));
    if (argc>1) { assert(!hit && !img.version); return 0; }
    assert(hit && img.ssCodec==ss_tex::R8 && img.width==8 && img.height==4 && img.levels==2);
    auto* p=reinterpret_cast<uint8_t*>(img.rgba.data());
    assert(!std::memcmp(p,bytes,32) && p[32]==32 && p[36]==40);
    ss_tex::SharedPack<Image> shared(gxhash);
    std::shared_ptr<Image> a,b;
    assert(shared.get(a,k,gxhash(bytes,64)));
    assert(shared.get(b,k,gxhash(bytes,64)) && a==b);
    std::weak_ptr<Image> released=a;
    a.reset(); b.reset(); assert(released.expired());
    assert(!shared.get(a,k,123) && a && !a->version);
    k.levels=1;
    assert(pack.get(img,k,gxhash(bytes,32)));
    bytes[31]^=1;
    assert(!pack.get(img,k,gxhash(bytes,32)));
    bytes[31]^=1;
    k.width=4;
    assert(!pack.get(img,k,gxhash(bytes,32)));
    k={8,8,8,1,1};
    uint8_t pal[32]{};
    auto key=gxhash(bytes,32)^(gxhash(pal,32)*31);
    assert(pack.get(img,k,key));
    k.tlutFmt=2;
    assert(!pack.get(img,k,key));
    k.tlutFmt=1;
    pal[31]=1;
    assert(!pack.get(img,k,gxhash(bytes,32)^(gxhash(pal,32)*31)));
}
