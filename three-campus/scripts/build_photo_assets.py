"""Blender 5.3 photo-reference reconstruction with individually exported models."""
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys

import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_campus_landmarks import MATERIALS, Model, southwest_gate_model
import photo_architecture as revised

MATERIALS.update(
    brick=(.39,.127,.068), brick_red=(.53,.133,.066), brick_deep=(.26,.087,.054), cream=(.73,.62,.43),
    chalk=(.72,.71,.62), window_dark=(.052,.088,.086), glazing=(.13,.205,.20), orange=(.68,.329,.071),
    steel=(.55,.65,.63), aged_zinc=(.235,.286,.269), black=(.065,.082,.073), track_red=(.46,.13,.097),
    turf=(.139,.31,.070), turf_alt=(.247,.411,.091), line=(.83,.84,.68),
    stand_blue=(.09,.23,.46), stand_green=(.084,.35,.24), stand_yellow=(.60,.31,.035),
    stand_red=(.49,.13,.105), asphalt=(.29,.30,.27), lake=(.13,.27,.26), hedge=(.106,.22,.10),
    track_deep=(.44,.145,.112), track_warm=(.56,.178,.116), track_apron=(.205,.339,.154),
    context_lawn=(.335,.414,.235), context_grass=(.44,.50,.31), context_stone=(.60,.60,.50),
    context_grey=(.46,.46,.38), context_water=(.22,.40,.44), context_footprint=(.61,.58,.49),
    context_wood=(.135,.31,.106), context_canopy=(.24,.38,.137),
    flower_gold=(.67,.447,.084), flower_pink=(.52,.263,.365),
)
MATERIALS.update(revised.COLORS)


