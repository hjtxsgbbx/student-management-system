"""Render the original Folio campus plate. Build-time artwork; not a runtime dependency."""
from pathlib import Path
import math
import random

from PIL import Image, ImageDraw


def render():
    scale = 2
    width, height = 980, 790
    image = Image.new('RGB', (width * scale, height * scale), '#e2efe5')
    pen = ImageDraw.Draw(image)
    ink, pine, mint, paper = '#254d42', '#467362', '#9bc4ab', '#fbf7df'
    rng = random.Random(47)

    def poly(points, color, stroke=None):
        points = [(round(x * scale), round(y * scale)) for x, y in points]
        pen.polygon(points, fill=color)
        if stroke:
            pen.line(points + [points[0]], fill=stroke, width=2 * scale, joint='curve')

    def line(points, color, weight=1):
        pen.line([(round(x*scale), round(y*scale)) for x, y in points], fill=color, width=max(1,round(weight*scale)))

    def circle(x, y, r, color):
        pen.ellipse(((x-r)*scale,(y-r)*scale,(x+r)*scale,(y+r)*scale),fill=color)

    def iso(x,y,z=0):
        return (460 + (x-y)*.92, 420 + (x+y)*.40-z)

    def face(corners, color, stroke=None):
        poly([iso(*p) for p in corners], color, stroke)

    def box(x,y,z,w,d,h,top,front,side,edge=ink):
        face([(x,y+d,z),(x+w,y+d,z),(x+w,y+d,z+h),(x,y+d,z+h)],front,edge)
        face([(x+w,y,z),(x+w,y+d,z),(x+w,y+d,z+h),(x+w,y,z+h)],side,edge)
        face([(x,y,z+h),(x+w,y,z+h),(x+w,y+d,z+h),(x,y+d,z+h)],top,edge)

    def tree(x,y,h):
        cx,cy=iso(x,y); a,b=iso(x+26,y+8)
        poly([(cx-5,cy),(cx+4,cy+3),(a+7,b),(a,b-3)],'#a6c3a8')
        line([(cx,cy),(cx,cy-h*.72)],ink,3)
        r=h*.26
        for dx,dy,rs,color in [(0,0,1,'#64957e'),(-.32,-.1,.72,'#80ab8c'),(.24,-.48,.76,'#7da789'),(-.12,-.73,.67,'#96b996')]:
            circle(cx+dx*r,cy-h*.62+dy*r,r*rs,color)
        line([(cx,cy-h*.38),(cx,cy-h*.8)],'#547d65',1)

    # Quiet drafting field, registration marks and offset sun in a limited print palette.
    for n in range(-1250,1500,45):
        line([(0,n),(width,n+width*.435)],'#d3e4d8',.6)
        line([(0,n),(width,n-width*.435)],'#d3e4d8',.6)
    circle(744,196,84,'#ec9c72')
    for y in range(120,273,5):
        rad=84**2-(y-196)**2
        if rad>0:
            span=math.sqrt(rad); line([(744-span+2,y),(744+span-2,y)],'#e5916d',.5)
    # Ground plate and paths.
    box(-248,-190,-9,485,394,9,'#c9d9b6','#95b499','#82a891',None)
    for y in [-142,100,144]:
        face([(-245,y,1),(237,y,1),(237,y+9,1),(-245,y+9,1)],'#f2ecce')
    face([(106,-182,1),(124,-182,1),(124,200,1),(106,200,1)],'#f6e8c8')
    for x,y,h in [(-211,-120,73),(-176,-139,62),(-143,-153,83),(117,-165,64),(166,-143,75),(207,-106,59)]:
        tree(x,y,h)
    # Large reading room: glazed body, projecting cornice, closely set stone fins.
    box(-167,-83,0,278,149,12,paper,'#c5cfb4','#a6bea3')
    box(-163,-80,12,271,143,110,'#e1ddbf','#729587','#43695d')
    for x in range(-157,105,24):
        box(x,62,13,6,5,103,'#fff4ce','#f6e8bf','#9aa78c',None)
    for y in range(-75,61,22):
        box(106,y,13,4,5,105,'#f8ebcc','#bac6a2','#b6c3a1',None)
    for z in [29,59,88]:
        line([iso(-161,63,z),iso(106,63,z)],'#b2c6b2',1.4)
        line([iso(109,-78,z),iso(109,62,z)],'#789d88',1.3)
    box(-175,-91,120,293,164,10,'#fff6da','#e3cea8','#b3baa1')
    box(-162,-78,130,267,138,5,'#d1d7b9','#f5e8c5','#8fa58f',None)
    # Raised rear archive with an articulated roof lantern.
    box(-126,-55,135,160,84,43,'#fbf3d6','#d5dfc4','#608676')
    for x in range(-119,31,15):
        face([(x,30,144),(x+9,30,144),(x+9,30,169),(x,30,169)],'#73988a')
    box(-131,-60,177,170,93,6,'#fff8df','#e3dcc0','#a6b499')
    for i in range(6):
        x=-120+i*25
        face([(x,-50,183),(x+22,-50,183),(x+22,21,183),(x,21,183)],'#b6c8af')
        line([iso(x+2,-48,184),iso(x+2,18,184)],paper,1)
    # Front entrance: a series of open arches, cut into the facade rather than printed on it.
    box(-105,74,0,196,47,74,paper,'#f1dfb6','#c4c5a7')
    for x in range(-96,83,36):
        pts=[(x,122,9),(x+25,122,9),(x+25,122,43)]
        pts += [(x+12.5+12.5*math.cos(t*math.pi/18),122,43+16*math.sin(t*math.pi/18)) for t in range(19)]
        face(pts,'#527968'); line([iso(x+12,122,9),iso(x+12,122,52)],'#8ba998',1.4)
    box(-111,69,74,209,58,6,'#fff4d7','#ddc6a3','#acb59a')
    for i in range(4):
        box(-61,125+i*5,0,103,5,9-i*2,paper,'#bdc5a7','#94aa91',None)
    for x,y,h in [(-202,78,75),(-210,136,65),(-135,161,85),(92,167,62),(177,91,82),(210,45,59)]:
        tree(x,y,h)
    # Human-scale details give the building a legible size.
    for x,y,col in [(16,158,'#bd6349'),(27,161,ink),(153,121,ink),(-92,151,'#a7674a')]:
        cx,cy=iso(x,y); circle(cx,cy-13,2.4,col);line([(cx,cy-10),(cx,cy-5)],col,3);line([(cx-1,cy-5),(cx-2,cy)],ink);line([(cx+1,cy-5),(cx+2,cy)],ink)
    # Sparse print grain; deterministic so future exports are identical.
    for _ in range(11000):
        px=rng.randrange(image.width); py=rng.randrange(image.height)
        old=image.getpixel((px,py)); image.putpixel((px,py),tuple(max(0,v-8) for v in old))
    out=Path(__file__).resolve().parents[1]/'src/main/resources/static/art'
    out.mkdir(exist_ok=True)
    image.resize((1470,1185),Image.Resampling.LANCZOS).save(out/'reading-room.webp',quality=90,method=6)


if __name__ == '__main__':
    render()
