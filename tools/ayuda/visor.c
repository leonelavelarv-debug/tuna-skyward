// Ayuda independiente del juego. No carga datos de Wii ni modifica la NAND.
// Compatible con el ejecutable previo que se quedaba esperando a player.dol.
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/wait.h>
#include <dlfcn.h>

enum { AYUDA = 86 };
static volatile sig_atomic_t cancelar;
static void detener(int s) { (void)s; cancelar = 1; }

// Solo se reconoce el aviso exacto de la llamada manual del ejecutable anterior.
// Se vigila únicamente stderr del hijo que acabamos de crear, nunca un log viejo.
static int juego(const char *exe) {
    static const char aviso[] = "[tuna-ss] Mpls::forceLaunchMovie: el video de MotionPlus no está en el port";
    int f[2];
    if (pipe(f)) { perror("pipe"); return 1; }
    pid_t p = fork();
    if (p < 0) { perror("fork"); return 1; }
    if (!p) {
        signal(SIGINT,SIG_DFL);
        signal(SIGTERM,SIG_DFL);
        close(f[0]);
        if (dup2(f[1],2)<0) _exit(126);
        close(f[1]);
        execl(exe,exe,(char*)NULL);
        perror(exe);
        _exit(127);
    }
    close(f[1]);
    int pedido = 0, enviado = 0, status;
    char buf[8192], linea[sizeof aviso];
    size_t n = 0;
    for (;;) {
        if (cancelar && !enviado) { kill(p,SIGTERM); enviado=1; }
        ssize_t len = read(f[0],buf,sizeof buf);
        if (len<0 && errno==EINTR) continue;
        if (len<=0) break;
        fwrite(buf,1,(size_t)len,stderr);
        if (pedido) continue;
        for (ssize_t i=0; i<len; i++) {
            if (buf[i]=='\n') {
                if (n==sizeof aviso-1 && !memcmp(linea,aviso,n)) {
                    // Tuna GX tramita SIGTERM como cierre de ventana.
                    pedido=1;
                    fprintf(stderr,"[ayuda] MotionPlus solicitado en versión anterior, saliendo al visor\n");
                    kill(p,SIGTERM);
                    break;
                }
                n=0;
            } else if (n<sizeof linea) linea[n++]=buf[i];
        }
    }
    close(f[0]);
    while (waitpid(p,&status,0)<0) {
        if (errno!=EINTR) return 1;
        if (cancelar && !enviado) { kill(p,SIGTERM); enviado=1; }
    }
    if (cancelar) return 130;
    if (!WIFEXITED(status)) return WIFSIGNALED(status)?128+WTERMSIG(status):1;
    int rc = WEXITSTATUS(status);
    return pedido && rc==0 ? AYUDA : rc;
}

// Solo se necesita SDL2 de la consola al mostrar la ayuda. Sin SDL_ttf ni SDL_image.
typedef struct { int x,y,w,h; } Rect;
#define API(F) \
 F(int,Init,(uint32_t)) F(void,Quit,(void)) F(const char*,GetError,(void)) \
 F(void*,CreateWindow,(const char*,int,int,int,int,uint32_t)) F(void,DestroyWindow,(void*)) \
 F(void*,CreateRenderer,(void*,int,uint32_t)) F(void,DestroyRenderer,(void*)) \
 F(int,RenderSetLogicalSize,(void*,int,int)) F(void*,RWFromFile,(const char*,const char*)) \
 F(void*,LoadBMP_RW,(void*,int)) F(void,FreeSurface,(void*)) \
 F(void*,CreateTextureFromSurface,(void*,void*)) F(void,DestroyTexture,(void*)) \
 F(int,SetRenderDrawColor,(void*,uint8_t,uint8_t,uint8_t,uint8_t)) \
 F(int,RenderClear,(void*)) F(int,RenderCopy,(void*,void*,const Rect*,const Rect*)) \
 F(int,RenderFillRect,(void*,const Rect*)) F(void,RenderPresent,(void*)) \
 F(int,NumJoysticks,(void)) F(void*,GameControllerOpen,(int)) F(void,GameControllerClose,(void*)) \
 F(uint8_t,GameControllerGetButton,(void*,int)) F(int,PollEvent,(void*)) \
 F(const uint8_t*,GetKeyboardState,(int*)) F(uint32_t,GetTicks,(void)) F(void,Delay,(uint32_t))