class Building(Model):
    def outline(self,spec,low,high,style):
        for part in spec['parts']:
            vertices=part['vertices']
            n=len(vertices)
            top=[tuple(i+n for i in row) for row in part['faces']]
            bottom=[tuple(reversed(row)) for row in part['faces']]
            side=[]
            start=0
            for size in part['rings']:
                for i in range(size):
                    a,b=start+i,start+(i+1)%size
                    side.append((a,b,b+n,a+n))
                start+=size
            self.shape([(*p,z) for z in (low,high) for p in vertices],[*top,*bottom,*side],style)

    def beam(self,a,b,r,style,segments=8):
        a,b=Vector(a),Vector(b)
        direction=(b-a).normalized()
        tangent=direction.cross(Vector((0,0,1)))
        if tangent.length < .001:
            tangent=direction.cross(Vector((1,0,0)))
        tangent.normalize()
        other=direction.cross(tangent)
        self.sweep([a,b],[r,r],lambda t: math.cos(t)*tangent+math.sin(t)*other,style,segments)

    def sweep(self,centers,radii,normal,style,segments):
        points=[tuple(Vector(center)+radius*normal(math.tau*i/segments)) for center,radius in zip(centers,radii,strict=True)
                for i in range(segments)]
        faces=[tuple(reversed(range(segments))),tuple(range(len(points)-segments,len(points)))]
        for row in range(len(centers)-1):
            for i in range(segments):
                a,b=row*segments+i,row*segments+(i+1)%segments
                faces.append((a,b,b+segments,a+segments))
        self.shape(points,faces,style)

    def profile(self,x,y,profile,style,segments=36):
        self.sweep([(x,y,z) for z,_ in profile],[r for _,r in profile],
                   lambda t: Vector((math.cos(t),math.sin(t),0)),style,segments)

    def tree(self,x,y,z,h,dark=False,species=None):
        self.profile(x,y,[(z,.23),(z+h*.62,.14)],'brick_deep',7)
        self.profile(x,y,[(z+h*.25,h*.19),(z+h*.52,h*.375),(z+h*.77,h*.28),(z+h,h*.06)],
                     'flower_'+species if species else 'context_wood' if dark else 'context_canopy',9)

    def steps(self,x,y,top,width,depth,n):
        for i in range(n):
            self.box(x,y+depth*i/n,top*(i+1)/(2*n),width,depth/n+.08,top*(i+1)/n,'stone')

    def pane(self,x,y,z,width,height,grid=True):
        self.box(x,y,z,width,.13,height,'window_dark')
        if not grid:
            return
        for dx in (-.42,0,.42):
            self.box(x+dx*width,y-.078,z,.076,.045,height,'cream')
        for dz in (-.45,-.10,.27,.46):
            self.box(x,y-.078,z+dz*height,width,.048,.067,'cream')

    def facade(self,center,y,width,rows,step,start,bays,grid=True):
        for i in range(rows):
            z=start+step*i
            for j in range(bays):
                x=center+width*((j+.5)/bays-.5)
                self.pane(x,y,z,width/bays*.55,step*.61,grid)

    def mapped_facades(self,spec,rows,step,start,axis='both',balconies=False):
        for part in spec['parts']:
            wall=part['vertices'][:part['rings'][0]]
            for a,b in zip(wall,wall[1:]+wall[:1]):
                dx,dy=b[0]-a[0],b[1]-a[1]
                length=math.hypot(dx,dy)
                if length<4 or (axis=='south' and dx/length<.76):
                    continue
                tx,ty=dx/length,dy/length
                nx,ny=ty,-tx
                angle=math.atan2(dy,dx)
                bays=max(1,round(length/(7 if balconies else 3.5)))
                for j in range(bays):
                    x,y=a[0]+dx*(j+.5)/bays,a[1]+dy*(j+.5)/bays
                    width=length/bays
                    for row in range(rows):
                        z=start+row*step
                        self.box(x+nx*.06,y+ny*.06,z,width*.65,.15,step*.54,'window_dark',angle)
                        for factor in (-.26,0,.26):
                            self.box(x+nx*.16+factor*width*tx,y+ny*.16+factor*width*ty,z,.08,.082,
                                     step*.54,'cream',angle)
                        if balconies:
                            self.box(x+nx*.54,y+ny*.54,z-step*.28,width*.92,1.18,.19,'stone',angle)
                            self.box(x+nx*1.13,y+ny*1.13,z-step*.15,width*.87,.17,.56,'orange',angle)

    def tile_roof(self,x,y,z,width,depth,rise):
        self.roof(x,y,z,width,depth,rise)
        for sign in (-1,1):
            n=max(10,int(width/.65))
            for i in range(n):
                t=(i+.5)/n-.5
                x0=x+width*t
                self.beam((x0,y+sign*depth*.499,z+.035),(x+width*t*.976,y+sign*depth*.412,z+.26),.042,'ridge',5)
        self.box(x,y,z-.095,width*.988,depth*.988,.17,'brick_deep')

    def arch_band(self,x,y,z,w,depth,rise,strip,style):
        arch=[(x+w*(i/24-.5),z+rise*math.sin(math.pi*i/24)) for i in range(25)]
        for a,b in zip(arch,arch[1:]):
            poly=[(a[0],y-depth/2,a[1]),(b[0],y-depth/2,b[1]),(b[0],y-depth/2,b[1]+strip),
                  (a[0],y-depth/2,a[1]+strip)]
            self.shape([*poly,*[(p[0],p[1]+depth,p[2]) for p in poly]],
                       [(0,1,2,3),(7,6,5,4),(4,5,1,0),(5,6,2,1),(6,7,3,2),(7,4,0,3)],style)

    def sign(self,caption,x,y,z,height,style):
        font_file=Path(r'C:\Windows\Fonts\msyh.ttc')
        assert font_file.exists()
        curve=bpy.data.curves.new('校名牌匾文字','FONT')
        curve.font=bpy.data.fonts.load(str(font_file),check_existing=True)
        curve.body=caption
        curve.align_x='CENTER'
        curve.align_y='CENTER'
        curve.space_character=1.32
        curve.size=height
        curve.extrude=.012
        obj=bpy.data.objects.new(curve.name,curve)
        bpy.context.scene.collection.objects.link(obj)
        obj.update_tag()
        evaluated=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh=evaluated.to_mesh()
        self.shape([(x+p.co.x,y-p.co.z,z+p.co.y) for p in mesh.vertices],
                   [tuple(face.vertices) for face in mesh.polygons],style)
        evaluated.to_mesh_clear()
        bpy.data.objects.remove(obj,do_unlink=True)
        bpy.data.curves.remove(curve)


def history(s):
    return revised.history(Building(),s)


