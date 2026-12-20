"""Build registered room plates & a window matte using only the existing room art.
The geometry is expressed in a 1056 x 594 proof; all output stays at 1536 x 864.
"""
from pathlib import Path
from io import BytesIO
import json
from base64 import b64encode

from PIL import Image, ImageDraw, ImageFilter
import numpy as np

HERE=Path(__file__).resolve().parent
WEB=HERE.parents[2]/'yuandai/webui'
W,H=1536,864
Y,X=np.mgrid[:H,:W].astype('f')*(1056/W)


def picture(key):
    source=Image.open(WEB/'rooms'/f'living_{key}.jpg').convert('RGB')
    if key=='day':
        # Window posts at (559, 758) map to (553,750). Fix the small difference
        # in scale per side, keeping the lamp and sofa on the same axes.
        source=source.resize((W,H),Image.Resampling.LANCZOS)
        source=source.transform((W,H),Image.Transform.AFFINE,(1.004,0,4.6*W/1056,0,.999,0),Image.Resampling.BICUBIC)
    else:
        source=source.resize((W,H),Image.Resampling.LANCZOS)
    return np.asarray(source,dtype='f')/255


def shape(polys,feather=.9):
    image=Image.new('L',(W,H))
    draw=ImageDraw.Draw(image)
    for poly in polys:
        draw.polygon([(round(x*W/1056),round(y*H/594)) for x,y in poly],fill=255)
    return np.asarray(image.filter(ImageFilter.GaussianBlur(feather*W/1056)),dtype='f')/255


def smooth(a,b,x):
    t=np.clip((x-a)/(b-a),0,1)
    return t*t*(3-2*t)


def bell(x,y,w,h):
    return np.exp(-((X-x)/w)**2-((Y-y)/h)**2)


def mix(a,b,t):
    a, b = np.asarray(a), np.asarray(b)
    return a+(b-a)*np.asarray(t)[...,None]


def encode(arr,lossless=False):
    img=Image.fromarray(np.uint8(np.clip(arr*255+.5,0,255)))
    buf=BytesIO();img.save(buf,'WEBP',lossless=lossless,quality=95,method=5)
    return 'data:image/webp;base64,'+b64encode(buf.getvalue()).decode()


def make():
    day,dusk,night=[picture(key) for key in ['day','dusk','night']]
    # Preserve the foreground vase, footstool, curtains and window mullions.
    glass=shape([[(450,68),(547,55),(545,424),(475,414),(466,402),(455,399)],
                 [(559,54),(742,30),(731,450),(713,447),(703,431),(683,422),(663,418),(642,421),(627,428),(617,434),(557,425)],
                 [(760,27),(890,7),(867,470),(750,453)]])
    leaf=shape([[(816,219),(888,217),(886,462),(800,455)]],3)
    green=smooth(-.014,.028,dusk[:,:,1]-dusk[:,:,2])*smooth(.64,.37,dusk[:,:,0])
    plants=shape([[(845,234),(890,211),(920,233),(881,453),(870,422),(850,338),(814,290),(814,250)]],4)
    leaf*=np.maximum(green,plants*.88)
    glass*=1-leaf
    glass*=1-smooth(855,891,X)*.54
    sky=smooth(.52,.69,day[:,:,2])*smooth(.15,.025,day[:,:,0]-day[:,:,2])*smooth(300,140,Y)
    skyline=smooth(274,50,Y)
    # Use the same furniture plate for morning and noon. The light/shade on the
    # wall is baked into the day photo, so take a direct-light-free base from dusk.
    lamp=bell(397,236,56,72)
    interior=(dusk-[.134,.111,.067]*lamp[:,:,None])*[1.1,1.19,1.23]
    interior=np.clip(interior,0,1)
    noon=mix(interior,day,glass)
    warm=bell(457,289,211,250)
    morning=mix(interior*[.80,.84,.96]+[.022,.015,.047],day*[1.02,.9,.93]+[.014,.026,.038],glass)
    morning+=warm[:,:,None]*[.081,.039,.024]
    # Low rose-gold horizon on one side of the city, cool air above it.
    morning=mix(morning,[.92,.703,.689],glass*(.075+.12*bell(566,268,368,190)))
    morning=mix(morning,[.55,.693,.885],glass*sky*skyline*.47)
    morning+=glass[:,:,None]*bell(500,209,154,91)[:,:,None]*[.18,.065,.006]
    # Keep the real illuminated windows and the tower, not a uniform orange wash.
    sunset=dusk*[1.02,.922,.973]
    skyline2=smooth(.105,.25,dusk[:,:,2]-dusk[:,:,0])*smooth(299,145,Y)
    duskSky=mix([.98,.48,.358],[.36,.34,.66],smooth(229,13,Y))
    sunset=mix(sunset,duskSky,glass*skyline2*.86)
    sunset+=bell(765,222,234,107)[:,:,None]*glass[:,:,None]*[.245,.075,.007]
    sunset+=bell(357,218,163,154)[:,:,None]*[.06,.026,.014]
    night=night*[.994,.981,1.021]
    # Daylight contribution in the room, explicitly suppressed for overcast skies.
    shade=shape([[(0,0),(421,0),(420,340),(295,321),(259,321),(211,340),(107,350),(47,371),(0,391)]],7)
    side=smooth(373,405,Y+.73*X)*smooth(455,401,X)*smooth(59,102,Y)*shade
    beam=smooth(252,288,Y+.23*X)*smooth(396,354,Y+.21*X)*shade
    morn=np.clip(.88*beam+.21*side+.44*bell(268,382,188,54)+.42*bell(464,475,200,70),0,1)
    bright=np.clip(.87*side+.54*bell(300,385,251,104)+.54*bell(547,508,295,114),0,1)
    indoor=1-glass
    data={k:encode(v) for k,v in [('morning',morning),('noon',noon),('evening',sunset),('night',night)]}
    data['mask']=encode(np.dstack((glass,morn*indoor,bright*indoor)),True)
    return data


if __name__=='__main__':
    out=HERE/'plates.js'
    out.write_text('// Generated locally by plates.py.\nwindow.RoomPlates='+json.dumps(make())+';\n',encoding='utf8')
    print(out.name,out.stat().st_size)
