"""Exterior reconstructions from the December browser photo annotations."""
import math


COLORS = dict(history_brick=(.49,.247,.148), history_dark=(.32,.126,.066), tile_body=(.16,.26,.126),
              tile_light=(.26,.36,.18), tile_high=(.35,.43,.22), plaster=(.69,.57,.33),
              brick_neighbor=(.51,.264,.166), grey_roof=(.42,.424,.39), glass_blue=(.098,.216,.239),
              gym_white=(.81,.815,.76), gym_silver=(.57,.58,.54), gym_mid=(.65,.62,.53),
              gym_sand=(.73,.68,.56), gym_dark=(.40,.402,.36), stair_lip=(.86,.68,.33),
              garden_wall=(.33,.117,.081), teal_umbrella=(.07,.33,.32), blue_panel=(.10,.19,.29))


def mix(a,b,t):
    return tuple(x+(y-x)*t for x,y in zip(a,b,strict=True))


def tile(m,x,y,z,width,depth,rise,*,turn=0,gable=False,round_ridge=False):
    """Four curved roof faces with continuous ridge, raised hips and full-length tile ribs."""
    a,b=width/2,depth/2
    ridge=a*(.90 if gable else .53)
    corners=[(-a,-b,.22),(a,-b,.22),(a,b,.22),(-a,b,.22)]
    peaks=[(-ridge,0,rise),(ridge,0,rise),(ridge,0,rise),(-ridge,0,rise)]
    c,s=math.cos(turn),math.sin(turn)
    def world(p):
        u,v,h=p
        return (x+u*c-v*s,y+u*s+v*c,z+h)
    def at(side,u,v):
        end=(side+1)%4
        q=mix(corners[side],corners[end],u)
        r=mix(peaks[side],peaks[end],u)
        if gable and side%2:
            r=(r[0],q[1]*.49,rise*.43)
        k=mix(q,r,v)
        curve=(.53*v+.47*v*v) if not round_ridge else math.sin(v*math.pi/2)*.34+v*.66
        return world((k[0],k[1],r[2]*curve+(.04+.27*abs(2*u-1)**5)*(1-v)**4))
    for side in range(4):
        steps=10
        pts=[at(side,u,j/steps) for j in range(steps+1) for u in (0,.25,.5,.75,1)]
        faces=[]
        for j in range(steps):
            for i in range(4):
                k=j*5+i
                faces.append((k,k+1,k+6,k+5) if j<steps-1 or gable or side%2==0 else (k,k+1,k+5))
        m.shape(pts,faces,'tile_body')
        for i in range(max(5,round((width if side%2==0 else depth)/.57))):
            count=max(5,round((width if side%2==0 else depth)/.57))
            track=[at(side,(i+.5)/count,j/6) for j in range(7)]
            for p,q in zip(track,track[1:]):
                m.beam(p,q,.048,'tile_light' if i%4 else 'tile_high',5)
        hip=[at(side,0,k/8) for k in range(9)]
        for p,q in zip(hip,hip[1:]):
            m.beam(p,q,.126,'tile_light',7)
        if gable and side%2:
            sign=1 if side==1 else -1
            for q in (-1,1):
                m.shape([world((sign*ridge,0,rise)),world((sign*ridge,q*b*.49,rise*.43)),
                         world((sign*ridge,q*b*.49,rise*.43-.34))],[(0,1,2) if sign*q>0 else (0,2,1)],'tile_light')
            for f in (-1,1):
                m.beam(world((sign*ridge,0,rise)),world((sign*ridge,f*b*.49,rise*.43)),.15,'tile_light',6)
            tri=[world((sign*ridge,-b*.49,rise*.43)),world((sign*ridge,b*.49,rise*.43)),world((sign*ridge,0,rise))]
            m.shape(tri,[(0,1,2) if sign>0 else (2,1,0)],'plaster')
    m.beam(world((-ridge,0,rise)),world((ridge,0,rise)),.15,'tile_light',8)
    for sign in (-1,1):
        m.beam(world((sign*(ridge-.95),0,rise)),world((sign*(ridge+.22),0,rise+.36)),.12,'tile_light',7)