def admin(s, phase7=False):
    m=Building()
    w,d,h=s['width'],s['depth'],s['height']
    m.outline(s,0 if phase7 else -4,10,'brick_red')
    front=-d/2
    m.box(0,d*.10,16.6,w*.57,d*.66,28.8,'brick_red')
    if phase7:
        revised.tile(m,0,d*.10,h-5.55,w*.64,d*.75,5.16)
    else:
        m.tile_roof(0,d*.10,h-5.55,w*.64,d*.75,5.45)
    glass_y=-d*.233-.08
    m.box(0,glass_y,20,w*.19,.16,21,'window_dark')
    m.facade(0,glass_y-.12,w*.18,9,2.55,9.4,6)
    m.box(0,glass_y-.28,28.2,w*.56,.9,.65,'chalk')
    for sign in (-1,1):
        x=w*.176*sign
        m.facade(x,glass_y-.12,w*.18,7,2.72,9.6,7,False)
        for i in range(4):
            m.box(x+w*.15*(i/3-.5),glass_y-.22,17,.58,.52,17.5,'cream')
        wx=w*.385*sign
        m.box(wx,d*.045,12,w*.19,d*.56,19,'brick_red')
        m.facade(wx,d*.045-d*.28-.09,w*.173,6,2.65,5.9,5,False)
        m.tile_roof(wx,d*.045,21.5,w*.22,d*.63,2.2)
        m.box(w*.425*sign,front+5.3,5,w*.155,d*.25,10,'brick_red')
        m.tile_roof(w*.425*sign,front+5.3,10,w*.177,d*.29,2.9)
        m.box(w*.425*sign,front+5.3-d*.125-.08,5.6,w*.105,.23,4.6,'cream')
    if phase7:
        m.mapped_facades(s,3,2.45,2.1,axis='south')
    else:
        for sign in (-1,1):
            m.facade(w*.245*sign,front-.075,w*.23,3,2.45,2.1,6,False)
    m.steps(0,front-10,1.47,w*.58,8,10)
    m.box(0,front+.2,3.7,w*.245,7,5.9,'brick_red')
    m.tile_roof(0,front-.8,7.5,w*.283,9,2.55)
    for i in range(5):
        m.box(w*.212*(i/4-.5),front-4.5,3.7,.91,.95,5.6,'brick_red')
    m.box(0,front-4.54,6.4,w*.256,.42,.54,'cream')
    for i in (-1,0,1):
        m.box(i*w*.07,front-3.46,3.2,w*.044,.24,4.6,'window_dark')
    if phase7:
        m.box(0,front-4.21,6.0,w*.24,.27,1.05,'brick_deep')
        for bay in (-1,0,1):
            bx=bay*w*.071
            m.box(bx,front-3.61,4.98,w*.044,.18,.69,'glazing')
            for divider in (-1,0,1):
                m.box(bx+divider*w*.014,front-3.64,2.89,.079,.084,3.7,'steel')
            for z in (1.11,3.07,4.76):
                m.box(bx,front-3.67,z,w*.044,.09,.079,'steel')
        for xm in (-.295,.295):
            x=w*xm
            m.box(x,front-6.56,1.21,1.36,4.81,.65,'stone')
            m.box(x,front-6.56,1.62,1.42,4.85,.16,'chalk')
        # The glazed upper gallery and its narrow mullions are visible in the frontal photo.
        band_y=d*.10-d*.33-.08
        m.box(0,band_y,29.15,w*.405,.16,2.30,'glazing')
        for i in range(29):
            m.box(w*.392*(i/28-.5),band_y-.11,29.15,.077,.094,2.28,'chalk')
        m.box(0,band_y-.13,28.13,w*.412,.34,.19,'chalk')
    return m


def museum(s):
    m=Building()
    w,d,h=s['width'],s['depth'],s['height']
    front=-d/2
    m.outline(s,-2,h-.7,'brick')
    m.box(0,-d*.09,h-.45,w*.99,d*.65,.6,'brick_deep')
    m.box(0,front-.06,h-.75,w*.99,.42,.30,'cream')
    m.box(0,front-.95,6.2,w*.29,2.8,11.8,'brick')
    m.mapped_facades(s,3,3.34,2.7,axis='south')
    for x in (-.14,-.052,.052,.14):
        m.box(w*x,front-2.1,7.7,w*.034,.66,h*.91,'brick_deep')
    for z in (4.45,8.0,11.32):
        m.box(0,front-2.17,z,w*.298,.84,.22,'chalk')
    m.facade(0,front-2.38,w*.235,2,3.5,6.08,5)
    m.pane(0,front-2.38,2.1,3.9,3.4,False)
    for x in (-.094,0,.094):
        m.box(w*x,front-2.16,12.43,w*.047,.18,.80,'ridge')
        m.box(w*x,front-2.265,12.43,w*.035,.044,.52,'orange')
    m.steps(0,front-11,1.5,w*.88,8,10)
    m.box(0,front-7.6,.83,w*.32,4.8,1.65,'chalk')
    m.box(0,front-8.8,2.18,2.2,1.7,1.15,'stone')
    m.profile(0,front-8.8,[(2.77,.38),(3.05,.47),(3.48,.35),(3.82,.19)],'chalk',12)
    m.profile(0,front-8.82,[(3.77,.16),(3.98,.20),(4.23,.17),(4.26,.03)],'chalk',12)
    return m


