"""Minimal IFC4 swept-solid writer, with direct world coordinates in metres."""
import json,hashlib,math
def enc(s):
    return "'"+str(s).replace("'","''")+"'"
def num(x):
    if not math.isfinite(x):raise ValueError('non-finite length')
    return f'{x:.8f}'
def serialize(design):
    alphabet="0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
    seq=[]
    def gid(label):
        uid=int.from_bytes(hashlib.sha256(('campus-v1/'+label).encode()).digest()[:16],'big')
        return enc(''.join(alphabet[(uid>>(6*i))&63] for i in range(21,-1,-1)))
    def make(typ,*vals):
        ref=f'#{len(seq)+1}'
        seq.append(ref+'=IFC'+typ.upper()+'('+','.join(vals)+');')
        return ref
    group=lambda refs:'('+','.join(refs)+')'
    def point(*v):return make('CartesianPoint',group(map(num,v)))
    up=make('Direction','(0.,0.,1.)')
    axis=make('Direction','(1.,0.,0.)')
    def basis(z):return make('Axis2Placement3D',point(0,0,z),up,axis)
    origin=basis(0)
    ctx=make('GeometricRepresentationContext','$',enc('Model'),'3','1.E-06',origin,'$')
    units=make('UnitAssignment',group([make('SIUnit','*','.'+dim+'UNIT.','$','.'+u+'E.') for dim,u in
                                                 [('LENGTH','METR'),('AREA','SQUARE_METR'),('VOLUME','CUBIC_METR')]]))
    project=make('Project',gid('Project'),'$',enc('Campus'),'$','$','$','$',group([ctx]),units)
    site=make('Site',gid('Site'),'$',enc('Campus site'),*['$']*11)
    def relate(parent,items):
        make('RelAggregates',gid('aggregate'+parent),'$','$','$',parent,group(items))
    relate(project,[site])
    def pset(obj,label,props):
        members=[make('PropertySingleValue',enc(k),'$',v,'$') for k,v in props.items()]
        key=label+obj
        propset=make('PropertySet',gid(key),'$',enc(label),'$',group(members))
        make('RelDefinesByProperties',gid('rel'+key),'$','$','$',group([obj]),propset)
    built=[]
    for block in design['items']:
        name=block['id'];shape=block['shape'];height=block['height']
        coords=[point(x,y) for x,y in list(shape.exterior.coords)[:-1]]
        ring=make('Polyline',group(coords+coords[:1]))
        profile=make('ArbitraryClosedProfileDef','.AREA.','$',ring)
        frame=origin if height>0 else basis(-.4)
        solid=make('ExtrudedAreaSolid',profile,frame,up,num(height if height else .4))
        rep=make('ShapeRepresentation',ctx,enc('Body'),enc('SweptSolid'),group([solid]))
        body=make('ProductDefinitionShape','$','$',group([rep]))
        b=make('Building',gid('building'+name),'$',enc(name),'$','$','$',body,'$','.ELEMENT.','$','$','$')
        built.append(b)
        props=dict(LayoutId='IFCTEXT('+enc(name)+')',LayoutType='IFCTEXT('+enc(block['type'])+')',
                   Phase='IFCINTEGER('+str(int(block['phase']))+')')
        levels=block['levels']
        if levels:
            storeys=[]
            for i in range(levels):
                tag=name+'-'+str(i+1)
                storeys.append(make('BuildingStorey',gid('level'+tag),'$',enc(tag),'$','$','$','$','$','.ELEMENT.',num(i*height/levels)))
            relate(b,storeys)
            props['GrossFloorAreaM2']='IFCREAL('+num(shape.area*levels)+')'
        pset(b,'DCD_Layout',props)
    relate(site,built)
    payload=json.dumps(design['network'],separators=(',',':'),allow_nan=False)
    pset(site,'DCD_Networks',dict(json='IFCTEXT('+enc(payload)+')'))
    header="""ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('ViewDefinition[DesignTransferView]'),'2;1');
FILE_NAME('model.ifc','2026-12-26T00:00:00',('Field Recheck'),('Independent'),'STEP','Field Recheck','');
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;"""
    return (header+'\n'+'\n'.join(seq)+'\nENDSEC;\nEND-ISO-10303-21;\n').encode('ascii')