def history(m,s):
    m.outline(s,-2.2,.78,'stone')
    m.outline(s,.78,9.72,'history_brick')
    m.outline(s,9.63,9.87,'history_dark')
    tile(m,0,11.2,10.70,58.8,20.2,5.42)
    m.box(0,11.2,10.15,53.0,16.5,1.15,'history_brick')
    for side in (-1,1):
        x=side*36.0
        tile(m,x,-.33,9.78,41.7,24.2,4.07,turn=math.pi/2,gable=True)
        # Front gable pilasters and tall metal-grid windows.
        for i in range(4):
            px=x+(i-1.5)*5.0
            if i < 3:
                m.box(px+2.5,-19.0,4.99,.62,.63,8.35,'history_dark')
            for z in (2.48,5.66,8.35):
                m.pane(px,-19.69,z,2.54,1.60)
    for row,z in enumerate((2.65,5.64,8.95)):
        for bay in range(11):
            if row==0 and bay==5:
                continue
            m.pane((bay-5)*4.65, -3.33,z,2.66,1.8 if row==2 else 2.03)
    for side in (-1,1):
        x=side*20.4
        m.box(x,-3.88,5.05,9.4,1.84,.34,'plaster')
        for i in range(9):
            m.box(x+(i-4)*1.06,-4.67,5.45,.22,.18,.72,'plaster')
        m.box(x,-4.67,5.82,9.55,.26,.20,'plaster')
    m.box(0,-7.04,.42,29.5,7.74,1.85,'stone')
    m.steps(0,-15.4,1.35,24.8,4.55,11)
    for x in (-14.2,-9.46,-4.72,4.72,9.46,14.2):
        m.profile(x,-10.27,[(1.12,.37),(1.32,.40),(1.49,.31),(6.27,.25),(6.49,.35)],'brick_red',12)
    m.box(0,-10.25,6.65,30.4,.62,.83,'chalk')
    for x in (-14.1,-9.4,-4.7,0,4.7,9.4,14.1):
        m.box(x,-10.58,6.38,.78,.20,.39,'plaster')
    tile(m,0,-7.55,7.0,33.8,10.60,2.82,round_ridge=True)
    m.box(0,-3.48,2.83,3.54,.21,3.42,'window_dark')
    m.box(0,-3.62,4.89,4.13,.24,.78,'chalk')
    m.sign('华南农学院',0,-3.76,4.90,.46,'window_dark')
    return m


def folded_hall(m,s):
    role=s['key']
    h=s['height']
    base=5.6 if role=='gym-competition' else 4.2
    # Lower glass volume follows the mapped outline, as does the upper structure.
    m.outline(s,-2.1,.38,'gym_silver')
    m.outline(s,.38,base,'glass_blue')
    m.outline(s,base,h-.22,'gym_silver')
    m.outline(s,h-.22,h,'gym_white')
    for part in s['parts']:
        ring=part['vertices'][:part['rings'][0]]
        for a,b in zip(ring,ring[1:]+ring[:1]):
            length=math.dist(a,b)
            if length<2.6:
                continue
            tx,ty=((b[i]-a[i])/length for i in range(2))
            nx,ny=ty,-tx
            theta=math.atan2(ty,tx)
            count=max(1,round(length/4.6))
            step=length/count
            top=h-.21
            for j in range(count):
                def p(t,n,z):
                    u=(j+t)*step
                    return (a[0]+tx*u+nx*n,a[1]+ty*u+ny*n,z)
                levels=[base+.1,base+(top-base)*.24,base+(top-base)*.61,top-.48,top]
                for k,(low,high) in enumerate(zip(levels,levels[1:])):
                    crease=min(.79,step*.19)
                    bend=.55 if k in (0,2) else -.50
                    pts=[p(0,.12,low),p(.5,crease,low+bend if k else low),p(1,.12,low),
                         p(0,.12,high),p(.5,crease,high-bend if k<3 else high),p(1,.12,high)]
                    m.shape(pts,[(0,1,4,3)],('gym_sand','gym_white','gym_mid','gym_white')[k])
                    m.shape(pts,[(1,2,5,4)],('gym_mid','gym_silver','gym_sand','gym_silver')[k])
                M=p(0,.16,(top+base)/2)
                m.box(*M,.09,.12,top-base,'gym_dark',theta)
                for t in (0,.33,.67):
                    M=p(t,.09,base*.51)
                    m.box(*M,.105,.16,base-.46,'gym_dark',theta)
            m.beam(p(-j,.14,base-.16),p(count-j,.14,base-.16),.16,'gym_white',5)
            m.beam(p(-j,.18,top),p(count-j,.18,top),.19,'gym_dark',5)
    if role=='gym-pool':
        for n in range(6):
            x=-28+9.0*n
            width=8.6
            y=-.8+2.18*n
            pts=[(x-width/2,y-15.8,h),(x+width/2,y-15.8,h),(x+width/2,y+13.0,h),
                 (x-width/2,y+13.0,h),(x-width/2,y-15.8,h+1.28),(x-width/2,y+13.0,h+1.28)]
            m.shape(pts,[(4,1,2,5),(0,1,4),(3,5,2),(0,4,5,3)],'gym_white')
            m.beam(pts[4],pts[5],.12,'gym_silver',6)
    return m


