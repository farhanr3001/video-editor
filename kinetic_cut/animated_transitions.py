"""Paired-image transition maps shared by Qt, D3D11 and CPU compatibility.

Maps are evaluated in canvas space after each clip's ordinary effect/transform
stack. They return two sampling coordinates and an incoming-image weight.
No wall-clock randomness: the same timestamp always gives the same picture.
"""
import math
from .finishing_effects import expr as E_
from .finishing_effects import (E,ref,node,sin,cos,floor,abs_,sqrt,minimum,maximum,
    clamp,mix,power,fract,choose,gt,smooth,hash_noise,emit)

CATEGORIES={
 'Distortion & Flow':['Wave Sweep','Liquid Ripple','Swirl Blend','Vortex Zoom','Fluid Melt','Prism Zoom','Lens Ripple','Heat Haze'],
 'Pieces & Particles':['Puzzle Assemble','Puzzle Scatter','Explosion','Shard Burst','Tile Flip','Domino Reveal','Pixel Dissolve','Mosaic Reveal'],
 'Geometric Reveals':['Circle Iris','Diamond Iris','Star Iris','Venetian Blinds','Chevron Sweep','Diagonal Sweep','Hexagon Reveal','Pinwheel'],
}
NAMES=tuple(n for group in CATEGORIES.values() for n in group)
# Extra transitions have their own shader modes (50 and up) in the viewer and in the native exporter. They are deliberately
# NOT in NAMES, because NAMES index modes 1-24. A new one needs scripts/build_transition_shaders.py and a native rebuild.
EXTRA_CATEGORIES={
 'Motion & Camera':['Elastic Push','Parallax Slide','Squeeze Slide','Stripe Slide','Barn Doors','Vertical Collapse','Card Flip','Page Peel','Spin Zoom','Zoom Punch','Camera Shake Cut'],
 'Cuts & Reveals':['Glitch Slice','Strobe Cut','Spiral Wipe','Checkerboard Zoom','Random Bars','Ink Bleed'],
}
EXTRA_NAMES=tuple(n for group in EXTRA_CATEGORIES.values() for n in group)
# The 25 original transitions, modes 25-49 in this order. Until 20 December 2026 they were hand-written three times
# (a QPainter version, a viewer shader and a native shader) as placeholders: Blur Dissolve had no blur, Pixelate no
# pixels, Whip Pan was a zoom through black, and Cross Dissolve dimmed in the middle. They are now maps like the rest,
# so one definition draws the viewer, the export and the compatibility picture.
CLASSIC_NAMES=('Cross Dissolve','Dip to Color / White Flash','Dip to Black','Blur Dissolve','Additive Dissolve','Smooth Dissolve',
 'Wipe Left','Wipe Right','Wipe Up','Wipe Down','Split Wipe','Clock Wipe','Push Left (Swipe)','Push Right (Swipe)',
 'Push Up (Swipe)','Push Down (Swipe)','Slide In','Slide Out','Zoom In (Whoosh)','Whip Pan Transition','Digital Glitch',
 'RGB Split Glitch','Film Roll','Lens Flare Flash','Pixelate')
# Transitions that uncover the next clip through a moving shape; see the note in graph().
LIT_REVEALS=('Wipe Left','Wipe Right','Wipe Up','Wipe Down','Split Wipe','Clock Wipe','Wave Sweep','Pixel Dissolve',
 'Circle Iris','Diamond Iris','Star Iris','Venetian Blinds','Chevron Sweep','Diagonal Sweep','Hexagon Reveal','Pinwheel',
 'Strobe Cut','Spiral Wipe','Checkerboard Zoom','Random Bars','Ink Bleed')
CLASSIC_MODE_BASE=25
ALL_NAMES=NAMES+EXTRA_NAMES            # the whole-frame transitions
MAPPED_NAMES=ALL_NAMES+CLASSIC_NAMES    # everything defined as a map in this module
EXTRA_MODE_BASE=50  # modes 1-24 are the paired transitions, 25-49 the original ones, 50 and up the extras
def mode_of(name):
    if name in CLASSIC_NAMES:return CLASSIC_MODE_BASE+CLASSIC_NAMES.index(name)
    return NAMES.index(name)+1 if name in NAMES else EXTRA_MODE_BASE+EXTRA_NAMES.index(name)
def _native_build():
    """(highest mode, shader generation) of the compiled exporter, from assets/native/gpu_export.modes."""
    try:
        from .icons import resource_path
        parts=resource_path('assets','native','gpu_export.modes').read_text().split()
        return int(parts[0]),int(parts[1]) if len(parts)>1 else 1
    except (OSError,ValueError,ImportError,IndexError):return EXTRA_MODE_BASE-1,1
def native_names():
    """Whole-frame transitions the compiled native exporter can render. The extras count only once gpu_export.dll has been
    rebuilt with their HLSL; scripts/build_gpu_export.ps1 records the highest supported mode in assets/native/gpu_export.modes."""
    limit=_native_build()[0]
    return NAMES+tuple(n for n in EXTRA_NAMES if mode_of(n)<=limit)
def classic_native_names():
    """The original transitions, once the exporter holds their generated shaders (generation 2; an older DLL has
    different shaders under the same mode numbers, so those exports take the compatibility route)."""
    return CLASSIC_NAMES if _native_build()[1]>=2 else ()
