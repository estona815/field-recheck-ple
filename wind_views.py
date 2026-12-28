"""Presentation and readback for the wind task. All schedules stay in task scratch."""
from requirements_wind import *
import pymupdf as fitz
def plot(s,plan,result):
    doc=ezdxf.readfile(next(Path('templates').glob('diaphragm*.dxf')))
    space=doc.modelspace()
    # Remove template marker from the in-memory drawing, leaving the issued template unchanged.
    for m in list(space):
        if m.dxftype()=='TEXT' and m.dxf.text.startswith('REPLACE THIS TEXT'):space.delete_entity(m)
    pal={'S-DIAP-SHEAR':4,'S-DIAP-ZONE':3,'S-WALL-REAC':2,'S-CHRD':7,'S-COLL':1,'S-GRID':8,'S-ANNO-TEXT':7}
    for k,v in pal.items():doc.layers.get(k).color=v
    source=ezdxf.readfile(single('10*/**/S-201*.dxf')).modelspace()
    step=plan['step']
    m,*_=build(s,step)
    W,H=s['outer'].max(0)
    for ix,(sc,j,heading) in enumerate([('W01',0,'TRANSVERSE'),('W03',2,'LONGITUDINAL')]):
        def pos(v):return (float(v[0]+ix*(W+100)),float(v[1]))
        def line(a,b,layer):space.add_line(pos(a),pos(b),dxfattribs={'layer':layer})
        def label(a,text,size=1.6,rot=0):
            space.add_text(text,height=size,dxfattribs={'layer':'S-ANNO-TEXT','rotation':rot}).set_placement(pos(a))
        def arrow(a,b,layer):
            line(a,b,layer)
            dx,dy=np.subtract(b,a);d=np.hypot(dx,dy)
            if d<1.e-5:return
            for sign in [-1,1]:line(b,np.array(b)+min(1.,d/3)*np.array([-dx-sign*dy*.4,-dy+sign*dx*.4])/d,layer)
        label((0,H+31),heading+'   /   '+sc+'   /   ASD   0.6W',4.7)
        label((0,H+24),'A2    WIND    /    L2    /    GRID FT    /    UNIT SHEAR PLF    /    REACTIONS KIP',2.3)
        for e in source:
            if e.dxf.layer!='S-GRID':continue
            if e.dxftype()=='LINE':line(e.dxf.start,e.dxf.end,'S-GRID')
            elif e.dxftype()=='TEXT':label(e.dxf.insert,e.dxf.text,1.45)
        for i,(k,(a,b)) in enumerate(s['zones'].items()):
            mid=(a+b)/2
            count=np.all((a<m.centres)&(m.centres<b),axis=1)
            cells=m.centres[count];target=mid.copy()
            if not interior(s['outer'],*target) or any(interior(v,*target) for v in s['voids']):
                target=cells[np.argmin(np.linalg.norm(cells-mid,axis=1))]
            R=target[0]-15;T=target[1]+2
            if target[1]>140 and target[0]>180:R,T=a[0]+9,a[1]+12
            if k=='Z22':R,T=a[0]+6,a[1]+24
            if k=='Z32':R,T=a[0]+22,a[1]+24
            if k=='Z33':R,T=a[0]+22,a[1]+34
            label((R,T),k+'   '+s['decks'][plan['deck'][i]]['code'],1.65)
            label((R,T-3.4),f"{result['flow'][i,j]:.1f} plf",1.55)
            for e in source:
                if e.dxf.layer!='S-DECK-ZONE':continue
                pts=np.array(e.get_points('xy'))
                if np.allclose(pts.min(0),a) and np.allclose(pts.max(0),b):
                    space.add_lwpolyline([pos(c) for c in pts],close=True,dxfattribs={'layer':'S-DIAP-ZONE'})
        for poly in s['voids']:space.add_lwpolyline([pos(c) for c in poly[:-1]],close=True,dxfattribs={'layer':'S-DIAP-ZONE'})
        for i,(k,(a,b)) in enumerate(s['lines'].items()):
            line(a,b,'S-CHRD' if k.startswith('C-') else 'S-COLL')
            mid=np.mean([a,b],0);axis=int(a[0]==b[0]);cross=1-axis
            where=mid.copy();where[axis]-=10;where[cross]+=1.3
            label(where,f"{k}  {abs(result['forces'][i,j]):.2f} kip",1.25,90*axis)
            if not k.startswith('C-'):continue
            wall=k[2:];normal=-1 if wall[0] in 'SW' else 1
            reaction=result['reactions'][wall][j]
            w=mid.copy();w[cross]+=normal*12
            tip=w.copy();tip[axis]+=np.sign(reaction)*(2+min(15,abs(reaction)*.12))
            arrow(w,tip,'S-WALL-REAC')
            w[cross]+=normal*3;w[axis]-=8
            label(w,f"{wall}  R {abs(reaction):.2f} kip",1.45,axis*90)
            for t in (.25,.50,.75):
                shear=result['stations'][wall,t][j]
                p=np.array(a)*(1-t)+np.array(b)*t
                p[cross]+=normal*4
                end=p.copy();end[axis]+=np.sign(shear)*(1+min(7,abs(shear)*.02))
                arrow(p,end,'S-DIAP-SHEAR');p[axis]-=3;p[cross]+=normal*2.4
                label(p,f'{abs(shear):.1f}',1.24,90*axis)
        label((0,-27),'Zone labels show peak shear for the view. Edge arrows show signed direction at quarter points. See schedule for envelope.',1.6)
        label((0,-32),'A2    /    WIND PACKAGE    /    REV 0    /    DEVELOPMENT CHECK ONLY',1.55)
    doc.header['$INSUNITS']=2
    stream=io.StringIO();doc.write(stream)
    return stream.getvalue().encode('utf-8')

