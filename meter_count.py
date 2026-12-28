"""Recover the layout and scheduled marks, then apply reviewed note and issue rules."""
from plan_grid import *
from discs import mark

def doors():
    # Segment the EGRESS column of the schedule. YES spans three letters, NO two.
    q=read('A-102')[3750:4043,4780:6005]
    lines=[int(z.mean()) for z in groups(np.where((q<95).sum(1)>900)[0])]
    out=[]
    for i,(a,b) in enumerate(zip(lines[1:],lines[2:])):
        row=q[a+5:b-5]
        w=np.flatnonzero((row[:,960:1090]<100).any(axis=0))
        assert 33<=np.ptp(w)<=54
        if np.ptp(w)>42:
            # IN column: P-R1, W-W, W-E. The inner partition is rated.
            part=row[:,664:796]
            out.append((i,len(groups(np.flatnonzero((part<95).any(0))))==4))
    return out

def schedule():
    rows=[list(map(str.strip,r.strip('|').split('|'))) for r in one('E-002*.md').read_text().splitlines() if re.match(r'^\| [A-Z]+\d+ \|',r)]
    return {k:rest for k,*rest in rows}

def census(read_hits=None):
    g=scanned_region()
    table=schedule()
    lib=legend()
    assert set(lib)==set(table)
    ev=[];drop=[];centres=[];ref=0
    def add(pr,k,x,y,way,force=None):
        x,y=int(round(x)),int(round(y))
        if way=='symbol':
            if any(o[1]==k and math.hypot(x-o[2],y-o[3])<22 for o in ev):return
        ev.append([pr,k,x,y,bay(g,x,y),force or classify(g,k,x,y,table),way])
    for sn in (201,202,203,204,211,231,232,233):
        pr='E-'+str(sn)
        hits=read_hits(pr) if read_hits else find(pr,lib)
        q=read(pr)
        if sn<210:
            mx,my,wx,wy=corner(pr,q)
            mm=(25 if abs(my-wy)>2700 else 50)*25.4/200
            if sn==201:
                split=round((mx-wx)*mm/100)*100
                rev=q[1100:round(wy)+100,330:1500]==17
                cols=[np.mean(z)+330 for z in groups(np.where(rev.sum(0)>100)[0]) if 7<len(z)<20]
                top=next(np.mean(z)+1100 for z in groups(np.where(rev.sum(1)>100)[0]) if 7<len(z)<20)
                assert len(cols)==2
            centres.append((wx<mx,wy>my,pr))
        if sn==211:
            for u,v,kind in cc(q,geometry(q),85):
                add(pr,'F4' if kind=='whole' else 'F5',(u-g['bounds'][0]-1.5)*9.525,(g['bounds'][3]-1.5-v)*9.525,'ring')
        for _,k,u,v,s,m,e in hits:
            if s<.74:continue
            if sn==211:
                if k in ('F2','F3','D1') and s>.84:
                    add(pr,k,(u-g['bounds'][0]-1.5)*9.525,(g['bounds'][3]-1.5-v)*9.525,'symbol')
                continue
            if sn>=231 and not (u<4200 and (165<v<1725 or 2180<v<3774)):continue
            if s<.84:
                if k in ('R1','R4'):
                    u,v,t=rim_mark(q,u,v,lib)
                    if t<.9:continue
                    k='R1'
                elif k=='F4' and mark(q[v-22:v+23,u-22:u+23])=='broken':k='F5'
                else:continue
            if sn<210:
                if (u-mx)*(wx-mx)<=0 or (v-my)*(wy-my)<=0:
                    ref+=1;continue
                x=(u-mx)*mm+split;y=(my-v)*mm+split
                if not (0<=x<=g['width'] and 0<=y<=g['height']):continue
                if sn==201 and cols[0]<u<cols[-1] and v>top and k=='R1':
                    drop.append((y,x,pr));continue
            else:
                x,y,window,check=detail(pr,u,v,q,g)
            add(pr,k,x,y,'symbol')
        del q
    addendum,=Path('addenda').glob('ADD-02*')
    assert '2026-08-07' in addendum.read_text() and len(drop)>=2
    for y,x,pr in sorted(drop)[:2]:add(pr,'R2',x,y,'ADD-02')
    for name,points in equipment(g).items():
        for x,y in points:
            owner,=[pr for west,south,pr in centres if west==(x<split) and south==(y<split)]
            if name=='power':add(owner,'R7',x,y,'PDU','ACCESS-FLOOR')
            else:add(owner,'R5',x,y,'CRAH','DRY-STUD')
    for a,b in zip([0]+g['xs'],g['xs']+[g['width']]):
        for y in [0,g['height']]:add('E-211','F1',(a+b)/2,y,'column bay','DRY-MASONRY')
    for i,inside in doors():
        # Approximate station within the bay for the door note, not a mounting dimension.
        x=g['rated'] if inside else (0 if i%2 else g['width'])
        add('E-211','F1',x,g['height']*((i%3)+1)/4,'egress','RATED-2HR' if inside else 'DRY-STUD')
    return dict(events=ev,deleted=len(drop),screened=ref,table=table)