DESCRIPTIONS=dict(zip(NAMES,[
 'A flowing wave sweeps the next shot into view.',
 'Concentric water ripples bend both shots through the cut.',
 'A rotating optical swirl blends the outgoing and incoming scenes.',
 'Pull both shots into a spinning central vortex.',
 'The outgoing image melts into uneven, flowing columns.',
 'A prismatic zoom bends the scene towards the next shot.',
 'A travelling circular lens distorts the image around its reveal edge.',
 'Animated heat shimmer carries one shot into the next.',
 'The incoming video forms interlocking jigsaw pieces that fly together, rotate and connect.',
 'Interlocking pieces of the outgoing video fly apart to uncover the next scene.',
 'Image tiles fly outwards, rotate and shrink to reveal the next shot.',
 'Triangular image fragments burst apart around the chosen centre.',
 'Staggered tiles flip through their narrow edge into the next image.',
 'Rows of tiles turn over in a cascading domino wave.',
 'Deterministic scattered blocks reveal the incoming scene.',
 'Large mosaic cells resolve into the incoming image.',
 'A soft circular aperture opens onto the next shot.',
 'An adjustable diamond aperture opens from the chosen centre.',
 'A rotating star-shaped aperture reveals the incoming shot.',
 'Parallel slats open in a coordinated reveal.',
 'A chevron-shaped edge sweeps across the image.',
 'An angled soft edge sweeps into the next shot.',
 'Staggered hexagonal cells reveal the next image.',
 'Rotating radial blades sweep the next scene into view.',
]))
# key,label,min,max,default,step. The six uniform slots are stable on every backend.
BASE=[('amount','Amount',0,2,1,.05),('detail','Detail',2,32,8,1),('seed','Pattern seed',0,100,0,1),
      ('center_x','Centre X',0,1,.5,.01),('center_y','Centre Y',0,1,.5,.01),('angle','Angle (degrees)',-180,180,0,1)]
CONTROL_SLOTS=[(0,1),(0,1,3,4),(0,3,4),(0,3,4),(0,1,2),(0,3,4),(0,1,3,4),(0,1),
 (0,1,2),(0,1,2),(0,1,2,3,4,5),(0,1,2,3,4,5),(1,2),(1,),(1,2),(0,1),
 (0,3,4),(0,3,4,5),(0,1,3,4,5),(0,1,5),(0,4),(0,5),(1,2),(0,1,3,4,5)]
EXTRA_DESCRIPTIONS={
 'Elastic Push':'Both shots push across the frame with an elastic overshoot. Angle sets the direction.',
 'Parallax Slide':'The incoming shot slides over a slower moving outgoing shot for depth. Angle sets the direction.',
 'Squeeze Slide':'The outgoing shot squeezes sideways as the incoming shot is squeezed into view.',
 'Stripe Slide':'Horizontal stripes slide out in alternating directions to uncover the next shot.',
 'Barn Doors':'The shot splits along an axis and the halves slide apart. Angle sets the axis.',
 'Vertical Collapse':'The outgoing shot collapses to a line, then a dot, like an old TV switching off.',
 'Card Flip':'The outgoing shot turns edge-on like a card and the incoming shot turns face-on.',
 'Page Peel':'The outgoing shot peels away along a moving fold line. Angle sets the peel direction.',
 'Spin Zoom':'Both shots spin and zoom through the cut.',
 'Zoom Punch':'A fast punch-in on the outgoing shot lands on a zoomed incoming shot that settles.',
 'Camera Shake Cut':'A violent camera shake hides a hard cut.',
 'Glitch Slice':'Horizontal slices jitter sideways and swap to the next shot at random times.',
 'Strobe Cut':'Rapidly alternates between both shots before landing on the next one.',
 'Spiral Wipe':'A spiral edge wipes the next shot in from the centre.',
 'Checkerboard Zoom':'Checkerboard squares grow in two waves to reveal the next shot.',
 'Random Bars':'Random bars across an axis reveal the next shot. Angle sets the axis.',
 'Ink Bleed':'Organic ink-like blobs spread until the next shot fills the frame.'}
DESCRIPTIONS.update(EXTRA_DESCRIPTIONS)
EXTRA_SLOTS={'Elastic Push':(0,5),'Parallax Slide':(0,5),'Squeeze Slide':(),'Stripe Slide':(1,),'Barn Doors':(5,),'Vertical Collapse':(),'Card Flip':(),'Page Peel':(5,),
 'Spin Zoom':(0,3,4),'Zoom Punch':(0,3,4),'Camera Shake Cut':(0,1,2),'Glitch Slice':(0,1,2),'Strobe Cut':(1,),'Spiral Wipe':(1,3,4,5),'Checkerboard Zoom':(1,),
 'Random Bars':(1,2,5),'Ink Bleed':(0,1,2)}
EXTRA_LABELS={'Elastic Push':('Overshoot',''),'Parallax Slide':('Parallax',''),'Stripe Slide':('','Stripes'),'Spin Zoom':('Spin and zoom',''),'Zoom Punch':('Punch strength',''),
 'Camera Shake Cut':('Shake strength','Shake speed'),'Glitch Slice':('Glitch distance','Slices'),'Strobe Cut':('','Flashes'),'Spiral Wipe':('','Spiral tightness'),
 'Checkerboard Zoom':('','Squares'),'Random Bars':('','Bars'),'Ink Bleed':('Edge softness','Blob size')}

CONTROLS={name:[BASE[n] for n in slots] for name,slots in zip(NAMES,CONTROL_SLOTS)}
CONTROL_LABELS={
 'Wave Sweep':('Wave depth','Wave frequency'),'Liquid Ripple':('Ripple depth','Ripple frequency'),
 'Swirl Blend':('Twist',''),'Vortex Zoom':('Vortex strength',''),'Fluid Melt':('Melt depth','Flow columns'),
 'Prism Zoom':('Zoom strength',''),'Lens Ripple':('Lens strength','Ripple frequency'),'Heat Haze':('Shimmer depth','Shimmer frequency'),
 'Puzzle Assemble':('Piece travel','Piece density'),'Puzzle Scatter':('Piece travel','Piece density'),
 'Explosion':('Burst distance','Tile density'),'Shard Burst':('Burst distance','Shard density'),
 'Tile Flip':('','Tile density'),'Domino Reveal':('','Row density'),'Pixel Dissolve':('','Block density'),
 'Mosaic Reveal':('Pixelation','Cell density'),'Circle Iris':('Feather',''),'Diamond Iris':('Feather',''),
 'Star Iris':('Feather','Star points'),'Venetian Blinds':('Feather','Slats'),'Chevron Sweep':('Feather',''),
 'Diagonal Sweep':('Feather',''),'Hexagon Reveal':('','Cell density'),'Pinwheel':('Feather','Blade density'),
}
CONTROLS={name:[(key,CONTROL_LABELS[name][0 if key=='amount' else 1] if key in ('amount','detail') else label,lo,hi,default,step)
                for key,label,lo,hi,default,step in rows] for name,rows in CONTROLS.items()}

