"""Produce a deterministic IFC4 file. Explicit Cartesian coordinates below are project mm.
All local origins are footprint centres at the base. Rectangular sections follow the global
axes unless the face is reversed. No placement matrix API is used.
"""
import sys, uuid, json
from pathlib import Path
import ifcopenshell as ifc

TYPES={
'Rack':('Furniture','USERDEFINED'),
'Column':('Column','COLUMN'),
'CRAH':('UnitaryEquipment','AIRCONDITIONINGUNIT'),
'PDU':('ElectricDistributionBoard','DISTRIBUTIONBOARD'),
'Sprinkler':('FireSuppressionTerminal','SPRINKLER'),
'ContainmentDoor':('Door','DOOR'),
'ContainmentRoof':('Plate','USERDEFINED'),
'AccessFloor':('Slab','FLOOR'),
'CableTray':('CableCarrierSegment','CABLETRAYSEGMENT'),
'Busway':('CableSegment','BUSBARSEGMENT'),
'ChilledWater':('PipeSegment','RIGIDSEGMENT')}
def build(data,path):
    project_name='Hall coordination'
    f=ifc.file(schema='IFC4')
    f.header.file_name.name='model.ifc'
    f.header.file_name.time_stamp='2000-01-01T00:00:00'
    c=f.create_entity
    def root(cls,key,**kw):
        guid=ifc.guid.compress(uuid.uuid5(uuid.NAMESPACE_URL,project_name+'/'+cls+'/'+key).hex)
        return c('Ifc'+cls,GlobalId=guid,**kw)
    def pt(*p):return c('IfcCartesianPoint',tuple(map(float,p)))
    def direct(*p):return c('IfcDirection',tuple(map(float,p)))
    def axis(x=0,y=0,z=0,facing=1):
        return c('IfcAxis2Placement3D',pt(x,y,z),direct(0,0,1),direct(facing,0,0))
    def place(base,*a):return c('IfcLocalPlacement',base,axis(*a))
    def unit(kind,name,prefix=None):return c('IfcSIUnit',UnitType=kind+'UNIT',Name=name,Prefix=prefix)
    units=c('IfcUnitAssignment',[unit('LENGTH','METRE','MILLI'),unit('AREA','SQUARE_METRE'),unit('VOLUME','CUBIC_METRE'),unit('PLANEANGLE','RADIAN')])
    world=c('IfcGeometricRepresentationContext',None,'Model',3,1.e-5,axis(),direct(0,1))
    project=root('Project','0',Name=project_name,RepresentationContexts=[world],UnitsInContext=units)
    parent=project;base=None
    for cls,name in [('Site','Site'),('Building','Data centre'),('BuildingStorey','Finished floor')]:
        base=place(base)
        obj=root(cls,name,Name=name,CompositionType='ELEMENT',ObjectPlacement=base)
        root('RelAggregates',cls,RelatingObject=parent,RelatedObjects=[obj])
        parent=obj
    parent.Elevation=0.
    def pset(obj,name,values):
        props=[]
        for k,v in sorted(values.items()):
            typ='IfcInteger' if isinstance(v,int) else 'IfcReal' if isinstance(v,float) else 'IfcLabel'
            props.append(c('IfcPropertySingleValue',k,None,c(typ,v),None))
        key=obj.Tag+'-'+name
        ps=root('PropertySet',key,Name='Pset_DCM_'+name,HasProperties=props)
        root('RelDefinesByProperties',key,RelatedObjects=[obj],RelatingPropertyDefinition=ps)
    things=[];routes=[]
    W,H,nx,ny=data['bounds']
    floor=['AccessFloor','RAF',W/2,H/2,-35,W,H,35,1,dict(Module_mm=600)]
    for k,tag,x,y,z,w,d,h,front,more in [floor]+data['solids']:
        direction=direct(0,0,1);height=h;start=axis()
        if k=='AccessFloor' and nx<W:
            points=[(0,0),(W,0),(W,ny),(nx,ny),(nx,H),(0,H),(0,0)]
            poly=c('IfcPolyline',[pt(a-x,b-y) for a,b in points])
            prof=c('IfcArbitraryClosedProfileDef','AREA',None,poly)
        elif k in ('ChilledWater','Sprinkler'):
            if k=='ChilledWater':
                along=more['Axis']=='X'
                height=w if along else d
                start=c('IfcAxis2Placement3D',pt(-w/2 if along else 0,0 if along else -d/2,h/2),
                    direct(1,0,0) if along else direct(0,1,0),direct(0,0,1))
            prof=c('IfcCircleProfileDef','AREA',None,None,float(h/2 if k=='ChilledWater' else w/2))
        else:
            prof=c('IfcRectangleProfileDef','AREA',None,None,float(w),float(d))
        solid=c('IfcExtrudedAreaSolid',prof,start,direction,float(height))
        rep=c('IfcShapeRepresentation',world,'Body','SweptSolid',[solid])
        product=c('IfcProductDefinitionShape',None,None,[rep])
        cls,ty=TYPES[k]
        obj=root(cls,tag,Name=tag,ObjectType=k,PredefinedType=ty,Tag=tag,
            ObjectPlacement=place(base,x,y,z,front),Representation=product)
        values=dict(Tag=tag,Width_mm=w,Depth_mm=d,Height_mm=h,BaseZ_mm=z,**more)
        if k in ('Rack','CRAH','PDU'):values.update(Facing='NORTH' if front==1 else 'SOUTH')
        if k=='Sprinkler':values.update(DeflectorZ_mm=z)
        if k=='ContainmentDoor':obj.OverallHeight=float(h);obj.OverallWidth=float(d)
        pset(obj,k,values)
        if 'Service' in more:
            pset(obj,'Route',dict(more,Kind=k))
            routes.append((k,obj,((x-w/2,x+w/2),(y-d/2,y+d/2),(z,z+h))))
        things.append(obj)
    root('RelContainedInSpatialStructure','Hall',RelatedElements=things,RelatingStructure=parent)
    for i,(k,obj,b) in enumerate(routes):
        for l,other,t in routes[:i]:
            if k==l and max(max(a-c,d-e) for (a,e),(d,c) in zip(b,t))<1.e-5:
                root('RelConnectsElements',obj.Tag+'-'+other.Tag,RelatingElement=other,RelatedElement=obj)
    path.parent.mkdir(exist_ok=True,parents=True)
    bus=[a[-1]['Length_mm'] for a in data['solids'] if a[0]=='Busway']
    log={
        'A-101':'600 mm datum. Rows split at the transverse aisle. Columns excluded from occupied bays.',
        'A-301':'FFL at 0 mm. Tray, busway and chilled water either below the 35 mm access floor or entirely above 2600 mm.',
        'A-601':'Racks 42U, 2000 mm high, 600/800 wide and 1070/1200 deep. PDU 762 x 813 x 1959, flush to front.',
        'A-602':'Containment starts at 2000 mm, 55.5 mm roof, 60 mm doors. Service widths 683/128 mm, heights 127/147 mm.',
        'M-101':'114.3 mm OD steel plus 25.4 mm insulation per side, jacket modelled as the clash envelope.',
        'E-101':'300 mm tray separation. PDU dedicated space 1800 mm. Supports not included. Maximum busway straight run without modelled support: %.1f mm. Provide supports at <= 1500 mm.'%max(bus),
        'F-101':'Ceiling deflector 25.4 mm below soffit, 460 mm reserved. Aisle deflectors at 1890 mm.',
    }
    with (path.parent/'reconciliation.json').open('w',encoding='utf-8') as notes:
        json.dump(log,notes,indent=2)
    f.write(str(path))

def verify(path):
    import ifcopenshell.validate
    log=ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(str(path),log,express_rules=True)
    if log.statements:raise ValueError([(t['level'],t['message'][:220]) for t in log.statements[:4]])
    read=ifc.open(str(path))
    print('IFC4 verified',len(read.by_type('IfcElement')))