#define DECL(t,n,args) static t (*n)args;
API(DECL)
static int visor(void) {
    void *lib=dlopen("libSDL2-2.0.so.0",RTLD_NOW|RTLD_LOCAL);
    if (!lib) { fprintf(stderr,"[ayuda] %s\n",dlerror()); return 1; }
#define LOAD(t,n,args) n=dlsym(lib,"SDL_" #n); if (!n) return 1;
    API(LOAD)
    enum { PAGINAS=4, DURACION=8500 };
    void *win=NULL,*ren=NULL,*pad=NULL,*tex[PAGINAS]={0};
    int rc=1;
    if (Init(0x20u|0x2000u)<0) goto fin;
    win=CreateWindow("Tuna Skyward",0,0,640,480,0x1001u);
    if (!win) goto fin;
    ren=CreateRenderer(win,-1,0);
    if (!ren || RenderSetLogicalSize(ren,640,480)<0) goto fin;
    const char *layout=getenv("TUNA_PAD_LAYOUT");
    const int aceptar=layout && !strcmp(layout,"xbox") ? 0 : 1;
    for (int i=0;i<PAGINAS;i++) {
        char path[48];
        snprintf(path,sizeof path,"ayuda-mpls/pagina-%d.bmp",i==0 && !aceptar ? 5 : i+1);
        void *rw=RWFromFile(path,"rb");
        if (!rw) goto fin;
        void *s=LoadBMP_RW(rw,1);
        if (!s) goto fin;
        tex[i]=CreateTextureFromSurface(ren,s);
        FreeSurface(s);
        if (!tex[i]) goto fin;
    }
    for (int i=0;i<NumJoysticks() && !pad;i++) pad=GameControllerOpen(i);
    int pagina=0,anterior=-1;
    uint32_t inicio=GetTicks();
    fprintf(stderr,"[ayuda] guía de controles activa, mando=%d\n",pad!=NULL);
    rc=0;
    while(!cancelar) {
        union { uint64_t align; uint32_t type; uint8_t bytes[128]; } ev;
        while(PollEvent(&ev)) if(ev.type==0x100) cancelar=1;
        const uint8_t *k=GetKeyboardState(NULL);
#define BOTON(b) (pad && GameControllerGetButton(pad,(b)))
        const int next=BOTON(aceptar)||BOTON(14)||k[40]||k[79];
        const int back=BOTON(1-aceptar)||k[41]||k[29];
        const int prev=BOTON(13)||k[80];
        const int botones=next|(back<<1)|(prev<<2);
        const int pulsado=botones&~anterior;
        anterior=botones;
        if (BOTON(4) && BOTON(6)) cancelar=1;
        if ((pulsado&2)||cancelar) break;
        uint32_t ahora=GetTicks(), transcurrido=ahora-inicio;
        if (pulsado&4) {
            if (pagina>0) --pagina;
            inicio=ahora; transcurrido=0;
        } else if ((pulsado&1)||transcurrido>=DURACION) {
            if (++pagina==PAGINAS) break;
            inicio=ahora; transcurrido=0;
        }
        SetRenderDrawColor(ren,14,44,53,255);
        RenderClear(ren);
        if (RenderCopy(ren,tex[pagina],NULL,NULL)<0) { rc=1; break; }
        Rect barra={0,474,(int)(640*transcurrido/DURACION),6};
        SetRenderDrawColor(ren,91,219,185,255);
        RenderFillRect(ren,&barra);
        RenderPresent(ren);
        Delay(32);
    }
fin:
    if (rc) fprintf(stderr,"[ayuda] no se pudo mostrar la guía: %s\n",GetError());
    if (pad) GameControllerClose(pad);
    for (int i=0;i<PAGINAS;i++) if(tex[i]) DestroyTexture(tex[i]);
    if (ren) DestroyRenderer(ren);
    if (win) DestroyWindow(win);
    Quit();
    return cancelar ? 130 : rc;
}
int main(int argc,char **argv) {
    struct sigaction sa={0};
    sa.sa_handler=detener;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGINT,&sa,NULL);
    sigaction(SIGTERM,&sa,NULL);
    if (argc==3 && !strcmp(argv[1],"--juego")) return juego(argv[2]);
    if (argc==2 && !strcmp(argv[1],"--guia")) return visor();
    return 2;
}