for _name,_slots in EXTRA_SLOTS.items():
 _labels=EXTRA_LABELS.get(_name,('',''))
 CONTROLS[_name]=[(key,(_labels[0 if key=='amount' else 1] if key in ('amount','detail') else label),lo,hi,default,step) for key,label,lo,hi,default,step in (BASE[n] for n in _slots)]

def values(properties):
 result=[]
 for key,_,lo,hi,default,_ in BASE:
  try:value=float((properties or {}).get(key,default))
  except (ValueError,TypeError,OverflowError):value=default
  result.append(min(hi,max(lo,value)) if math.isfinite(value) else default)
 result[1]=round(result[1]);result[2]=round(result[2])
 return result

def defaults(name):
 return dict(easing='Ease In-Out',**{r[0]:r[4] for r in BASE})

DIRECTIONS={'Left':(1,0),'Right':(-1,0),'Up':(0,1),'Down':(0,-1),'Horizontal':(1,0),'Vertical':(0,1)}
def _number(properties,key,default,lo,hi):
 try:value=float((properties or {}).get(key,default))
 except (ValueError,TypeError,OverflowError):value=default
 return min(hi,max(lo,value)) if math.isfinite(value) else default
def _colour(text,default):
 text=str(text or default).strip().lstrip('#')
 if len(text)==3:text=''.join(c*2 for c in text)
 try:return tuple(int(text[n:n+2],16)/255 for n in (0,2,4)) if len(text)>=6 else _colour(default,default)
 except ValueError:return _colour(default,default)
def classic_values(name,properties):
 """The six map parameters of an original transition, from the properties its panel has always shown.

 Slots: 0 strength, 1 count or softness, 2 seed, 3 and 4 direction, 5 an on/off option."""
 p=properties or {};n=lambda key,default,lo,hi:_number(p,key,default,lo,hi)
 dx,dy=DIRECTIONS.get(p.get('direction'),DIRECTIONS['Horizontal' if name=='Split Wipe' else 'Left'])
 for word,vector in (('Left',(1,0)),('Right',(-1,0)),('Up',(0,1)),('Down',(0,-1))):
  if name.startswith(('Wipe '+word,'Push '+word)):dx,dy=vector
 strength,count,option=1.,8.,0.
 if name=='Blur Dissolve':strength=n('blur_radius',24,0,200)/600
 elif 'Dip' in name:strength=n('intensity',1,0,3)
 elif 'Wipe' in name:count=n('feather',10 if name!='Clock Wipe' else 5,0,200)/800;strength=n('intensity',1,0,3)
 elif name.startswith('Push'):option=float(bool(p.get('motion_blur',True)))
 elif name=='Slide In':option=float(bool(p.get('shadow',True)))
 elif name=='Zoom In (Whoosh)':strength=n('zoom_scale',2.5,1,8);option=float(bool(p.get('motion_blur',True)))
 elif name=='Whip Pan Transition':strength=n('blur_strength',30,0,100)/100
 elif name=='Digital Glitch':strength=n('glitch_strength',.8,0,2);count=round(n('slice_count',8,2,32))
 elif name=='RGB Split Glitch':strength=n('offset_px',16,0,120)/600;option=float(bool(p.get('shake',True)))
 elif name=='Film Roll':count=round(n('rolls',1,1,4))
 elif name=='Lens Flare Flash':strength=n('intensity',1,0,3)
 elif name=='Pixelate':count=max(4.,640/n('max_pixel_size',32,2,160))
 return [strength,count,0.,float(dx),float(dy),option]
def colour_of(transition):
 """The flat colour a transition mixes or adds in: dip colour, flare colour, the film frame line, a slide's shadow."""
 name=transition.name;p=transition.properties or {}
 if name=='Dip to Color / White Flash':return _colour(p.get('color'),'#ffffff')
 if name=='Dip to Black':return _colour(p.get('color'),'#000000')
 if name=='Lens Flare Flash':return _colour(p.get('color') or p.get('flare_color'),'#fffaee')
 if name=='Film Roll':return (10/255,10/255,12/255)
 return (1.,1.,1.) if name in LIT_REVEALS else (0.,0.,0.)
def parameters(transition):
 return classic_values(transition.name,transition.properties) if transition.name in CLASSIC_NAMES else values(transition.properties)

def descriptor(transition):
 assert transition.name in MAPPED_NAMES
 return dict(mode=mode_of(transition.name),params=parameters(transition),colour=list(colour_of(transition)),
             easing=(transition.properties or {}).get('easing','Ease In-Out'))

U,V,T=ref('u'),ref('v'),ref('t')
P=[ref('p'+str(n)) for n in range(6)]
ASPECT=ref('aspect');PI=math.pi
def atan(y,x):return node('atan2',y,x)
def step(a,b):return choose(gt(b,a),1,0)
def rotate(x,y,a):return x*cos(a)-y*sin(a),x*sin(a)+y*cos(a)
def noise(x,y):return hash_noise(x,y,P[2])+.5
def reveal(threshold,feather=.025):return smooth(threshold-feather,threshold+feather,T*1.1-.05)

def inside(u,v):return step(0,u)*step(u,1)*step(0,v)*step(v,1)
def vnoise(x,y):
 ix=floor(x);iy=floor(y);fx=fract(x);fy=fract(y);sx=fx*fx*(3-2*fx);sy=fy*fy*(3-2*fy)
 return mix(mix(noise(ix,iy),noise(ix+1,iy),sx),mix(noise(ix,iy+1),noise(ix+1,iy+1),sx),sy)

