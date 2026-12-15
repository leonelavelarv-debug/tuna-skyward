// Mismo hash de contenido que hashRange de Tuna GX. Solo para cocinar
// en la PC. La consola ya calcula la clave para su caché de texturas.
#include <stdint.h>
#include <string.h>
static const uint64_t p1 = UINT64_C(0x9E3779B185EBCA87), p2 = UINT64_C(0xC2B2AE3D27D4EB4F);
static inline uint64_t mix(uint64_t a, uint64_t b) {
    a += b*p2;
    return ((a<<31) | (a>>33))*p1;
}
static inline uint64_t word(const unsigned char *p) {
    uint64_t v;
    memcpy(&v,p,8);
    return v;
}
uint64_t gxhash(const unsigned char *p, size_t n) {
    uint64_t h[] = {p1+p2,p2,0,0-p1};
    size_t i=0;
    for (;i+32<=n;i+=32)
        for (int j=0;j<4;j++) h[j]=mix(h[j],word(p+i+8*j));
    uint64_t r=h[0] ^ (h[1]*3) ^ (h[2]*5) ^ (h[3]*7) ^ n;
    for (;i+8<=n;i+=8) r=mix(r,word(p+i));
    for (;i<n;i++) r=mix(r,p[i]);
    r=(r^(r>>29))*p1;
    return r^(r>>32);
}