def teaching(s):
    m=Building()
    w,d,h=s['width'],s['depth'],s['height']
    m.outline(s,-2,h-1.3,'chalk')
    m.mapped_facades(s,4 if h<18 else 5,3.18,3.4,balconies=True)
    for side in (-.34,.02,.33):
        xy=s['parts'][0]['vertices'][:s['parts'][0]['rings'][0]]
        x=min(xy,key=lambda p: abs(p[0]-side*w))
        m.profile(x[0]*.91,x[1]*.70,[(h-1.55,3.8),(h+.95,3.8),(h+.95,3.6),(h-1.0,3.6)],'black')
    return m


def podium(s):
    m=Building()
    r=min(s['width'],s['depth'])*.44
    m.outline(s,-1.80,1.1,'stone')
    m.outline(s,8.15,8.95,'chalk')
    m.profile(0,0,[(.70,r),(8.2,r)],'window_dark',48)
    for i in range(44):
        theta=math.tau*i/44
        cs,sn=math.cos(theta),math.sin(theta)
        m.box(r*cs,r*sn,4.56,.12,.19,7.14,'steel',theta+math.pi/2)
    for z in (1.18,3.27,5.27,7.15):
        m.profile(0,0,[(z-.065,r+.11),(z+.065,r+.11),(z+.065,r-.07),(z-.065,r-.07)],'black',48)
    return m


def hall(s):
    m=Building()
    r=min(s['width'],s['depth'])*.47
    m.outline(s,-1.8,.7,'stone')
    m.profile(0,0,[(.6,r),(.98,r),(1,r*.86),(5.03,r*.86)],'chalk',52)
    m.profile(0,0,[(5,r*.83),(6.7,r*.83)],'glazing',52)
    m.profile(0,0,[(6.62,r*.91),(6.92,r*.92),(7.28,r*.85),(8.0,r*.69),(8.60,r*.43),(8.88,r*.18),
                   (8.96,r*.15),(8.96,.10)],'aged_zinc',52)
    m.profile(0,0,[(8.87,r*.125),(9.13,r*.12),(9.23,r*.10),(9.18,.04)],'chalk',24)
    for i in range(26):
        t=i*math.tau/26
        a,b=math.cos(t),math.sin(t)
        m.box(a*r*.843,b*r*.843,5.84,r*.16,.25,.115,'chalk',t+math.pi/2)
        m.box(a*r*.846,b*r*.846,5.84,.13,.21,1.61,'chalk',t+math.pi/2)
        m.box(a*r*.868,b*r*.868,3.12,r*.139,.24,2.95,'glazing',t+math.pi/2)
    for i in range(14):
        t=i*math.tau/14
        a,b=math.cos(t),math.sin(t)
        m.profile(a*r*.96,b*r*.96,[(.92,.34),(1.20,.34),(1.24,.23),(4.55,.23),(4.61,.34)],'chalk',10)
        previous=None
        for j in range(13):
            t2=t+math.tau/14*j/12
            current=(r*.96*math.cos(t2),r*.96*math.sin(t2),4.48+1.08*math.sin(math.pi*j/12))
            if previous:
                m.beam(previous,current,.19,'aged_zinc',7)
            previous=current
        prev=(r*.98*a,r*.98*b,1.84)
        nxt=(r*.98*math.cos(t+math.tau/14),r*.98*math.sin(t+math.tau/14),1.84)
        m.beam(prev,nxt,.055,'steel',7)
    m.steps(0,-r-2.4,1.04,r*.66,2.8,8)
    return m