def extra(name):
 amount,detail,seed,cx,cy,angle=P;turn=angle*PI/180;peak=sin(T*PI);dx=cos(turn);dy=sin(turn)
 x=(U-cx)*ASPECT;y=V-cy;r=sqrt(x*x+y*y+.00000001);a=atan(y,x)
 au,av,bu,bv,w=U,V,U,V,T
 if name=='Elastic Push':
  s=T+amount*.08*sin(T*PI*2)*(1-T);au=U+s*dx;av=V+s*dy;bu=au-dx;bv=av-dy;w=1-inside(au,av)
 elif name=='Parallax Slide':
  au=U+T*.3*amount*dx;av=V+T*.3*amount*dy;bu=U+(T-1)*dx;bv=V+(T-1)*dy;w=inside(bu,bv)
 elif name=='Squeeze Slide':
  edge=maximum(.001,1-T);au=U/edge;bu=(U-edge)/maximum(.001,T);w=step(edge,U)
 elif name=='Stripe Slide':
  band=floor(V*detail);sign=choose(gt(fract(band*.5),.25),1,-1);au=U+sign*T;w=1-inside(au,V)
 elif name=='Barn Doors':
  axis=(U-.5)*dx+(V-.5)*dy;side=choose(gt(axis,0),1,-1);au=U-side*T*.5*dx;av=V-side*T*.5*dy
  moved=(au-.5)*dx+(av-.5)*dy;w=1-step(0,axis*moved)*inside(au,av)
 elif name=='Vertical Collapse':
  s1=maximum(.003,1-clamp(T/.6));s2=maximum(.003,1-clamp((T-.6)/.4));au=.5+(U-.5)/s2;av=.5+(V-.5)/s1;w=1-inside(au,av)
 elif name=='Card Flip':
  scale=maximum(.02,abs_(cos(T*PI)));xs=.5+(U-.5)/scale;ins=inside(xs,V);first=gt(.5,T)
  au=choose(first,xs,U);bu=choose(first,U,xs);w=choose(first,1-ins,ins)
 elif name=='Page Peel':
  extent=.5*(abs_(dx)+abs_(dy));fold=extent-T*2*extent;c=(U-.5)*dx+(V-.5)*dy;past=gt(c,fold);dist=c-fold
  su=U-2*dist*dx;sv=V-2*dist*dy;au=choose(past,su,U);av=choose(past,sv,V);w=choose(past,1-inside(su,sv)*step(dist,.22+.1*amount),0)
 elif name=='Spin Zoom':
  zoom=1+peak*amount*1.5;spin=amount*PI*T;ax,ay=rotate(x/zoom,y/zoom,spin);bx,by=rotate(x/zoom,y/zoom,spin-amount*PI)
  au,av=cx+ax/ASPECT,cy+ay;bu,bv=cx+bx/ASPECT,cy+by;w=smooth(.4,.6,T)
 elif name=='Zoom Punch':
  za=1+T*T*amount*4;zb=1+(1-T)*(1-T)*amount*4;au=cx+(U-cx)/za;av=cy+(V-cy)/za;bu=cx+(U-cx)/zb;bv=cy+(V-cy)/zb;w=smooth(.47,.53,T)
 elif name=='Camera Shake Cut':
  shake=amount*.075*peak;ju=shake*sin(T*detail*9+seed);jv=shake*sin(T*detail*11+2+seed);au=U+ju;av=V+jv;bu=U+ju;bv=V+jv;w=smooth(.47,.53,T)
 elif name=='Glitch Slice':
  band=floor(V*detail*3);off=(noise(band,floor(T*14)+seed)-.5)*amount*.5*peak;au=U+off;bu=U+off
  edge=noise(band,seed+7)*.6+.2;w=smooth(edge-.02,edge+.02,T)
 elif name=='Strobe Cut':
  w=choose(gt(T,.8),1,choose(gt(.2,T),0,choose(gt(fract(T*floor(detail)),.5),1,0)))
 elif name=='Spiral Wipe':
  w=reveal(fract((a+turn)/(2*PI)+r*detail*.12),.03)
 elif name=='Checkerboard Zoom':
  cols=maximum(2,detail);rows=maximum(2,floor(cols/ASPECT));parity=choose(gt(fract((floor(U*cols)+floor(V*rows))*.5),.25),1,0)
  lx=fract(U*cols)-.5;ly=fract(V*rows)-.5;phase=clamp(T*2-parity);w=step(maximum(abs_(lx),abs_(ly)),phase*.5+.0001*phase)
 elif name=='Random Bars':
  c=(U-.5)*dx+(V-.5)*dy+.5;w=reveal(noise(floor(c*detail),seed),.01)
 elif name=='Ink Bleed':
  px=U*ASPECT*detail*.5;py=V*detail*.5;field=vnoise(px,py)*.6+vnoise(px*2.3+seed,py*2.3)*.4;w=reveal(field,.03+.04*amount)
 return au,av,bu,bv,w