def gym_terrace(m,s):
    m.outline(s,-1.8,.15,'gym_dark')
    m.outline(s,5.03,5.64,'gym_white')
    for part in s['parts']:
        ring=part['vertices'][:part['rings'][0]]
        for a,b in zip(ring,ring[1:]+ring[:1]):
            length=math.dist(a,b)
            if length<3:
                continue
            m.beam((*a,6.66),(*b,6.66),.059,'gym_dark',6)
            m.beam((*a,5.89),(*b,5.89),.047,'gym_dark',6)
            for i in range(round(length/.40)):
                p=mix(a,b,i/max(1,round(length/.40)))
                m.beam((*p,5.61),(*p,6.65),.021,'gym_silver',5)
            if length>12:
                for i in range(1,round(length/9)):
                    p=mix(a,b,i/round(length/9))
                    m.beam((*p,.22),(*p,5.08),.28,'gym_white',8)
    for item in s['canopies']:
        canopy(m,*item)
    for x,y,z,w,d in s['stairs']:
        m.steps(x,y,z,w,d,19)
        for i in range(19):
            m.box(x,y+d*i/19-d/40,z*(i+1)/19+.022,w,.052,.045,'stair_lip')
        for side in (-1,1):
            m.box(x+side*(w/2+.44),y+d*.53,z*.3,.83,d,.65,'garden_wall')
    for x,y,z in s['bridge_piers']:
        for side in (-1,1):
            m.beam((x,y,z),(x+side*2.65,y,5.19),.49,'gym_silver',4)
    return m


def canopy(m,x,y,z,r,phase):
    hub=(x,y,z+5.7)
    m.beam((x,y,z),hub,.24,'gym_white',10)
    edge=[(x+r*math.cos(phase+i*math.tau/6),y+r*math.sin(phase+i*math.tau/6),
           z+6.97+.33*math.cos(phase+i*math.tau/3)) for i in range(6)]
    for i,a in enumerate(edge):
        b=edge[(i+1)%6]
        m.beam(a,b,.075,'gym_white',6)
        m.beam(hub,a,.104,'gym_white',6)
        if i%3==0:
            for k in range(10):
                u=(k+.5)/10
                m.beam(mix(hub,a,u),mix(hub,b,u),.046,'gym_white',5)
        else:
            m.shape([hub,a,b],[(0,1,2)],'gym_white' if i%2 else 'gym_sand')


def dairy(m,s):
    m.outline(s,-1.4,.45,'stone')
    m.outline(s,.45,3.86,'history_brick')
    w,d=s['width'],s['depth']
    for side in (-1,1):
        tile(m,side*w*.386,0,4.05,w*.27,d*1.08,2.46)
    tile(m,0,0,4.27,w*.58,d*1.105,3.05)
    for side in (-1,1):
        for k in range(11):
            x=(k-5)*w/12
            y=side*(d*.48+.13)
            m.box(x,y,2.03,2.25,.25,2.32,'window_dark')
            for dx in (-.69,0,.69):
                m.box(x+dx,y+side*.19,2.03,.052,.075,2.31,'chalk')
            m.box(x,y+side*.21,2.61,2.23,.08,.064,'chalk')
    m.box(0,-d*.50-.32,2.52,2.8,.17,3.40,'window_dark')
    for row,(end,offset) in enumerate(((-1,6.8),(-1,11.0),(1,5.49))):
        y=end*(d/2+offset)
        m.box(0,y,-.25,w*(.76 if row<2 else .84),4.72,.60,'stone')
        for j in range(6 if row<2 else 5):
            x=(j-2.5)*6.2+row*1.35
            m.beam((x,y,.10),(x,y,2.48),.065,'window_dark',6)
            m.profile(x,y,[(2.10,1.58),(2.52,.24),(2.59,.025)],'teal_umbrella',8)
            m.profile(x,y,[(.74,.52),(.84,.52)],'window_dark',10)
        if row==1:
            for j in range(14):
                m.box((j-6.5)*2.7,y-2.08,.48,.16,.16,1.06,'chalk')
            m.box(0,y-2.08,.82,37,.14,.13,'chalk')
    return m