def gate(s):
    m=Building()
    w=s['width']
    spacing=[-.47,-.327,-.125,.125,.327,.47]
    tops=[4.65,5.70,6.43,6.43,5.70,4.65]
    for x,z in zip(spacing,tops,strict=True):
        x*=w
        m.box(x,0,.37,1.15,1.29,.74,'stone_shadow')
        m.box(x,0,z/2,.79,.91,z,'stone')
        m.box(x,0,z-.14,.99,1.10,.28,'chalk')
        m.profile(x,0,[(z,.32),(z+.12,.36),(z+.37,.27),(z+.57,.12),(z+.66,.035)],'chalk',14)
    for i,(a,b) in enumerate(zip(spacing,spacing[1:])):
        x=(a+b)*w*.5
        span=(b-a)*w
        z=min(tops[i:i+2])-.7
        m.box(x,0,z,span,.80,.51,'stone_shadow')
        m.box(x,-.07,z-.53,span,.75,.53,'stone')
        if i==2:
            m.box(x,-.49,z-.51,span*.91,.08,.46,'cream')
            m.sign('華南農業大學',x,-.55,z-.51,.34,'brass')
        else:
            for j in range(4):
                m.box(x+span*.75*(j/3-.5),0,z-.95,.20,.64,.41,'stone')
        m.arch_band(x,0,z-1.36,span,.5,.42,.18,'chalk')
        m.tile_roof(x,0,z+.22,span*1.11,1.52,.63)
    return m


def memorial(s):
    m=Building()
    w,h=s['width'],s['height']
    m.box(0,.25,.77,w,5.0,1.55,'stone')
    m.steps(0,-4.325,1.57,w*.72,2.55,9)
    for sign in (-1,1):
        m.box(sign*7.1,.6,2.48,5.55,1.37,2.0,'chalk')
        m.box(sign*4.35,.6,3.75,3.1,1.53,4.30,'chalk')
        m.box(sign*4.13,-.195,3.90,2.1,.15,2.45,'window_dark')
        for j in range(7):
            m.box(sign*4.13+(j-3)*.28,-.29,3.90,.07,.044,2.4,'cream')
        for j in range(7):
            m.box(sign*4.13,-.33,3.9+(j-3)*.31,2.12,.08,.066,'cream')
        m.box(sign*2.74,.52,4.53,.57,1.74,6.05,'chalk')
        m.profile(sign*2.74,.52,[(7.5,.23),(7.7,.29),(h,.065)],'chalk',12)
    m.arch_band(0,.6,4.01,5.1,1.58,1.43,1.43,'chalk')
    m.box(0,.60,7.19,5.3,1.61,.69,'chalk')
    for nx in (-1,0,1):
        m.box(nx*1.2,.6,7.60+(.19 if nx==0 else 0),1.02,.9,.32,'chalk')
    for i in range(13):
        m.box(w*.96*(i/12-.5),-1.9,1.90,.16,.18,.68,'chalk')
    m.box(0,-1.9,2.18,w*.99,.18,.14,'chalk')
    return m


def stand(s):
    m=Building()
    w,d,h=s['width'],s['depth'],s['height']
    m.outline(s,-2.0,1.0,'chalk')
    styles=['stand_green','stand_yellow','stand_red','stand_blue']
    for i in range(10):
        z,y=1.4+i*.44, d*.36-i*d*.073
        m.box(0,y,z-.23,w*.88,d*.085,.55,'chalk')
        for j,style in enumerate(styles):
            m.box(w*.215*(j-1.5),y,z+.11,w*.19,d*.06,.32,style)
    def height(x):
        return 2.25+(h-1)*max(0,1-(x/(w*.51))**2)
    roof_x=[w*(i/36-.5) for i in range(37)]
    roof=[]
    for x in roof_x:
        z=height(x)
        roof.extend([(x,d*.55,z),(x,d*.10,z-.36),(x,-d*.49,z-1.17)])
    m.shape(roof,[(i*3+j, i*3+j+1, (i+1)*3+j+1, (i+1)*3+j) for i in range(36) for j in range(2)],'cream')
    for j in range(0,len(roof_x)-1,2):
        a,b=roof_x[j:j+3:2]
        za,zb=height(a),height(b)
        for low in (0,.88):
            m.beam((a,d*.57,za-low),(b,d*.57,zb-low),.105,'steel',7)
        m.beam((a,d*.57,za-.88),(b,d*.57,zb),.069,'steel',6)
        m.beam((a,d*.57,za),(a,-d*.49,za-1.17),.087,'steel',7)
        if j%6==0:
            m.beam((a,-d*.46,max(.1,za-8)),(a,d*.07,za-.42),.13,'steel',8)
    for x in (-w*.491,w*.491):
        m.box(x,d*.55,.49,2.5,3.0,.98,'stone')
    return m


BUILDERS={'history':history,'admin':admin,'museum':museum,'teaching':teaching,'hall':hall,
          'track':stand,'south-gate':gate,'memorial':memorial,'teaching-annex':teaching,'teaching-podium':podium}


