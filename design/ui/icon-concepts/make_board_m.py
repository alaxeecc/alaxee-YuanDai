# 第二轮创意：从白底抠出来，按 Win11 实际尺寸放在深浅背景上看
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops
import numpy as np
FONT='/tmp/fonts/NotoSansSC_400Regular.ttf'
F=lambda n:ImageFont.truetype(FONT,n)
def cut(path):
    im=Image.open(path).convert('RGB'); w,h=im.size
    a=np.asarray(im).astype(int)
    bgc=np.median(np.concatenate([a[:8].reshape(-1,3),a[-8:].reshape(-1,3)]),axis=0)
    near=(np.abs(a-bgc).max(2)<16).astype(np.uint8)*255
    m=Image.fromarray(near,'L'); m=m.copy()
    # flood from the border: background = near-white connected to the edge
    seed=Image.new('L',(w+2,h+2),255); seed.paste(m,(1,1))
    ImageDraw.floodfill(seed,(0,0),128,thresh=0)
    bgm=np.asarray(seed.crop((1,1,w+1,h+1)))==128
    alpha=Image.fromarray((~bgm*255).astype(np.uint8),'L')
    # soft edge: near the boundary use how far from white each pixel is
    dist=np.clip(np.abs(a-bgc).max(2)/40,0,1)
    edge=np.asarray(alpha.filter(ImageFilter.MaxFilter(3)))>0
    al=np.where(bgm & edge, dist*255, np.asarray(alpha)).astype(np.uint8)
    out=im.convert('RGBA'); out.putalpha(Image.fromarray(al,'L'))
    bb=out.getchannel('A').point(lambda v:255 if v>8 else 0).getbbox()
    out=out.crop(bb); cw,ch=out.size; S=int(max(cw,ch)*1.04)
    sq=Image.new('RGBA',(S,S),(0,0,0,0)); sq.paste(out,((S-cw)//2,(S-ch)//2))
    return sq.resize((512,512),Image.LANCZOS)
items_old=[('n1.png','A 眉月','一笔浓墨是眉、是远山、也是仰着的月牙，笔尖升起晨星'),
       ('n2.png','B 朱印·墨眉','你喜欢的 1 和 6 合在一起：深玫瑰色的印，白色一笔远山眉，上面一颗星'),
       ('n3.png','C 墨滴','一滴墨（远黛的"黛"就是画眉的墨），里面是远山和晨星'),
       ('n4.png','D 祥云','一朵如意云，云卷像眉、像远山，卷里托着晨星'),
       ('n5.png','E 团扇','一柄团扇，扇面画着暮色远山和晨星')]
items=[('m1.png','A 郁金香','茶几上那束粉郁金香，摘一朵'),
       ('m2.png','B 珍珠','窗外东方明珠的那颗粉珍珠，表面映着她的窗，高光处一点星'),
       ('m3.png','C 浮雕','她房间那面粉色灰泥墙，像沙发上那只浮雕抱枕一样刻出远山眉和星'),
       ('m4.png','D 烛光','茶几上那盏蜡烛，暖光一圈——她在家'),
       ('m5.png','E 她的窗','她的窗：纱帘、拱窗、窗外破晓的东方明珠和一颗星')]
OUT='round3.jpg'
bgs=[('Win11 深色任务栏',(32,32,32)),('Win11 浅色任务栏',(243,243,243)),('深色壁纸',(18,40,78)),('浅色壁纸',(196,214,232))]
sizes=[(96,'大图标'),(60,'桌面'),(30,'任务栏'),(20,'托盘')]
colw=310; rowh=170; left=300; top=50
out=Image.new('RGB',(left+colw*4,top+rowh*len(items)),(22,16,22)); d=ImageDraw.Draw(out)
for j,(n,c) in enumerate(bgs): d.text((left+j*colw+10,14),n,fill=(235,220,228),font=F(20))
for i,(f,name,desc) in enumerate(items):
    ic=cut(f); ic.save(f.replace('.png','-cut.png'))
    y=top+i*rowh; d.text((14,y+30),name,fill=(240,220,230),font=F(26))
    # wrap desc
    line='';yy=y+72
    for ch in desc:
        if d.textlength(line+ch,font=F(15))>270: d.text((14,yy),line,fill=(170,150,160),font=F(15)); yy+=22; line=''
        line+=ch
    d.text((14,yy),line,fill=(170,150,160),font=F(15))
    for j,(n,c) in enumerate(bgs):
        x=left+j*colw; d.rectangle([x+4,y+4,x+colw-4,y+rowh-4],fill=c); cx=x+16
        for s,lab in sizes:
            e=ic.resize((s,s),Image.LANCZOS); out.paste(e,(cx,y+70-s//2),e)
            d.text((cx,y+132),lab,fill=(130,130,130),font=F(14)); cx+=max(s,30)+24
out.save(OUT,quality=92)