def gridded_walls(m,s,style):
    h=s['height']
    floors=s['floors']
    brick=style in ('dairy-dorm','library')
    m.outline(s,-1.8,.48,'stone')
    m.outline(s,.48,h-.25,'brick_neighbor' if brick else 'gym_white')
    m.outline(s,h-.26,h,'grey_roof')
    for part in s['parts']:
        offset=0
        for size in part['rings']:
            ring=part['vertices'][offset:offset+size]
            offset+=size
            for a,b in zip(ring,ring[1:]+ring[:1]):
                length=math.dist(a,b)
                if length<4.2:
                    continue
                theta=math.atan2(b[1]-a[1],b[0]-a[0]); nx,ny=math.sin(theta),-math.cos(theta)
                span=length/max(1,round(length/(5.7 if style in ('library','dining') else 3.9)))
                storey=(h-.9)/floors
                for i in range(round(length/span)):
                    x,y=mix(a,b,(i+.5)*span/length)
                    for j in range(floors):
                        bottom=.48+j*storey
                        m.box(x+nx*.095,y+ny*.095,bottom+storey*.52,span*(.78 if style!='dairy-dorm' else .46),.15,
                              storey*(.68 if style!='dairy-dorm' else .61),'glass_blue',theta)
                        if style in ('modern-dorm','library'):
                            m.box(x+nx*.30,y+ny*.30,bottom+storey*.24,span*.79,.60,.15,'chalk',theta)
                    if style in ('dairy-dorm','dining'):
                        lx,ly=mix(a,b,min(1,i*span/length))
                        m.box(lx+nx*.18,ly+ny*.18,h*.51,.19,.25,h*.95,'chalk',theta)
                for j in (range(1,floors) if style=='dairy-dorm' else ()):
                    x,y=mix(a,b,.5)
                    m.box(x+nx*.15,y+ny*.15,.48+j*storey,length,.26,.13,'chalk',theta)
                x,y=mix(a,b,.5)
                m.box(x,y,h+.11,length,.36,.51,'gym_white' if style!='dairy-dorm' else 'chalk',theta)
    return m


def library(m,s):
    # The published floor counts apply to the main library, the information wing and the rear block.
    for part in s['library_blocks']:
        gridded_walls(m,part,'library')
    x,y=s['front']
    m.steps(x,y-21.4,1.97,17.5,8.7,11)
    m.box(x,y-9.3,1.00,18.5,8.5,2.0,'stone')
    for j in range(12):
        m.box(x,y-7.45+j*.56,(2.00+j*.17)/2,19.7,.60,2.00+j*.17,'stone')
    m.box(x,y-.98,4.5,31.3,3.75,.32,'chalk')
    m.box(x,y-.37,7.45,32.7,.43,8.62,'glass_blue')
    for i in range(57):
        px=x+(i-28)*.585
        m.box(px,y-.63,7.56,.054,.079,8.5,'chalk')
    for i in range(16):
        m.box(x,y-.64,3.50+i*.533,32.9,.095,.050,'chalk')
    for i in range(7):
        m.box(x+(i-3)*5.44,y-.78,6.74,.66,.67,12.6,'brick_red')
    m.box(x,y-.55,12.38,35.6,1.66,.56,'gym_white')
    return m


def qilin(m,s):
    key=s['key']
    dining=key=='dining'
    fifth=key=='fifth'
    gridded_walls(m,s,'dining' if dining else 'modern-dorm')
    h=s['height']
    if dining or key=='qilin-adjacent':
        for part in s['parts']:
            ring=part['vertices'][:part['rings'][0]]
            for a,b in zip(ring,ring[1:]+ring[:1]):
                length=math.dist(a,b)
                if length<5:
                    continue
                nx,ny=(b[1]-a[1])/length,(a[0]-b[0])/length
                start=(a[0]+nx*1.3,a[1]+ny*1.3,h+.52)
                end=(b[0]+nx*1.3,b[1]+ny*1.3,h+.52)
                m.beam(start,end,.22,'gym_white',6)
                for j in range(max(1,round(length/9))):
                    px,py,_=mix(start,end,(j+.5)/max(1,round(length/9)))
                    m.beam((px,py,.75),(px,py,h+.55),.21,'gym_white',9)
        for x,y,dx,dy in s['roof_bays']:
            m.box(x,y,h+.54,dx,dy,.46,'grey_roof')
            m.box(x,y,h+.81,dx,.19,.22,'chalk')
        if dining:
            m.profile(1.,0.,[(h+.07,6.6),(h+.27,6.6),(h+1.31,5.86),(h+1.52,5.8)],'gym_silver',32)
            for ang in range(0,360,30):
                a=math.radians(ang)
                m.beam((5*math.cos(a),5*math.sin(a),h+1.5),(0,0,h+1.60),.072,'gym_white',6)
    if fifth:
        for x,y,_,_ in s['roof_bays'][::6]:
            m.box(x,y,h+.60,3.1,5.2,1.65,'gym_silver')
    if key.startswith('qilin-dorm-'):
        for x,y,w,d in s['roof_bays']:
            m.box(x,y,h+.68,w*.83,d*.74,.105,'blue_panel')
            for dx in (-w*.32,0,w*.32):
                m.box(x+dx,y,h+.74,.045,d*.73,.028,'gym_silver')
    return m
