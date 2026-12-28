"""Local plan takeoff only. Read issued drawing layers and IFC geometry independently.
Execute in an authorized task folder. No grader, submitted package, credentials or network access.
"""
from pathlib import Path
from collections import Counter,defaultdict
import re,json,math,hashlib,os,sys
import ifcopenshell as ifc,ifcopenshell.geom as geom,ezdxf
import numpy as np
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter
from shapely.geometry import box
from shapely.ops import unary_union
HERE=Path(__file__).resolve().parent
def signed(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def bbox(poly):
    xs,ys=zip(*poly)
    return tuple(round(float(v),4) for v in (min(xs),min(ys),max(xs),max(ys)))
def read_cad(root):
    paths=[];holes=[];lines=defaultdict(list)
    for f in sorted(root.glob('project/*drawings/*/*.dxf')):
        doc=ezdxf.readfile(f)
        openings=[]
        for e in doc.modelspace():
            layer=e.dxf.layer.upper()
            if layer.endswith('-OPENING') and e.dxftype()=='LWPOLYLINE' and e.closed:
                pts=e.get_points('xy')
                r=bbox(pts)
                assert len(pts)==4 and len(set(x for x,y in pts))==len(set(y for x,y in pts))==2
                openings.append(r)
            if layer in ['S-JOIST','S-GIRDER'] and e.dxftype()=='LINE':
                lines[layer].append([tuple(e.dxf.start)[:2],tuple(e.dxf.end)[:2]])
        if openings:
            assert doc.units==2
            paths.append(f);holes.append(sorted(openings))
    assert len(paths)>=2 and all(h==holes[0] for h in holes)
    joists=lines['S-JOIST'];girders=lines['S-GIRDER']
    assert all(a[0]==b[0] for a,b in joists) and all(a[1]==b[1] for a,b in girders)
    xs=sorted(a[0] for a,b in joists);ys=sorted(a[1] for a,b in girders)
    assert min(xs)==min(ys)==0
    assert all(sorted([a[1],b[1]])==[0,ys[-1]] for a,b in joists)
    assert all(sorted([a[0],b[0]])==[0,xs[-1]] for a,b in girders)
    return paths,holes[0],xs,ys,lines
def read_ifc(f):
    model=ifc.open(str(f))
    opt=geom.settings();opt.set(opt.USE_WORLD_COORDS,True)
    def extent(e):
        item=geom.create_shape(opt,e)
        points=np.array(item.geometry.verts).reshape(-1,3)/.3048
        return bbox(points[:,:2])
    slab,=model.by_type('IfcSlab')
    return extent(slab),sorted(extent(i) for i in model.by_type('IfcOpeningElement'))
def split(mask):
    """Coalesce consecutive rows only when their horizontal segments agree."""
    active={};out=[]
    for iy,row in enumerate([*mask,[False]*len(mask[0])]):
        spans=[];start=None
        for ix,on in enumerate([*row,False]):
            if on and start is None:start=ix
            if not on and start is not None:spans.append((start,ix));start=None
        for pair in list(active):
            if pair not in spans:out.append((pair[0],active.pop(pair),pair[1],iy))
        for pair in spans:active.setdefault(pair,iy)
    return out
def plan(root):
    task=root/'task.md';brief=task.read_text()
    dx,dy=map(float,re.search(r'grid of cells.{0,110}?\(([0-9.]+) ft by ([0-9.]+) ft\)',brief,re.S).groups())
    cad,holes,xs,ys,lines=read_cad(root)
    assert np.allclose(np.diff(xs),dx)
    W,H=xs[-1],ys[-1]
    nx,ny=round(W/dx),round(H/dy)
    assert nx*dx==W and ny*dy==H
    model,=root.glob('15_model/*.ifc')
    envelope,check=read_ifc(model)
    assert envelope==(0,0,W,H) and holes==check
    openings=[box(*p) for p in holes]
    void=unary_union(openings)
    assert math.isclose(void.area,sum(h.area for h in openings))
    mask=np.ones((ny,nx),dtype=bool)
    for a,b,c,d in holes:
        assert 0<=a<c<=W and 0<=b<d<=H
        mask[math.floor(b/dy):math.ceil(d/dy),math.floor(a/dx):math.ceil(c/dx)]=False
    # Independent intersection test covers exact boundary contacts and partial cells.
    expected=[]
    for j in range(ny):
        for i in range(nx):
            cell=box(i*dx,j*dy,(i+1)*dx,(j+1)*dy)
            keep=cell.intersection(void).area==0
            assert keep==mask[j,i]
            if keep:expected.append(cell)
    options=[split(mask),[(b,a,d,c) for a,b,c,d in split(mask.T)]]
    blocks=min(options,key=len)
    rects=[(a*dx,b*dy,c*dx,d*dy) for a,b,c,d in blocks]
    shapes=[box(*p) for p in rects];foot=unary_union(shapes)
    assert foot.equals(unary_union(expected)) and foot.intersection(void).area==0
    assert foot.area==sum(p.area for p in shapes)==int(mask.sum())*dx*dy
    return dict(source_sha256={str(f.relative_to(root)):signed(f) for f in [*cad,model,task]},width=W,height=H,pitch=[dx,dy],openings=holes,framing=lines,
                gross_cells=nx*ny,deck_cells=int(mask.sum()),dropped=int((~mask).sum()),physical_void_sf=void.area,
                buffer_sf=W*H-void.area-foot.area,net_sf=foot.area,rectangles=rects,attempt_counts=list(map(len,options)))
