// Pruebas independientes del juego. El hash bloqueado simula una microSD
// lenta. El consumidor tiene que terminar ANTES de desbloquear al lector.
#include "gx_record.h"
#include "ss_stream.h"
#include "ss_upload.h"
#include "gxhash.c"
#include <EGL/egl.h>
#include <cassert>
#include <filesystem>
#include <fstream>
#include <unordered_map>
#include <array>
#include <thread>

namespace gpu { TexImage::~TexImage() { if (glTex) glDeleteTextures(1,&glTex); } }
using namespace ss_tex;
using gpu::TexImage;
using namespace std::chrono_literals;
static std::atomic<bool> hold{},inside{};
static uint64_t slow(const uint8_t* p,size_t n) {
    if (hold) {
        inside=true;
        while (hold) std::this_thread::sleep_for(1ms);
    }
    return gxhash(p,n);
}
template<class F> void until(F fn) {
    const auto end=std::chrono::steady_clock::now()+5s;
    while (!fn()) {
        assert(std::chrono::steady_clock::now()<end);
        std::this_thread::sleep_for(1ms);
    }
}

struct Key { uint32_t width,height,fmt,tlutFmt,levels; };
static void lru() {
    struct Record { std::shared_ptr<TexImage> image; uint64_t checkedFrame; };
    std::unordered_map<int,Record> map;
    auto a=std::make_shared<TexImage>(),b=std::make_shared<TexImage>(),c=std::make_shared<TexImage>();
    a->ssBytes=60; b->ssBytes=40; c->ssBytes=80;
    map[1]={a,199}; map[2]={a,180}; map[3]={b,170}; map[4]={c,160}; map[5]={b,1};
    auto r=trim(map,200,80);
    assert(r.active==60 && r.idle==40 && r.evicted==2 && !map.count(4) && !map.count(5));
    assert(c.use_count()==1); // Cuadro aún en vuelo
    r=trim(map,201,0);
    assert(r.idle==0 && map.empty());
    Budget m;
    m.sample(143*1024); assert(m.pressure);
    m.sample(155*1024); assert(m.pressure);
    m.sample(160*1024); assert(!m.pressure);
}

static void uploadCheck(TexImage& img,GLenum format) {
    glGenTextures(1,&img.glTex);
    glBindTexture(GL_TEXTURE_2D,img.glTex);
    upload(img);
    for (unsigned i=0;i<img.levels;++i) {
        GLint fmt=0,w=0;
        glGetTexLevelParameteriv(GL_TEXTURE_2D,i,GL_TEXTURE_INTERNAL_FORMAT,&fmt);
        glGetTexLevelParameteriv(GL_TEXTURE_2D,i,GL_TEXTURE_WIDTH,&w);
        assert(unsigned(fmt)==format && w==int(img.width>>i));
    }
    assert(glGetError()==GL_NO_ERROR);
}