def classic(name):
 """Map and finishing terms of an original transition.

 Besides the two sampling places and the incoming weight, a map may give: `keep`, the outgoing weight when it is not
 1 - weight; `tint`, how far to mix the flat colour in; `glow`, how much of it to add; `split`, a red/blue sideways
 split; and a blur per side as (kind, x, y) with kind 'disc', 'line' or 'zoom'."""
 strength,count,seed,dx,dy,option=P;peak=sin(T*PI);x=(U-.5)*ASPECT;y=V-.5
 au,av,bu,bv,w=U,V,U,V,T;more={}
 def wipe(threshold,soft):return smooth(threshold-soft,threshold+soft,T*(1+2*soft)-soft)   # nothing shows at 0, all of it at 1
 if name=='Smooth Dissolve':w=smooth(0,1,T)
 elif name=='Additive Dissolve':more['keep']=clamp(2-2*T);w=clamp(2*T)   # both at full strength in the middle: a bright bloom
 elif name=='Blur Dissolve':
  w=smooth(.3,.7,T);radius=peak*strength;more['blur_a']=more['blur_b']=('disc',radius,radius*ASPECT)
 elif name in ('Dip to Color / White Flash','Dip to Black'):w=choose(gt(T,.5),1,0);more['tint']=(1-abs_(2*T-1))*strength
 elif name in ('Wipe Left','Wipe Right','Wipe Up','Wipe Down'):
  along=(U-.5)*dx+(V-.5)*dy+.5;w=wipe(1-along,count+.002)   # 'Left': the edge travels left, so the right side arrives first
 elif name=='Split Wipe':w=wipe(abs_((U-.5)*dx+(V-.5)*dy)*2,count+.002)
 elif name=='Clock Wipe':
  turn=atan(x,0-y)/(2*PI);w=wipe(turn+choose(gt(0,turn),1,0),count+.002)
 elif name.startswith('Push') or name=='Whip Pan Transition':
  whip=name=='Whip Pan Transition';s=smooth(0,1,T) if whip else T
  au=U+s*dx;av=V+s*dy;bu=au-dx;bv=av-dy
  # The two pictures sit side by side as one strip: each gives nothing outside itself, so adding them samples the strip,
  # and a streak across the seam blends one into the other instead of into black.
  w=E_(1);more['keep']=E_(1);more['open']=True
  streak=peak*(strength*.3 if whip else option*.035);more['blur_a']=more['blur_b']=('line',streak*dx,streak*dy)
 elif name=='Slide In':
  bu=U-(1-T)*dx;bv=V-(1-T)*dy;w=inside(bu,bv);more['open']=True
  gap=(.5-T)-((U-.5)*dx+(V-.5)*dy)      # distance in front of the arriving picture's leading edge
  more['tint']=(1-smooth(0,.04,gap))*(1-w)*.45*option*smooth(0,.06,T)
 elif name=='Slide Out':au=U+T*dx;av=V+T*dy;w=1-inside(au,av);more['open']=True
 elif name=='Zoom In (Whoosh)':
  za=1+T*T*(strength-1)*1.6;zb=1+(1-T)*(1-T)*(strength-1)*1.6
  au=.5+(U-.5)/za;av=.5+(V-.5)/za;bu=.5+(U-.5)/zb;bv=.5+(V-.5)/zb;w=smooth(.38,.62,T)
  more['blur_a']=more['blur_b']=('zoom',peak*.45*option,0)
 elif name=='Digital Glitch':
  rows=maximum(2,count);cols=maximum(2,floor(rows*ASPECT*.6));tick=floor(T*14)
  shove=(noise(floor(V*rows),tick)-.5)*strength*.22*peak;au=fract(U+shove);bu=au
  block=noise(floor(U*cols),floor(V*rows*2)+tick*3)*.5+.25;w=smooth(block-.03,block+.03,T);more['split']=peak*.012*strength
 elif name=='RGB Split Glitch':
  shake=option*.018*peak*sin(T*61);au=U+shake;bu=U+shake;av=V+shake*.4*cos(T*47);bv=av
  w=smooth(.42,.58,T);more['split']=peak*strength
 elif name=='Film Roll':
  roll=fract(T*2*count);av=fract(V-roll);bv=av;w=choose(gt(T,.5),1,0)
  more['tint']=(1-smooth(.012,.02,abs_(V-roll)))*smooth(0,.03,T)*smooth(0,.03,1-T)
 elif name=='Lens Flare Flash':
  w=smooth(.35,.65,T);thin=y/(.012+.03*peak);streak=1/(1+thin*thin);bloom=1/(1+(x*x+y*y)*28)
  more['glow']=strength*(peak*peak*(.9*streak+.6*bloom)+power(peak,6)*.55)
 elif name=='Pixelate':
  cells=minimum(4000,count/maximum(.01,peak*peak));rows=maximum(1,cells/ASPECT)
  au=(floor(U*cells)+.5)/cells;av=(floor(V*rows)+.5)/rows;bu=au;bv=av;w=smooth(.4,.6,T)
 return au,av,bu,bv,w,more

