"""Genera la ayuda de la RG35XX H sin imágenes ni datos del disco."""
from pathlib import Path
import sys
from PIL import Image, ImageDraw, ImageFont

PAGES = [
    ('Perfil Nintendo', 'MotionPlus es virtual. Usa los botones de la consola.',
     [('A · derecha','Confirma. Mantén A para correr.'),('B · abajo','Cancela o vuelve atrás.'),
      ('X · arriba','Rastreo. Elige con el stick izquierdo.'),('Y · izquierda','Giro horizontal durante el combate.')]),
    ('Elegir partida y nombre', 'Suelta el stick derecho para detener el puntero.',
     [('R1','Mantenlo para apuntar con precisión.'),('R3','Con el stick en reposo, pulsa para centrar.'),
      ('A o R2','Elige la letra que está bajo el puntero.'),('Derecho','Al soltarlo, la mano se queda donde está.')]),
    ('Movimiento y objetos', 'El perfil natural adapta el mando a cada acción.',
     [('L1','Centra la cámara o fija un objetivo.'),('L2','Mantén y elige con el stick derecho.'),
      ('Select','Abre la alforja. Suelta para confirmar.'),('Start','Abre el mapa durante la aventura.')]),
    ('Volver a la aventura', 'Al cerrar la ayuda, el juego arranca en el título.',
     [('A o B','Regresa al título. Guarda antes de salir.'),('R3 y L3','Son los clics de los sticks.'),
      ('Depuración','Desactívala para jugar con esos clics.'),('Salir','Mantén Select y Start para ir a KNULLI.')])
]

def generar(dest):
    dest.mkdir(parents=True,exist_ok=True)
    xbox=('Perfil Xbox', PAGES[0][1], list(zip(['A · abajo','B · derecha','X · izquierda','Y · arriba'],
                                                   [r[1] for r in PAGES[0][2]])))
    for num,(titulo,sub,items) in enumerate(PAGES+[xbox],1):
        im=Image.new('RGB',(1280,960),'#102F37')
        d=ImageDraw.Draw(im)
        def text(x,y,s,size,color='#f7f6ed',bold=False,w=590):
            while size>14:
                f=ImageFont.truetype('DejaVuSans'+('-Bold' if bold else '')+'.ttf',size*2)
                if d.textlength(s,font=f)<=w*2: break
                size-=1
            assert d.textlength(s,font=f)<=w*2
            d.text((x*2,y*2),s,font=f,fill=color,anchor='lt')
        mint='#86E5C7'
        text(26,24,'TUNA SKYWARD    /    GUÍA DE CONTROLES',16,mint,True)
        text(552,24,f'0{1 if num==5 else num} / 04',15,mint,True,80)
        text(24,61,titulo,34,'#ffcf7a',True)
        text(26,111,sub,20)
        for i,(b,desc) in enumerate(items):
            y=150+i*62
            d.rounded_rectangle((48,y*2,1232,(y+54)*2),radius=18,fill='#1e4650')
            text(38,y+16,b,19,mint,True,136)
            text(184,y+16,desc,20,w=417)
        text(25,425,'B   Volver al título',17,'#ffcf7a',True)
        text(241,425,'Cruceta   Anterior / siguiente',16)
        text(526,425,'A   Volver' if num==4 else 'A   Seguir',17,mint,True,94)
        im.resize((640,480),getattr(Image,'Resampling',Image).LANCZOS).quantize(128).save(dest/f'pagina-{num}.bmp')

if __name__=='__main__':
    generar(Path(sys.argv[1]))
