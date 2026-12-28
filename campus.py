"""Search a family of two-phase site plans with a straight spine and a screened service court.
Requires a rectangular site, southern frontage and utility on the east. Uses only task inputs.
"""
import re,math,json,hashlib
from shapely.geometry import box,Polygon,LineString,Point
from shapely.ops import unary_union
from itertools import product

def limits(brief):
    def read(prefix):
        return float(re.search(prefix+r'\s*([0-9]+(?:\.[0-9]+)?)',brief,re.I).group(1))
    return dict(yard=read('set back not less than'), separation=read(r'Class H-1 [^\n]*?\):'),
        access=read('hazardous-use structures: within'),storm=read('provide surface area of not less than')/100,
        cover=read('exclusive of stormwater basins and berms, shall not exceed')/100,
        sound=read('residential receptor, shall not exceed'), cap=read(r'Design-to-cost:[^\n]+?shall not exceed'),
        stage=read(r'Phase 1 utility quantities[^\n]+?shall not exceed'),
        high=read('No structure shall exceed'),min_level=read(r'storey count\) shall be between'),
        max_level=read(r'storey count\) shall be between [0-9.]+ m and'),eye=read('viewer eye height'))

def solid(program,footprint,height,levels=0):
    return dict(**program,shape=footprint,height=height,levels=levels)

def screened(receiver,src,z,items):
    a=Point(receiver);b=src['shape'].centroid
    ray=LineString([a,b]);top=max(src['height'],2.)
    for s in items:
        if s is src or s['height']<=z:continue
        section=ray.intersection(s['shape'])
        if not section.is_empty and section.length>0.02:
            d=a.distance(section)/ray.length
            if z+(top-z)*d+.05<s['height']:return True
    return False

def pressure(receptor,items):
    powers=[]
    for src in items:
        if 'sound_power_db' not in src:continue
        distance=Point(receptor).distance(src['shape'].centroid)
        loss=10 if screened(receptor,src,1.5,items) else 0
        level=src['sound_power_db']-20*math.log10(distance)-11-loss
        powers.append(10**(level/10))
    return 10*math.log10(sum(powers))