def reconstruct(s):
    key=s['key']
    if key in BUILDERS:
        return BUILDERS[key](s)
    model=Building()
    if key=='gym-terrace':
        return revised.gym_terrace(model,s)
    if key.startswith('gym-'):
        return revised.folded_hall(model,s)
    if key=='library':
        return revised.library(model,s)
    if key=='dairy':
        return revised.dairy(model,s)
    if key.startswith('dairy-dorm-'):
        return revised.gridded_walls(model,s,'dairy-dorm')
    return revised.qilin(model,s)


def blender_xyz(xyz):
    return Vector((xyz[0],-xyz[2],xyz[1]))


def field_mesh(model, rows):
    for row in rows:
        flat=row['positions']
        points=[blender_xyz(flat[i:i+3]) for i in range(0,len(flat),3)]
        faces=[]
        for i in range(0,len(row['indices']),3):
            a,b,c=row['indices'][i:i+3]
            if len({a,b,c})==3 and (points[b]-points[a]).cross(points[c]-points[a]).length>1e-7:
                faces.append((a,b,c))
        if faces:
            model.shape([tuple(point) for point in points],faces,row['style'])
    return model


def annotated_asset(s):
    if 'goals' in s:
        model=field_mesh(Building(),s['field_meshes'])
        lift=Vector((0,0,2.44))
        points=list(map(blender_xyz,s['goals']))
        for a,b in (points[:2],points[2:]):
            model.beam(a,a+lift,.075,'line')
            model.beam(b,b+lift,.075,'line')
            model.beam(a+lift,b+lift,.075,'line')
        return model
    key=s['key']
    model=southwest_gate_model() if key=='southwest-gate' else BUILDERS[key](s)
    return transform(model,s)