def calculation(s,plan,levels,conv,info):
    r=levels[1];p=s['props'];summary=r['summary']
    ink=(.08,.18,.26);teal=(0,.42,.4);wash=(.93,.96,.97)
    doc=fitz.open()
    def page(title,tag):
        pg=doc.new_page(width=612,height=792)
        def block(x,y,w,h,c):pg.draw_rect(fitz.Rect(x,y,x+w,y+h),fill=c,color=None)
        def text(x,y,val,size=10,font='helv',col=ink):
            line=str(val)
            assert x+fitz.get_text_length(line,fontname=font,fontsize=size)<=583,(line,x,size)
            pg.insert_text((x,y),line,fontsize=size,fontname=font,color=col)
        block(0,0,612,7,teal)
        text(42,44,'A2   /   WIND AND LATERAL DESIGN     +     ASD 0.6W',10,'hebo',teal)
        text(508,44,f'{len(doc):02d}   /   {tag}',8.5,'hebo',teal)
        text(41,86,title,24,'hebo')
        text(42,760,'DIAPH-MT    /    EOR-NDDC-A2-S01 REV 2    /    DEVELOPMENT CALCULATION    /    NOT FOR CONSTRUCTION',8,'hebo',teal)
        def table(y,header,rows,interval=21):
            block(42,y,528,interval,ink);text(50,y+interval*.7,header,9.2,'cobo',(1,1,1))
            for i,row in enumerate(rows):
                h=y+interval*(1+i);assert h+interval<741
                if i%2==0:block(42,h,528,interval,wash)
                text(50,h+interval*.69,row,9,'cour')
        return text,table
    text,table=page('Design basis and wind pressures','BASIS')
    text(42,120,'Risk Category III   /   Exposure C   /   ASCE 7-16   /   Allowable stress design',12,'hebo')
    text(42,153,f"V = {p['speed']:g} mph     Kzt = {p['Kzt']}     Kd = {p['Kd']}     Ke = {math.exp(-.0000362*p['elev']):.5f} at BM-2 ({p['elev']} ft)")
    text(42,177,f"q(z) = 0.00256 Kz Kzt Kd Ke V^2. Kz = 2.01 [max(15,z)/900]^(2/9.5). Roof q_h = {s['pressure']:.3f} psf.")
    text(42,201,'Use gross areas. Internal pressure cancels in-plane. Wind study coefficients retain their signs.')
    text(42,244,'Parapet cantilever transfer to the roof deck',15,'hebo')
    text(42,272,'R_roof = p A z / h. For a patch above the bearing, R_roof exceeds the applied force magnitude.')
    text(42,296,'Roof line load uses wall Cp at roof height and net GCpn at panel top. W01 sample, before 0.6W.')
    points=sorted(s['panels'].items(),key=lambda x:-x[1]['top'])
    table(317,'PANEL        TOP FT       FACADE PLF        PARAPET PLF       INWARD TOTAL PLF',
        [f"{key:9} {a['top']:8.1f} {a['wall'][0]:17.2f} {a['parapet'][0]:18.2f} {a['wall'][0]+a['parapet'][0]:21.2f}" for key,a in points[:7]])
    text(42,530,'Load distribution',15,'hebo')
    text(42,558,'Eight wind azimuths and four torsion cases. Integrate each pressure interval with linear nodal weights.')
    text(42,581,'Torsion uses 75% pressure plus +/-0.15 B times the factored axial resultant about the area centroid.')
    text(42,604,'The nodal couple is proportional to tributary area times radius, perpendicular to the radius.')
    text(42,661,f"Installed lateral cost    USD {summary['total']:,.2f}     /     Cap    USD {p['limit']:,.0f}",14,'hebo',teal)
    text,table=page('Diaphragm reactions and shear wall loads','WALLS')
    keys=sorted(r['reactions'])
    text(42,121,'Wall reactions in kips, magnitudes from the sum of signed leg forces. Each row is one ASD case.')
    table(144,'CASE    '+''.join(f'{k:>12}' for k in keys),
        [f'{sc:8}'+''.join(f"{abs(r['reactions'][k][j]):12.3f}" for k in keys) for sc,j,_,_ in scenarios(s)])
    text(42,460,'Transfer to the foundation',15,'hebo')
    text(42,490,'Piers use 1/k = h^3/(3EI) + 1.2h/(GA), G = 0.4E and I = tL^3/12. Drop strips narrower than 2 ft.')
    text(42,515,'Check every panel for shear, overturning and embed spacing. Use gross self-weight without deductions.')
    text(42,538,'T1 demand = max(0, |V|h/L - 0.3D). E1 count covers shear with at least two embeds per panel.')
    table(565,'CHECK                            PEAK DEMAND / CAPACITY',
       [f"{t:32} {summary['ratios'][key]:12.5f}" for key,t in [('base','Panel base shear'),('ties','Tie-down uplift'),('drift','Pier drift')]])
    text,table=page('Diaphragm shears and deflections','DECK')
    text(42,121,'Bilinear membranes, four integration points per cell. Wall springs and bar stiffness share mesh nodes.')
    text(42,143,'Peak envelope shear is recovered at cell centers. Deck G is adjusted for the mechanical bay only.')
    table(161,'ZONE    DECK                 G KIP/IN    PEAK PLF    ALLOWABLE PLF    D/C',
      [f"{k:8}{s['decks'][plan['deck'][i]]['code']:19}{r['G'][i]:8.2f}{max(r['flow'][i]):13.2f}{info['DeckZones'][i][3]:15.2f}{r['util'][i]:11.4f}" for i,k in enumerate(s['zones'])])
    text(42,480,'Mesh convergence',15,'hebo')
    table(498,'LEVEL      GRID FT      CELLS       MAX SHEAR PLF      W01 WEST REACTION KIP',
       [f'{k:8}{h:10.2f}{cells:11d}{flow:18.2f}{R:26.4f}' for k,h,cells,flow,R in info['Convergence']])
    text(42,617,f'West reaction change {100*conv:.3f}% against 5%. Use L2. Peak corner shear is mesh sensitive.')
    text(42,641,f"Max relative movement {summary['relative_displacement']:.5f} in against {p['defl']} in. Pier drift {summary['pier_drift']:.5f} in.")
    text(42,671,'Deflections use stiffness-weighted support translation on each axis. See Drift for every case.')
    text,table=page('Chord forces and collector design','STEEL')
    text(42,121,'Axial bars use 29,000 ksi steel. Design both compression and tension under the directional envelope.')
    table(146,'RUN         SECTION              FEET       PEAK KIP       A IN2       PEAK D/C',
        [f"{k:11}{s['bars'][plan['chords'][i]]['code']:19}{r['lengths'][i]:7.1f}{np.max(abs(r['forces'][i])):15.3f}{s['bars'][plan['chords'][i]]['area']:12.3f}{r['barutil'][i]:15.4f}" for i,k in enumerate(s['lines'])])
    text(42,467,'Cost reconciliation',15,'hebo')
    table(490,'CATEGORY                                 INSTALLED USD',
        [f"{k:37}{val:16,.2f}" for k,val in [('Deck and fasteners',sum(r['costdeck'])),('Steel members',sum(r['costbar'])),('Panel connections',sum(a[2] for a in r['purchase'].values())),('Total',summary['total'])]])
    text(42,640,'Use the issued site model for all panel legs. Review the fabrication drawings against the field cuts.')
    text(42,666,'This search compares selected regional layouts. It does not establish the lowest possible cost.')
    raw=doc.tobytes(garbage=3,deflate=True)
    doc.close()
    return raw
