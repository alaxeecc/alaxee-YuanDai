from PIL import Image, ImageDraw, ImageFilter
import numpy as np
def gb(arr,r):
    n=int(r*3); x=np.arange(-n,n+1); k=np.exp(-x**2/(2*r*r)); k/=k.sum()
    f=lambda v: np.convolve(np.pad(v,n,mode='edge'),k,'valid')
    arr=np.asarray(arr,float)
    out=np.apply_along_axis(f,0,arr); out=np.apply_along_axis(f,1,out)
    return out
src=np.asarray(Image.open('1-黛眉.jpg').convert('RGB')).astype(float)
bg=np.array([247.,239.,222.])
a=np.zeros(src.shape[:2])
YY,XX=np.mgrid[:512,:512]; bright=np.clip(1-(np.hypot(XX-257,YY-126)-14)/16,0,1)
for c in range(3):
    v=src[...,c]; b=bg[c]
    a=np.maximum(a,np.where(v<b,(b-v)/b,(v-b)/max(255-b,1)*bright))
a=np.clip((a-0.09)/0.91,0,1)
box=Image.new('L',(512,512),0); ImageDraw.Draw(box).rounded_rectangle([78,92,432,345],40,fill=255)
a=a*np.asarray(box.filter(ImageFilter.GaussianBlur(10)))/255
# smooth the faint haze (paper grain), keep crisp where opaque
asm=gb(a,5.0)
t=np.clip((a-0.3)/0.3,0,1)
a=asm*(1-t)+a*t
a=np.clip((a-0.03)/0.97,0,1)
# edge colours pulled from interior (premultiplied blur weighted by opacity)
w=a**3
C=gb(src*w[...,None],6)/np.maximum(gb(w,6),1e-4)[...,None]
k=np.clip((a-0.5)/0.4,0,1)[...,None]
col=np.clip(C*(1-k)+src*k,0,255)
el=Image.fromarray(np.dstack([col,a*255]).astype(np.uint8),'RGBA')
bb=el.getchannel('A').point(lambda v:255 if v>3 else 0).getbbox(); print(bb)
el=el.crop(bb); w_,h_=el.size; S=int(max(w_,h_)*1.06)
sq=Image.new('RGBA',(S,S),(0,0,0,0)); sq.paste(el,((S-w_)//2,(S-h_)//2)); sq=sq.resize((512,512),Image.LANCZOS)
sq.save('/tmp/el3.png')
im=Image.new('RGB',(1024,512),(32,32,32)); im.paste((243,243,243),(512,0,1024,512)); im.paste(sq,(0,0),sq); im.paste(sq,(512,0),sq); im.save('/tmp/elchk3.jpg')