FINISH=('keep','tint','glow','split')
def graph(name):
 amount,detail,seed,cx,cy,angle=P
 x=(U-cx)*ASPECT;y=V-cy;r=sqrt(x*x+y*y+.00000001);a=atan(y,x)
 peak=sin(T*PI);turn=angle*PI/180
 au,av,bu,bv,w=U,V,U,V,T
 if name=='Wave Sweep':
  edge=U+.06*amount*sin(V*detail+T*PI*2)*peak
  w=reveal(edge);au=U+.045*amount*peak*sin(V*detail+T*8);bu=U-.045*amount*peak*sin(V*detail+T*8)
 elif name in ('Liquid Ripple','Lens Ripple'):
  wave=sin(r*detail*5-T*12)*peak*amount*.035
  if name=='Lens Ripple':
   ring=T*1.4-.1;wave=wave*(1-smooth(.02,.2,abs_(r-ring)));w=reveal(r/1.2)
  au=U+x/maximum(.01,r)/ASPECT*wave;av=V+y/maximum(.01,r)*wave
  bu=U-x/maximum(.01,r)/ASPECT*wave;bv=V-y/maximum(.01,r)*wave
 elif name in ('Swirl Blend','Vortex Zoom'):
  twist=peak*amount*(1-clamp(r))*PI*(2 if name=='Vortex Zoom' else .65)
  zoom=1+peak*amount*(2 if name=='Vortex Zoom' else .1)
  ax,ay=rotate(x/zoom,y/zoom,twist);bx,by=rotate(x/zoom,y/zoom,-twist)
  au,av=cx+ax/ASPECT,cy+ay;bu,bv=cx+bx/ASPECT,cy+by
 elif name=='Fluid Melt':
  edge=V+.14*amount*sin(U*detail+seed)*peak+.05*sin(U*detail*2.7)
  w=reveal(edge,.04);av=V-T*.12*amount*peak;bv=V+(1-T)*.12*amount*peak
 elif name=='Prism Zoom':
  zoom=1+peak*amount*2;au,av=cx+x/ASPECT/zoom,cy+y/zoom
  bx,by=rotate(x/zoom,y/zoom,peak*amount*.15);bu,bv=cx+bx/ASPECT,cy+by
 elif name=='Heat Haze':
  dx=amount*peak*.025*(sin(V*detail*2+T*17)+sin(V*detail*3-T*11))
  au=U+dx;bu=U-dx;av=V+.01*amount*peak*sin(U*detail+T*8);bv=V-.01*amount*peak*sin(U*detail+T*8)
 elif name in ('Puzzle Assemble','Puzzle Scatter'):
  cols=maximum(2,floor(detail*.75));rows=maximum(2,floor(cols/ASPECT))
  phase=T if name=='Puzzle Assemble' else 1-T
  spread=1+power(1-phase,2)*amount*2.4
  cell_x=floor(((U-.5)/spread+.5)*cols);cell_y=floor(((V-.5)/spread+.5)*rows)
  coverage=U*0;sample_u=U;sample_v=V
  # Inverse-project the nearby physical pieces. Tabs cross cell boundaries;
  # testing the 3x3 neighbourhood lets them move and rotate as real cut-outs,
  # rather than sliding footage behind a stationary jigsaw mask.
  for dy in (-1,0,1):
   for dx in (-1,0,1):
    ix=cell_x+dx;iy=cell_y+dy;ox=(ix+.5)/cols;oy=(iy+.5)/rows
    local_phase=clamp((phase-noise(ix,iy)*.3)/.7);remaining=1-local_phase
    twist=(noise(ix+17,iy)-.5)*remaining*amount
    scale=maximum(.2,1-remaining*amount*.45)
    lx=(U-(.5+(ox-.5)*spread))*cols;ly=(V-(.5+(oy-.5)*spread))*rows
    lx,ly=rotate(lx,ly,-twist);lx=lx/scale;ly=ly/scale
    body=(1-smooth(.495,.505,abs_(lx)))*(1-smooth(.495,.505,abs_(ly)))
    circles=U*0
    for ex,ey,valid in ((-.5,0,step(0,ix)),(.5,0,step(ix,cols-1)),(0,-.5,step(0,iy)),(0,.5,step(iy,rows-1))):
     circle=(1-smooth(.168,.18,sqrt(power(lx+(-ex),2)+power(ly+(-ey),2))))*valid
     circles=maximum(circles,circle)
    tab=gt(fract((ix+iy)*.5),.25)
    shape=choose(tab,maximum(body,circles),body*(1-circles))
    inside=step(-1,ix)*step(ix,cols)*step(-1,iy)*step(iy,rows)
    cover=shape*inside*smooth(0,.15,local_phase)
    use=gt(cover,coverage);sample_u=choose(use,ox+lx/cols,sample_u);sample_v=choose(use,oy+ly/rows,sample_v);coverage=maximum(coverage,cover)
  if name=='Puzzle Assemble':bu,bv,w=sample_u,sample_v,coverage
  else:au,av,w=sample_u,sample_v,1-coverage
 elif name in ('Explosion','Shard Burst'):
  cols=detail;rows=maximum(2,floor(cols/ASPECT));spread=1+T*T*amount*5
  gx=(U-cx)/spread+cx;gy=(V-cy)/spread+cy;ix=floor(gx*cols);iy=floor(gy*rows)
  ox=(ix+.5)/cols;oy=(iy+.5)/rows
  px=cx+(ox-cx)*spread;py=cy+(oy-cy)*spread
  lx=(U-px)*cols;ly=(V-py)*rows
  twist=(noise(ix,iy)-.5)*T*amount*6+turn*T
  lx,ly=rotate(lx,ly,twist);shrink=maximum(.02,1-T*.9)
  lx,ly=lx/shrink,ly/shrink;au=ox+lx/cols;av=oy+ly/rows
  cover=step(abs_(lx),.5)*step(abs_(ly),.5)
  if name=='Shard Burst':cover=cover*mix(1,step(lx+ly,.48),smooth(0,.18,T))
  cover=cover*(1-smooth(.65,1,T));w=1-cover
 elif name in ('Tile Flip','Domino Reveal'):
  cols=detail;rows=maximum(2,floor(detail/ASPECT));ix=floor(U*cols);iy=floor(V*rows)
  delay=noise(ix,iy)*.45 if name=='Tile Flip' else (iy/rows)*.45
  phase=clamp((T-delay)/.55);squeeze=maximum(.025,abs_(cos(phase*PI)))
  bu=(ix+.5+(fract(U*cols)-.5)/squeeze)/cols;au=bu
  cover=step(abs_(fract(U*cols)-.5),squeeze*.5)
  # The edge briefly exposes the next image rather than an opaque black tile.
  w=choose(gt(phase,.5),1,1-cover)
 elif name=='Pixel Dissolve':w=reveal(noise(floor(U*detail),floor(V*detail/ASPECT)),.015)
 elif name=='Mosaic Reveal':
  cells=maximum(2,detail/(maximum(.02,peak)*2));bu=(floor(U*cells)+.5)/cells;bv=(floor(V*cells/ASPECT)+.5)/(cells/ASPECT)
  bu=mix(U,bu,peak*amount*.5);bv=mix(V,bv,peak*amount*.5);w=smooth(.15,.85,T)
 elif name=='Circle Iris':
  extent=sqrt(power(maximum(cx,1-cx)*ASPECT,2)+power(maximum(cy,1-cy),2))
  w=reveal(r/maximum(.1,extent),.015+.025*amount)
 elif name=='Diamond Iris':
  dx,dy=rotate(x,y,turn);w=reveal((abs_(dx)+abs_(dy))/maximum(.1,ASPECT+1),.015+.025*amount)
 elif name=='Star Iris':
  spokes=maximum(3,floor(detail));edge=r/(.75+.22*cos((a+turn+T*.25)*spokes));w=reveal(edge/maximum(1,ASPECT),.02+.02*amount)
 elif name=='Venetian Blinds':w=reveal(fract((U*cos(turn)+V*sin(turn))*detail),.015+.025*amount)
 elif name=='Chevron Sweep':w=reveal((U+.4*abs_(V-cy))/(1.4),.015+.025*amount)
 elif name=='Diagonal Sweep':
  dx=U*cos(turn+PI/4)+V*sin(turn+PI/4);bound=maximum(.1,abs_(cos(turn+PI/4))+abs_(sin(turn+PI/4)))
  w=reveal((dx-minimum(0,cos(turn+PI/4))-minimum(0,sin(turn+PI/4)))/bound,.015+.025*amount)
 elif name=='Hexagon Reveal':
  gx=U*detail*ASPECT;gy=V*detail;row=floor(gy/.8660254);best=ref('p0')*0+100;owner_x=U*0;owner_y=V*0
  for dy in (0,1):
   ry=row+dy;offset=fract(ry*.5);col=floor(gx-offset)
   for dx in (0,1):
    ix=col+dx;distance=power(gx-ix-offset,2)+power(gy-ry*.8660254,2);near=gt(best,distance)
    owner_x=choose(near,ix,owner_x);owner_y=choose(near,ry,owner_y);best=minimum(best,distance)
  w=reveal(noise(owner_x,owner_y),.025)
 elif name=='Pinwheel':w=reveal(fract((a+turn)/(2*PI)*maximum(2,floor(detail*.5))),.015+.025*amount)
 if name in EXTRA_NAMES:au,av,bu,bv,w=extra(name)
 if name in CLASSIC_NAMES:au,av,bu,bv,w,MORE[name]=classic(name)
 if name in LIT_REVEALS:
  # A reveal only uncovers the next clip, so between two cuts of one camera shot nothing seemed to happen. The
  # uncovered part now arrives lit and settles, and a soft edge carries a line of light: the sweep itself shows.
  lit=clamp(w);strength=P[0] if name in CLASSIC_NAMES else 1
  MORE.setdefault(name,{})['glow']=strength*(lit*(1-lit)*1.3+lit*(1-T)*(1-T)*.2)
  # A strobe has no edge: each flash of the next clip is simply brighter, fading over the run.
  if name=='Strobe Cut':MORE[name]['glow']=lit*smooth(0,.25,1-T)*.4
 # Enforce exact endpoints independently of every spatial mask/soft edge.
 w=choose(gt(T,.999999),1,choose(gt(.000001,T),0,w))
 au=choose(gt(.000001,T),U,au);av=choose(gt(.000001,T),V,av)
 bu=choose(gt(T,.999999),U,bu);bv=choose(gt(T,.999999),V,bv)
 return (au,av,bu,bv,clamp(w))