def export_annotated(manifest, selected, deliver, web, source, surroundings):
    report={}
    for key,s in manifest['models'].items():
        if not key.startswith('placed-') or selected and key not in selected:
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.preferences.filepaths.save_version=0
        scene=bpy.context.scene
        scene.unit_settings.system='METRIC'
        studio(scene)
        model=annotated_asset(s)
        obj=model.object(s['name'],{'building_id':s['id'],'registration':'campus ENU',
                                    'reference':'campus annotations and GIS' if 'key' in s else 'OSM track and pitch'})
        name=key+'.glb'
        path=deliver/'models'/name
        export(path,[obj])
        faces=reimport(path,s['id'])
        shutil.copy2(path,web/name)
        bounds=[(min(p[i] for p in model.vertices)+max(p[i] for p in model.vertices))*.5 for i in range(3)]
        for area in bpy.context.screen.areas:
            if area.type=='VIEW_3D':
                region=area.spaces.active.region_3d
                region.view_location=bounds
                region.view_distance=max(obj.dimensions)*1.6
        photos=[p for p in manifest['photos'] if p['building_id']==s['id']]
        for p in photos:
            scene.camera=camera_for(scene,p)
        bpy.ops.wm.save_as_mainfile(filepath=str(deliver/'models'/f'{key}.blend'),compress=True)
        if photos:
            site_context(source,surroundings,s,s['key']).object('所在校园场景 · GIS 地形与轮廓',{})
        for p in photos:
            scene.camera=bpy.data.objects[p['id']+' '+p['title']]
            scene.render.resolution_x=1060
            scene.render.resolution_y=round(1060/p['aspect'])
            scene.render.filepath=str(deliver/'photos/blender'/f"{p['id']}.png")
            bpy.ops.render.render(write_still=True)
        report[key]={'id':s['id'],'mesh_faces':len(model.faces),'reimport_faces':faces,'asset':name,
                     'asset_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
        print('MARKED_SITE',key,faces,flush=True)
    return report


def transform(model,s):
    turn=math.radians(s['turn'])
    c,q=math.cos(turn),math.sin(turn)
    e,n,z=blender_xyz(s['origin'])
    model.vertices=[(x*c+y*q+e,-x*q+y*c+n,t+z) for x,y,t in model.vertices]
    return model


def camera_for(scene,p):
    camera_data=bpy.data.cameras.new(p['id']+' '+p['title'])
    camera=bpy.data.objects.new(camera_data.name,camera_data)
    scene.collection.objects.link(camera)
    camera.location=blender_xyz(p['blender_eye'])
    target=blender_xyz(p['blender_target'])
    camera.rotation_euler=(target-camera.location).to_track_quat('-Z','Y').to_euler()
    camera_data.sensor_fit='VERTICAL'
    camera_data.lens=camera_data.sensor_height/(2*math.tan(math.radians(p['fov']/2)))
    camera_data.clip_start=.1
    camera_data.clip_end=7000
    return camera


def studio(scene):
    scene.render.engine='BLENDER_WORKBENCH'
    shade=scene.display.shading
    shade.light='STUDIO'
    shade.color_type='MATERIAL'
    shade.show_shadows=True
    shade.show_cavity=True
    shade.cavity_type='BOTH'
    shade.background_type='WORLD'
    scene.world=bpy.data.worlds.new('SCAU')
    scene.world.color=(.29,.38,.42)
    scene.view_settings.view_transform='Standard'
    scene.render.image_settings.file_format='PNG'
    scene.render.resolution_percentage=100


def export(path,objects):
    bpy.ops.object.select_all(action='DESELECT')
    for obj in objects:
        obj.select_set(True)
    assert bpy.ops.export_scene.gltf(filepath=str(path),export_format='GLB',export_yup=True,export_extras=True,
                                    use_selection=True)=={'FINISHED'}


def reimport(path,expect):
    prior=set(bpy.context.scene.objects)
    assert bpy.ops.import_scene.gltf(filepath=str(path))=={'FINISHED'}
    added=set(bpy.context.scene.objects)-prior
    mesh=[obj for obj in added if obj.type=='MESH']
    assert len(mesh)==1 and mesh[0].get('building_id')==expect
    assert not mesh[0].data.validate() and len(mesh[0].data.polygons)>25
    faces=len(mesh[0].data.polygons)
    for obj in added:
        bpy.data.objects.remove(obj,do_unlink=True)
    return faces


def site_context(source,footprints,s,key):
    m=Building()
    ox,oy,oz=blender_xyz(s['origin'])
    radius=1400 if key=='admin' else 325
    shift=source['offset']
    styles={'ground':'context_lawn','context_ground':'context_grass','green':'context_canopy','water':'context_water',
            'public':'context_stone','sports':'context_grass','roads':'context_grey','context_roads':'context_grey',
            'paths':'context_stone','context_paths':'context_stone'}
    for layer,style in styles.items():
        mesh=source['layers'].get(layer)
        if not mesh:
            continue
        row=mesh['positions']
        refs=mesh['indices']
        old,new,faces={},[],[]
        for i in range(0,len(refs),3):
            ids=refs[i:i+3]
            if len(set(ids))!=3:
                continue
            if not any(abs(row[j*3]+shift[0]-ox)<radius and abs(-row[j*3+2]-shift[2]-oy)<radius for j in ids):
                continue
            tri=[]
            for j in ids:
                if j not in old:
                    old[j]=len(new)
                    new.append((row[3*j]+shift[0],-row[3*j+2]-shift[2],row[3*j+1]+shift[1]))
                tri.append(old[j])
            a,b,c=[Vector(new[j]) for j in tri]
            if (b-a).cross(c-a).length>1e-7:
                faces.append(tri)
        if faces:
            m.shape(new,faces,style)
    for footprint in footprints:
        for plan in footprint['plans']:
            x,y,z=plan[0][0],-plan[0][2],plan[0][1]
            if abs(x-ox)<radius and abs(y-oy)<radius:
                m.prism([(p[0],-p[2]) for p in plan],z-7,z+footprint['height'],'context_footprint')
    for i,item in enumerate(source['trees']):
        p=item['position']
        x,y,z=p[0]+shift[0],-p[2]-shift[2],p[1]+shift[1]
        if abs(x-ox)<radius and abs(y-oy)<radius:
            m.tree(x,y,z,item['height'],i%3==0,item.get('species'))
    return m


def main():
    specs,deliver,web=(Path(path).resolve() for path in sys.argv[sys.argv.index('--')+1:sys.argv.index('--')+4])
    subset=set(sys.argv[sys.argv.index('--')+4:])
    report_path=deliver/'blender-validation.json'
    evidence=deliver/'photos/blender'
    models=deliver/'models'
    for d in (evidence,models,web):
        d.mkdir(exist_ok=True,parents=True)
    manifest=json.loads(specs.read_text(encoding='utf8'))
    surroundings=json.loads((specs.parent/'render-context.json').read_text(encoding='utf8'))
    source=json.loads((web.parent/'photo-campus.json').read_text(encoding='utf8'))
    checks=json.loads(report_path.read_text(encoding='utf8')) if subset and report_path.exists() else {}
    assert bpy.app.version[:3]==(5,3,0)
    added=export_annotated(manifest,subset,deliver,web,source,surroundings)
    if added:
        site_report=deliver/'site-update-blender-validation.json'
        if subset and site_report.exists():
            previous=json.loads(site_report.read_text(encoding='utf8'))
            added={**previous,**added}
        site_report.write_text(json.dumps(added,ensure_ascii=False,indent=2),encoding='utf8')
    for key,s in manifest['models'].items():
        if key.startswith('placed-'):
            continue
        if subset and key not in subset:
            continue
        photos=[p for p in manifest['photos'] if p['key']==key]
        related=photos or [p for p in manifest['photos'] if p['key']=='teaching' and key.startswith('teaching-')]
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.preferences.filepaths.save_version=0
        scene=bpy.context.scene
        scene.unit_settings.system='METRIC'
        studio(scene)
        model=transform(reconstruct(s),s)
        obj=model.object(s['name'],{'building_id':s['id'],'reference_tier':'P0','height_m':s['height'],
                                    'registration':'local-only' if s['id'].startswith('reference:') else 'campus ENU',
                                    'reference_photos':','.join(p['id'] for p in related)})
        path=models/f'photo-{key}.glb'
        export(path,[obj])
        stats=dict(mesh_faces=len(model.faces), reimport_faces=reimport(path,s['id']),reference_photos=[p['id'] for p in related])
        shutil.copy2(path,web/path.name)
        if key=='track':
            surface=field_mesh(Building(),s['field_meshes'])
            field=surface.object('东区操场 · 真实跑道与球场平面',{'building_id':'landscape:osm:way:865195424',
                                 'source_id':'osm:way:865195424','marking_scale':'photo reconstruction estimated'})
            field_path=models/'photo-track-field.glb'
            export(field_path,[field])
            stats['field_faces']=reimport(field_path,field['building_id'])
            shutil.copy2(field_path,web/field_path.name)
        if key in ('south-gate','memorial'):
            context=Building()
            context.box(0,-10,-.10,95,85,.18,'asphalt' if key=='south-gate' else 'lake')
            if key=='memorial':
                context.box(0,7,-.17,85,18,.30,'hedge')
                context.box(0,-3.05,-.03,36,1.0,.25,'stone')
                for j in range(22):
                    context.tree((j-10.5)*3.5,7.5+2.4*(j%3),0,8+2.4*(j%4),j%3==0)
            else:
                for j in range(6):
                    for sign in (-1,1):
                        context.profile(sign*(5+j*.94),-2.6-j*2.2,[(.02,.55),(.18,.50),(.53,.75),(.71,.86)],'stone',12)
                for j in range(7):
                    for sign in (-1,1):
                        context.tree(sign*(11+j*.92),.5+j*2.27,0,6.4+j%3*1.2,j%3==0)
            context_obj=context.object('参照构图 · 地面与近景示意',{'context':'local P0 only'})
            export(path,[obj,context_obj])
            shutil.copy2(path,web/path.name)
            stats['context_export']=True
        for p in related:
            cam=camera_for(scene,p)
            if not scene.camera:
                scene.camera=cam
        for area in bpy.context.screen.areas:
            if area.type=='VIEW_3D':
                region=area.spaces.active.region_3d
                region.view_location=obj.dimensions*.04 + blender_xyz(s['origin'])
                region.view_distance=max(s['width'],s['depth'])*1.3
        bpy.ops.wm.save_as_mainfile(filepath=str(models/f'photo-{key}.blend'),compress=True)
        if photos and not s['id'].startswith('reference:'):
            site_context(source,surroundings,s,key).object('已映射地形与邻近轮廓 · 构图背景',{})
        if key=='teaching':
            for name in ('teaching-annex','teaching-podium'):
                peer=manifest['models'][name]
                transform(BUILDERS[name](peer),peer).object(peer['name'],{})
        for p in photos:
            scene.camera=bpy.data.objects[p['id']+' '+p['title']]
            scene.render.resolution_x=1060
            scene.render.resolution_y=round(1060/p['aspect'])
            scene.render.filepath=str(evidence/f"{p['id']}.png")
            bpy.ops.render.render(write_still=True)
        checks[key]=stats
        report_path.write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf8')
        print('PHOTO_MODEL',key,stats,flush=True)


if __name__=='__main__':
    main()
