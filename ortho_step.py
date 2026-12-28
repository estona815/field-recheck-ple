"""Narrow STEP reader for unrotated vertical IFC extrusions in millimetres."""
import re
import numpy as np
from pathlib import Path
class Product:
    def __init__(self,k,v,owner):
        self.kind=k
        text=re.findall(r"'([^']*)'",v)
        self.Name,self.Description=text[1:3]
        refs=owner.references(v);pos,rep=refs[-2:]
        self.translation=owner.offset(pos)
        shape,=owner.links(rep,'IFCPRODUCTDEFINITIONSHAPE')
        body=owner.links(shape,'IFCSHAPEREPRESENTATION')[-1]
        expr=owner.body(body,'IFCEXTRUDEDAREASOLID')
        contour,base,direction=owner.references(expr)
        assert owner.vector(direction)==(0,0,1) and np.allclose(owner.axis(base)[:2],0)
        self.depth=round(float(expr.split(',')[-1])/304.8,6)
        paths=owner.references(owner.body(contour,'IFCARBITRARYCLOSEDPROFILEDEF','IFCARBITRARYPROFILEDEFWITHVOIDS'))
        def points(i):
            p=np.array([owner.point(n) for n in owner.links(i,'IFCPOLYLINE')])
            assert np.allclose(p[0],p[-1]) and np.allclose(self.translation[:2],0)
            return np.round(p/304.8,6)
        self.outer=points(paths[0]);self.holes=[points(i) for i in paths[1:]]
class File:
    def __init__(self,path):
        text=Path(path).read_text()
        assert '.LENGTHUNIT.,.MILLI.,.METRE.' in text
        self.rows={int(k):(kind,v) for k,kind,v in re.findall(r'^#(\d+)=(IFC\w+)\((.*)\);',text,re.M)}
        self.items={k:Product(kind,v,self) for k,(kind,v) in self.rows.items() if kind in ('IFCWALL','IFCSLAB','IFCOPENINGELEMENT')}
        for kind,v in self.rows.values():
            if kind=='IFCRELVOIDSELEMENT':
                outer,hole=self.references(v)[-2:]
                self.items[hole].parent=self.items[outer]
    def body(self,n,*kind):
        cls,v=self.rows[n];assert cls in kind
        return v
    def references(self,v):return list(map(int,re.findall(r'#(\d+)',re.sub("'[^']*'",'',v))))
    def links(self,n,kind):return self.references(self.body(n,kind))
    def point(self,n):return tuple(map(float,self.body(n,'IFCCARTESIANPOINT').strip('()').split(',')))
    def vector(self,n):return tuple(map(float,self.body(n,'IFCDIRECTION').strip('()').split(',')))
    def axis(self,n):
        p,*axes=self.links(n,'IFCAXIS2PLACEMENT3D')
        assert all(self.vector(t)==u for t,u in zip(axes,[(0,0,1),(1,0,0)]))
        return np.asarray(self.point(p))
    def offset(self,pos,depth=0):
        assert depth<12
        parents=self.links(pos,'IFCLOCALPLACEMENT')
        return self.axis(parents[-1])+(0 if len(parents)==1 else self.offset(parents[0],depth+1))
    def by_type(self,kind):return [r for r in self.items.values() if r.kind==kind.upper()]
def profile(product):return product.outer,product.depth,product.holes
