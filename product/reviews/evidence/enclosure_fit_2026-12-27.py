import sys; sys.path.insert(0,'/work/mechanical/cad')
import cadquery as cq
from enclosure import build_base_parts
from adapters import ADAPTER_SPECS, build_adapter_upper, build_adapter_lower
P=build_base_parts(); lid=P['cellbridge_base_lid'].val(); tray=P['cellbridge_base_tray'].val()
T=10.0
def bx(x0,x1,y0,y1,z0,z1): return cq.Workplane('XY').box(x1-x0,y1-y0,z1-z0,centered=False).translate((x0,y0,z0)).val()
def hit(n,s):
    for m,o in (('lid',lid),('tray',tray)):
        i=o.intersect(s); v=i.Volume() if i else 0
        if v>1e-3:
            b=i.BoundingBox(); print(f'  CLASH {n} x {m}: {v:.1f} mm3, x{b.xmin:.1f}..{b.xmax:.1f} y{b.ymin:.1f}..{b.ymax:.1f} z{b.zmin:.1f}..{b.zmax:.1f}')
            continue
        print('  ok',n,m)
print('LCD bare glass LCM 58.9x42.72x2.34 (centred on window)'); hit('LCM',bx(-10.5-29.45,-10.5+29.45,-21.36,21.36,24.8-2.34,24.8))
print('LCD module PCB 70.3x42.72 (centred)'); hit('MOD',bx(-10.5-35.15,-10.5+35.15,-21.36,21.36,24.8-3.94,24.8-2.34))
print('LCD module PCB pushed to the left wall'); hit('MODL',bx(-47.4,-47.4+70.3,-21.36,21.36,24.8-3.94,24.8-2.34))
print('DC jack 14.4x9x11 on PCB'); hit('J5',bx(-42.7,-28.3,-14.5,-5.5,T,T+11))
print('ESP32 module'); hit('U1',bx(-24.6,0.9,7,25,T,T+3.1))
print('jack/ESP top z',T+11,T+3.1,'| lid roof underside 24.8 | LCD cradle bottom',27-2.2-3.8)
for a in ADAPTER_SPECS:
    up=build_adapter_upper(a).val(); lo=build_adapter_lower(a).val()
    big='dewalt' in a.slug or 'hikoki' in a.slug
    hw,hh,mx,my=(32,21,28.2,17.2) if big else (30,19,26.2,15.2)
    pcb=bx(-hw,hw,-hh,hh,-11.85,-10.25); v=up.intersect(pcb); vl=lo.intersect(pcb)
    print(a.slug,'pcb/upper',round(v.Volume() if v else 0,2),'pcb/lower',round(vl.Volume() if vl else 0,2),'hole axis inside solid boss (True=blocked):',up.isInside(cq.Vector(mx,my,-9)),'plastic near hole bore:',any(up.isInside(cq.Vector(mx+1.6*dx,my+1.6*dy,-9)) for dx,dy in((1,0),(-1,0),(0,1),(0,-1))),
      'ceiling above J2 z:',next((round(-10+0.1*k,1) for k in range(120) if up.isInside(cq.Vector(-2,-16 if big else -14,-10+0.1*k))),None))
b=8.4-2.5-6.0; print('base header pin tip z %.2f ; adapter socket top z %.2f ; gap %.2f mm'%(b,-10.25+8.5,b-(-10.25+8.5)))
from enclosure import BTN_X,BTN_YS
for y in BTN_YS:
    z=T
    while z<26 and not lid.isInside(cq.Vector(BTN_X,y,z)): z+=0.05
    print('button y',y,'plunger bottom z %.2f; switch top z %.2f (1.5 mm part); gap %.2f'%(z,T+1.5,z-T-1.5))