static void test(const std::string& dir) {
    std::filesystem::create_directories(dir+"/recursos");
    const std::string path=dir+"/recursos/texturas.tgx";
    uint8_t data[64]{};
    for (unsigned i=0;i<64;++i) data[i]=i;
    uint8_t pal[32]{};
    pal[0]=0xf8;
    const Key i8{8,4,1,0,2},ci{8,8,8,1,1};
    const uint64_t h=gxhash(data,64),hci=gxhash(data,32)^(31*gxhash(pal,32));
    uint8_t pixels[40]{};
    std::memcpy(pixels,data,36); std::memcpy(pixels+36,data+40,4);
    uint8_t indices[256]{};
    gpu::decodeTexture(indices,data,8,8,8,reinterpret_cast<uint16_t*>(pal),1);
    Entry rows[]={{h,32,gxhash(pixels,40),8,4,1,2,R8},
                  {hci,72,gxhash(indices,256),8,8,264,1,RGBA8}};
    if (rows[1].key()<rows[0].key()) std::swap(rows[0],rows[1]);
    Header hdr{};
    std::memcpy(hdr.magic,"TUNAGX01",8);
    hdr.count=2; hdr.offset=328; hdr.check=gxhash(reinterpret_cast<uint8_t*>(rows),sizeof rows);
    {
        std::ofstream out(path,std::ios::binary);
        out.write((char*)&hdr,sizeof hdr).write((char*)pixels,40).write((char*)indices,256).write((char*)rows,sizeof rows);
        assert(out);
    }
    Reader reader(slow);
    until([&]{return reader.pack()!=nullptr;});
    assert(reader.pack()->available());
    auto& budget=*reader.budget;
    TexImage valid,delayed,bad,absent;
    assert(!reader.submit(absent,i8,h+1,data,64,nullptr,0));
    assert(!reader.pack()->find(Key{8,8,8,2,1},hci));
    WeakImages<TexImage> slots;
    std::shared_ptr<TexImage> first,second;
    assert(!slots.reuse(first,i8,h));
    first->width=8; first->height=4; first->levels=2;
    slots.keep(first,i8,h);
    assert(slots.reuse(second,i8,h) && first==second);
    assert(!slots.reuse(second,Key{8,4,1,0,1},h));
    assert(reader.submit(valid,i8,h,data,64,nullptr,0));
    until([&]{return valid.ssRequest->state.load()==Request::ready;});
    finish(valid);
    assert(valid.ssCodec==R8 && valid.ssBytes==40 && !memcmp(valid.rgba.data(),pixels,40));
    uploadCheck(valid,GL_R8);
    until([&]{return !budget.pending;});
    hold=true;
    assert(reader.submit(delayed,ci,hci,data,32,pal,32));
    until([]{return inside.load();});
    pal[0]=0; data[0]=255; // La memoria del juego ya cambió
    finish(delayed);
    assert(budget.late==1 && !memcmp(delayed.rgba.data(),indices,256));
    uploadCheck(delayed,GL_RGBA8);
    data[0]=0;
    // Saturar la cola sin esperar. Soltar trabajos cancelados devuelve su reserva.
    {
        std::array<TexImage,256> dropped;
        for (auto& img:dropped) assert(reader.submit(img,i8,h,data,64,nullptr,0));
        assert(!reader.submit(absent,i8,h,data,64,nullptr,0));
        assert(budget.pending<=Budget::limit);
    }
    hold=false;
    until([&]{return !budget.pending;});
    assert(!memcmp(delayed.rgba.data(),indices,256));
    // Forzar el límite de bytes independientemente del límite de trabajos.
    budget.pending=Budget::limit-103;
    assert(!reader.submit(absent,i8,h,data,64,nullptr,0));
    budget.pending=0;
    {
        std::fstream out(path,std::ios::in|std::ios::out|std::ios::binary);
        out.seekp(32); out.put(char(99)); assert(out);
    }
    assert(reader.submit(bad,i8,h,data,64,nullptr,0));
    until([&]{return bad.ssRequest->state.load()==Request::failed;});
    finish(bad);
    assert(budget.corrupt==1 && bad.ssCodec==RGBA8 && bad.rgba.size()==40);
    for (int i=0;i<40;++i) assert(bad.rgba[i]==uint32_t(pixels[i])*0x01010101);
    uploadCheck(bad,GL_RGBA8);
    until([&]{return !budget.pending;});
    assert(budget.hits==1 && reader.rejected==2);
}

int main(int argc,char** argv) {
    assert(argc==2);
    setenv("TUNA_GAMEDIR",argv[1],1);
    assert(streaming());
    EGLDisplay d=eglGetDisplay(EGL_DEFAULT_DISPLAY);
    assert(eglInitialize(d,nullptr,nullptr));
    EGLConfig config;
    EGLint n,attrs[]={EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,EGL_NONE};
    assert(eglChooseConfig(d,attrs,&config,1,&n) && n);
    EGLint options[]={EGL_CONTEXT_CLIENT_VERSION,3,EGL_NONE};
    auto ctx=eglCreateContext(d,config,EGL_NO_CONTEXT,options);
    assert(eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,ctx));
    lru();
    test(argv[1]);
    eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT);
    eglDestroyContext(d,ctx);
    eglTerminate(d);
    puts("OK caché TGX: lectura, subida GLES, paleta, plazos, descarte, corrupción, LRU y presión");
}