MORE={}
GRAPHS={n:graph(n) for n in MAPPED_NAMES}
def terms(name):
 """Every expression a transition needs, as (key, expression): the five map values, then its finishing terms."""
 more=MORE.get(name,{});out=list(zip(('au','av','bu','bv','weight'),GRAPHS[name]))
 out+=[(key,more[key]) for key in FINISH if key in more]
 for side in ('blur_a','blur_b'):
  if side in more:out+=[(side+'_x',E_(more[side][1])),(side+'_y',E_(more[side][2]))]
 return out
def blur_kind(name,side):
 spec=MORE.get(name,{}).get('blur_'+side);return spec[0] if spec else ''

LOCALS=dict(keep='gainA',tint='tintAmount',glow='glowAmount',split='split')   # shader variable of each finishing term
TAPS=24   # an even spiral over the disc: enough that a wide blur reads as blur, not as ghost copies
DISC=tuple((math.sqrt((n+.5)/TAPS)*math.cos(n*2.39996323),math.sqrt((n+.5)/TAPS)*math.sin(n*2.39996323)) for n in range(TAPS))
def shader_map(name,backend):
 """Shader statements that set uvA, uvB, weight and any finishing terms (gainA, tint, glow, split, blurA, blurB)."""
 graph=[e for _,e in terms(name)];keys=[k for k,_ in terms(name)];bindings={};lines=[]
 def bind(e):
  if e.op in ('const','ref') or e in bindings:return
  for child in e.args:bind(child)
  code=emit(e,backend,bindings=bindings);key='t'+str(len(bindings));bindings[e]=key
  lines.append(('bool' if e.op=='gt' else 'float')+' '+key+'='+code+';')
 for e in graph:bind(e)
 outputs=dict(zip(keys,(emit(e,backend,bindings=bindings) for e in graph)))
 vector='vec2' if backend=='glsl' else 'float2'
 lines+=['uvA='+vector+'('+outputs['au']+','+outputs['av']+');','uvB='+vector+'('+outputs['bu']+','+outputs['bv']+');','weight='+outputs['weight']+';']
 lines+=[LOCALS[key]+'='+outputs[key]+';' for key in FINISH if key in outputs]
 lines+=['blur'+side.upper()+'='+vector+'('+outputs['blur_'+side+'_x']+','+outputs['blur_'+side+'_y']+');' for side in 'ab' if 'blur_'+side+'_x' in outputs]
 return '\n'.join(lines)

def shader_finish(name,backend):
 """Statements that sample both pictures at the mapped places and blend them into `c` (premultiplied).

 SA and SB sample inside the clips' shared box. The same steps are in composite() below for the processor."""
 vector='vec2' if backend=='glsl' else 'float2';four='vec4' if backend=='glsl' else 'float4';three='vec3' if backend=='glsl' else 'float3'
 more=MORE.get(name,{});mixer='mix' if backend=='glsl' else 'lerp'
 def taps(side):
  s=('S' if more.get('open') else 'C')+side.upper();at='uv'+side.upper();blur='blur'+side.upper();kind=blur_kind(name,side)
  def one(place):
   if 'split' not in more:return f'{s}({place})'
   return f'splitTap({s}({place}+{vector}(split,0.)),{s}({place}),{s}({place}-{vector}(split,0.)))'
  if kind=='disc':return '('+'+'.join(one(f'{at}+{blur}*{vector}({x:.5f},{y:.5f})') for x,y in DISC)+')/'+str(TAPS)+'.'
  if kind=='line':return '('+'+'.join(one(f'{at}+{blur}*{k/4:.3f}') for k in range(-4,5))+')/9.'
  if kind=='zoom':return '('+'+'.join(one(f'{vector}(.5,.5)+({at}-{vector}(.5,.5))*(1.-{blur}.x*{k/8:.4f})') for k in range(8))+')/8.'
  return one(at)
 lines=[f'{four} ca={taps("a")};',f'{four} cb={taps("b")};',
        f'{four} c=ca*'+('gainA' if 'keep' in more else '(1.-weight)')+'+cb*weight;']
 if 'keep' in more:lines.append(f'c=min(c,{four}(1.,1.,1.,1.));')
 if 'tint' in more or 'glow' in more:lines.append('float cover=max(SA(uv).a,SB(uv).a);')
 if 'tint' in more:lines.append(f'c={mixer}(c,{four}(flatColour*cover,cover),clamp(tintAmount,0.,1.));')
 if 'glow' in more:lines+=[f'c.rgb=min(c.rgb+flatColour*glowAmount*cover,{three}(cover,cover,cover));','c.a=max(c.a,cover*min(1.,glowAmount));']
 return '\n'.join(lines)