def search(view):
    site=view['site'];cfg=limits(view['brief_document'])
    uses=view['program'];halls=sorted([p for p in uses if p['type']=='data_hall'],key=lambda p:p['phase'])
    def use(t):
        p,=[p for p in uses if p['type']==t]
        return p
    if len(uses)!=7 or len(halls)!=2:return []
    gen,plant,utility,berm,pond=map(use,['generator_yard','cooling_plant','substation','berm','stormwater_retention'])
    boundary=Polygon(site['parcel'])
    x0,y0,x1,y1=boundary.bounds
    if not boundary.equals(box(x0,y0,x1,y1)):return []
    feeders=[u['point'] for u in site['utility_entries'] if u['kind']=='power']
    incoming=feeders[0]
    north=y1-cfg['yard']-.6
    east=x1-cfg['yard']-.6
    west=x0+cfg['yard']+.6
    exclusions=[Polygon(v['polygon']).buffer(v['buffer_m']+.3) for v in site['exclusions']]
    if len(exclusions)<2:return []
    obstacles=unary_union(exclusions)
    ranges=sorted((p.bounds[0],p.bounds[2]) for p in exclusions)
    free=[(a[1],b[0]) for a,b in zip(ranges,ranges[1:]) if a[1]<b[0]]
    if not free:return []
    gap=max(free,key=lambda p:p[1]-p[0])
    spine=sum(gap)/2
    frontage=[LineString([site['parcel'][i],site['parcel'][(i+1)%len(site['parcel'])]]) for i in site['frontage_edge']]
    if min(l.distance(Point(spine,y0)) for l in frontage)>.01:return []
    block_floor=max(e.bounds[3] for e in exclusions)
    east_floor=max(e.bounds[3] for e in exclusions if e.bounds[0]>spine)
    road_width=6.2
    pad=road_width/2+1.25
    def area(p):return p['min_area_m2']*1.003
    def zone(x,y,w,h):return box(x-w,y,x,y+h)
    sep=cfg['separation']+1
    floor_height=(cfg['min_level']+cfg['max_level'])/2
    weights=view['objective']['weights']
    def plan(road_y,service_depth,barrier_width,skew):
        # Put the noisiest service in the back corner and the utility on the opposite curb.
        shield_y=road_y+pad
        start=shield_y+barrier_width+1.4
        gen_w=math.sqrt(area(gen))*skew
        g=zone(east,start,gen_w,area(gen)/gen_w)
        plant_w=math.sqrt(area(plant))
        p=zone(g.bounds[0]-sep,start,plant_w,area(plant)/plant_w)
        left=p.bounds[0]-barrier_width-1.4
        far=east+1.2
        lip=shield_y+barrier_width
        barrier_h=max(p.bounds[3],g.bounds[3])+1
        shield=Polygon([(left,shield_y),(far,shield_y),(far,lip),(left+barrier_width,lip),
                        (left+barrier_width,barrier_h),(left,barrier_h)])
        if shield.area<area(berm):return
        high=road_y-pad
        bottom=max(east_floor+1,high-service_depth)
        if high-bottom<1:return
        s=zone(g.bounds[0]-sep,bottom,area(utility)/(high-bottom),high-bottom)
        if s.bounds[0]<spine+pad:return
        blocks=[solid(gen,g,3.),solid(plant,p,4.),solid(utility,s,5.),
                solid(berm,shield,min(6.,cfg['high']))]
        cursor=left-2
        ends=[]
        for program in halls:
            h=north-shield_y
            if h<1:return
            w=area(program)/h
            if max(w/h,h/w)>program['aspect_max'] or cursor-w<west:return
            rect=zone(cursor,shield_y,w,h)
            levels=math.ceil(program.get('min_gfa_m2',0)/rect.area)
            if levels*floor_height>cfg['high']:return
            ends.append((cursor-2,shield_y+.5))
            blocks.append(solid(program,rect,levels*floor_height,levels))
            cursor-=w+2
        if sum(i['shape'].area for i in blocks if i['type']!='berm')>boundary.area*cfg['cover']:return
        if g.distance(s)<cfg['separation'] or g.distance(blocks[-2]['shape'])<cfg['separation']:return
        if max(g.bounds[3],p.bounds[3])>north:return
        if any(b['shape'].intersects(obstacles) for b in blocks):return
        nets=[];edges=[]
        def route(pts,phase=1,edge=None):
            typ='mv_power' if edge else 'road'
            key=typ+'_'+str(len(nets)+1)
            nets.append(dict(id=key,type=typ,phase=phase,width_m=0. if edge else road_width,geom=pts))
            if edge:edges.append(dict(u=edge[0],v=edge[1],type=edge[2],via=key))
        junction=(spine,road_y)
        route([(spine,y0),junction])
        route([junction,(g.bounds[0]+.5,road_y)])
        if ends[1][0]<spine:
            route([junction,(ends[1][0],road_y)],halls[1]['phase'])
        else:return
        bus=(s.centroid.x,s.centroid.y)
        route([incoming,bus],edge=('POI',utility['id'],'utility_feed'))
        route([bus,ends[0]],edge=(utility['id'],halls[0]['id'],'power_feed'))
        route([(s.bounds[0]+.5,high+.2),(s.bounds[0]+.5,road_y),(ends[1][0],road_y),ends[1]],
              halls[1]['phase'],(utility['id'],halls[1]['id'],'power_feed'))
        road=unary_union([LineString(n['geom']) for n in nets if n['type']=='road'])
        if road.buffer(road_width/2,cap_style=2).intersects(obstacles):return
        if any(road.distance(b['shape'])<road_width/2 for b in blocks):return
        for item in blocks:
            if item['type']!='berm' and road.distance(item['shape'])>cfg['access']:return
        # Include the full berm and buffered road caps in a conservative runoff allowance.
        area_needed=max(area(pond),cfg['storm']*(sum(b['shape'].area for b in blocks)+road.buffer(road_width/2).area)*1.12)
        side=math.sqrt(area_needed)
        basin=box(west,y0+2,west+side,y0+2+side)
        if not boundary.contains(basin) or basin.intersects(obstacles) or basin.distance(road)<road_width:return
        if any(basin.intersects(b['shape']) for b in blocks):return
        blocks.append(solid(pond,basin,0.))
        reports=[]
        for phase,cap in [(1,cfg['stage']),(2,cfg['cap'])]:
            built=[b for b in blocks if b['phase']<=phase]
            paths=[n for n in nets if n['phase']<=phase]
            cost=sum(LineString(n['geom']).length*weights['mv_cable_length' if n['type']=='mv_power' else 'road_length'] for n in paths)
            if cost>cap:return
            for n in paths:
                if n['type']=='mv_power' and any(LineString(n['geom']).crosses(b['shape']) for b in built if b['phase']!=n['phase']):return
            receptors=[r['point'] for r in site['receptors']]
            if any(not screened(r,blocks[0],cfg['eye'],built) for r in receptors):return
            peak=max(pressure(r,built) for r in receptors)
            if peak>cfg['sound']:return
            reports.append(dict(phase=phase,cost=round(cost,3),headroom=round(cap-cost,3),sound=round(peak,3)))
        graph=dict(nodes=[b['id'] for b in blocks]+['POI'],edges=edges)
        return dict(items=blocks,network=dict(networks=nets,graph=graph),stages=reports)
    candidates=[]
    for delta,depth,width,skew in product((0.,2.,4.,6.),(20.,24.,28.),(3.5,5.),(.85,1.,1.16)):
        cand=plan(block_floor+pad+delta,depth,width,skew)
        if cand:candidates.append(cand)
    return sorted(candidates,key=lambda c:c['stages'][-1]['cost'])