def maps(name,width,height,params,progress,row_start=0,row_count=None):
 import numpy as np
 rows=height if row_count is None else row_count
 context=dict(u=(np.arange(width,dtype=np.float32)[None,:]+.5)/width,v=(np.arange(row_start,row_start+rows,dtype=np.float32)[:,None]+.5)/height,t=np.float32(progress),aspect=np.float32(width/height))
 context.update({'p'+str(n):np.float32(v) for n,v in enumerate(params)})
 cache={};uses={};seen=set()
 def visit(e):
  if e in seen:return
  seen.add(e)
  if e.op in ('const','ref'):return
  for child in e.args:uses[child]=uses.get(child,0)+1;visit(child)
 wanted=[e for _,e in terms(name)]
 for e in wanted:uses[e]=uses.get(e,0)+1;visit(e)
 def release(e):
  uses[e]-=1
  if uses[e]==0:cache.pop(e,None)
 def run(e):
  if e in cache:return cache[e]
  if e.op=='const':r=np.float32(e.args[0])
  elif e.op=='ref':r=context[e.args[0]]
  else:
   args=[run(v) for v in e.args]
   operations={'+':np.add,'-':np.subtract,'*':np.multiply,'/':np.divide,'pow':np.power,'sin':np.sin,'cos':np.cos,'floor':np.floor,'abs':np.abs,'sqrt':np.sqrt,'min':np.minimum,'max':np.maximum,'gt':np.greater,'if':np.where,'atan2':np.arctan2}
   if e.op in ('xor16','mul16'):
    x,y=((np.asarray(a).astype(np.int64)&65535).astype(np.uint32) for a in args)
    r=((np.bitwise_xor(x,y) if e.op=='xor16' else x*y)&65535).astype(np.float32)
   else:r=operations[e.op](*args)
   for child in e.args:release(child)
  cache[e]=r;return r
 out=[]
 for e in wanted:out.append(np.broadcast_to(run(e),(rows,width)));release(e)
 return out

def composite(a,b,transition,progress,size):
 """Return premultiplied QImage; missing sides are transparent, never black."""
 import numpy as np
 from PySide6.QtCore import Qt
 from PySide6.QtGui import QImage
 from .transitions import apply_easing
 w,h=size
 phase=apply_easing(progress,(transition.properties or {}).get('easing','Ease In-Out'))
 if phase<=0 or phase>=1:
  image=a if phase<=0 else b
  if image is not None and not image.isNull():return image.scaled(w,h,Qt.IgnoreAspectRatio,Qt.SmoothTransformation).convertToFormat(QImage.Format_RGBA8888_Premultiplied)
  image=QImage(w,h,QImage.Format_RGBA8888_Premultiplied);image.fill(Qt.transparent);return image
 def pixels(image):
  if image is None or image.isNull():return np.zeros((h,w,4),np.float32)
  image=image.scaled(w,h,Qt.IgnoreAspectRatio,Qt.SmoothTransformation).convertToFormat(QImage.Format_RGBA8888_Premultiplied)
  return np.frombuffer(image.constBits(),np.uint8).reshape(h,image.bytesPerLine())[:,:w*4].reshape(h,w,4).astype(np.float32)
 open_edges=bool(MORE.get(transition.name,{}).get('open'))
 def sample(data,u,v):
  if open_edges:
   out=held(data,u,v);out[(u<0)|(u>1)|(v<0)|(v>1)]=0;return out
  return held(data,u,v)
 def held(data,u,v):
  x=np.clip(u*w-.5,0,w-1);y=np.clip(v*h-.5,0,h-1);x0=np.floor(x).astype(np.int32);y0=np.floor(y).astype(np.int32);x1=np.minimum(x0+1,w-1);y1=np.minimum(y0+1,h-1);fx=(x-x0.astype(np.float32))[...,None];fy=(y-y0.astype(np.float32))[...,None]
  return (data[y0,x0]*(1-fx)+data[y0,x1]*fx)*(1-fy)+(data[y1,x0]*(1-fx)+data[y1,x1]*fx)*fy
 source_a,source_b=pixels(a),pixels(b);result=np.empty((h,w,4),np.uint8);name=transition.name;params=parameters(transition)
 keys=[k for k,_ in terms(name)];flat=np.array(colour_of(transition),np.float32)*255
 def taps(data,u,v,side,got):
  # The same sample pattern as shader_finish(): a disc, a line, a zoom streak, optionally with red and blue pulled apart.
  def one(pu,pv):
   if 'split' not in got:return sample(data,pu,pv)
   centre=sample(data,pu,pv);out=centre.copy();out[...,0]=sample(data,pu+got['split'],pv)[...,0];out[...,2]=sample(data,pu-got['split'],pv)[...,2]
   out[...,3]=np.maximum(out[...,3],np.maximum(out[...,0],out[...,2]));return out
  kind=blur_kind(name,side)
  if not kind:return one(u,v)
  bx,by=got['blur_'+side+'_x'],got['blur_'+side+'_y']
  if kind=='disc':return sum(one(u+bx*x,v+by*y) for x,y in DISC)/TAPS
  if kind=='line':return sum(one(u+bx*(k/4),v+by*(k/4)) for k in range(-4,5))/9
  return sum(one(.5+(u-.5)*(1-bx*(k/8)),.5+(v-.5)*(1-bx*(k/8))) for k in range(8))/8
 for start in range(0,h,64):
  count=min(64,h-start);got=dict(zip(keys,maps(name,w,h,params,phase,start,count)));m=got['weight'][...,None]
  ca=taps(source_a,got['au'],got['av'],'a',got);cb=taps(source_b,got['bu'],got['bv'],'b',got)
  c=ca*(got['keep'][...,None] if 'keep' in got else 1-m)+cb*m
  if 'keep' in got:c=np.minimum(c,255)
  if 'tint' in got or 'glow' in got:
   plain_u=(np.arange(w,dtype=np.float32)[None,:]+.5)/w+np.zeros((count,1),np.float32);plain_v=(np.arange(start,start+count,dtype=np.float32)[:,None]+.5)/h+np.zeros((1,w),np.float32)
   cover=np.maximum(held(source_a,plain_u,plain_v)[...,3],held(source_b,plain_u,plain_v)[...,3])[...,None]/255
  if 'tint' in got:
   amount=np.clip(got['tint'],0,1)[...,None];c=c+(np.concatenate([flat*cover,cover*255],axis=-1)-c)*amount
  if 'glow' in got:
   glow=got['glow'][...,None];c[...,:3]=np.minimum(c[...,:3]+flat*glow*cover,cover*255);c[...,3:]=np.maximum(c[...,3:],cover*255*np.minimum(1,glow))
  result[start:start+count]=np.clip(np.floor(c+.5),0,255).astype(np.uint8)
 return QImage(result.data,w,h,w*4,QImage.Format_RGBA8888_Premultiplied).copy()
