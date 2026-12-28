"""Read the issued schedules, enforce keys, units, precedence, revision and scope."""
from pathlib import Path
import csv,re,math
def rows(f):
    with open(f,encoding='utf-8-sig',newline='') as f:
        return [{k:float(v) if re.fullmatch(r'-?\d+(\.\d+)?',v) and k not in ('clause',) else v for k,v in r.items()} for r in csv.DictReader(f)]
def idx(records,key):
    x={r[key]:r for r in records}
    if len(x)!=len(records):raise ValueError('Duplicate keys')
    return x
def table(f,k):return idx(rows(f),k)
class Job:
    def __init__(self):
        self.handover=Path('handover/instruction_to_engineer.md').read_text()
        self.twp=Path('rules/TWP-09_temporary_works_procedure.md').read_text()
        assert 'revision C' in self.twp[:100] and 'supersedes revision B' in self.twp[:160]
        self.limit=table('rules/TWP-09_parameters.csv','parameter')
        for r in self.limit.values():
            if not re.search(r'^'+re.escape(r['clause'])+r'\s',self.twp,re.M):raise ValueError('No governing clause')
        self.p={k:r['value'] for k,r in self.limit.items()}
        self.work=table('programme/zone_work_schedule.csv','zone_lift')
        self.act=table('programme/activity_list.csv','activity_id')
        self.stages={i:{} for i in self.work}
        self.links=set()
        for k,r in self.act.items():
            i=r['zone_lift']
            assert r['activity_type'] not in self.stages[i]
            self.stages[i][r['activity_type']]=r
            assert r['zone']==self.work[i]['zone'] and r['level']==self.work[i]['level']
            assert r['duration_days']>0 and int(r['duration_days'])==r['duration_days'] and r['crane_hours']>=0
            for pred in r['predecessors'].split(';'):
                if pred.strip():
                    assert pred.strip() in self.act
                    self.links.add((pred.strip(),k))
        assert self.links=={(r['predecessor'],r['successor']) for r in rows('programme/precedence_index.csv')}
        self.z=table('model/zone_schedule.csv','zone_id')
        self.lv=table('model/storey_schedule.csv','level_id')
        self.slab={(r['level'],r['zone']):r for r in rows('model/slab_schedule.csv')}
        self.occupied={k for k,r in table('site/existing_occupation.csv','zone_lift').items() if r['space_below_in_use']=='yes'}
        self.mixes=table('catalogue/concrete_mix_schedule.csv','mix_id')
        self.space=[r['spacing_ft'] for r in rows('catalogue/shoring_grid_options.csv')]
        self.shores=table('catalogue/shoring_catalogue.csv','post_type')
        self.comp=table('catalogue/scaffold_components.csv','component')
        self.system=table('catalogue/scaffold_catalogue.csv','system')
        self.duties=table('catalogue/scaffold_duty_classes.csv','duty_class')
        self.positions=table('site/crane_standing_positions.csv','position_id')
        self.chart=sorted((r['radius_ft'],r['rated_capacity_lb']) for r in rows('site/crane_chart.csv'))
        self.line,=rows('site/overhead_services.csv')
        self.clear=next(r['min_clearance_ft'] for r in rows('site/power_line_clearance_table_A.csv') if self.line['nominal_voltage_kv']<=float(re.findall(r'\d+',r['voltage_band_kv'])[-1]))
        assert self.clear==self.p['table_a_min_approach_ft'] and self.line['insulated']=='no'
        self.order=sorted(self.lv,key=lambda x:self.lv[x]['index'])
        self.loc={(r['level'],r['zone']):i for i,r in self.work.items()}
        self.earlier={}
        self.cores=set()
        for i,w in self.work.items():
            l,z=w['level'],w['zone']
            slab=self.slab[l,z]; zone=self.z[z]
            assert abs(slab['area_sf']-w['area_sf'])<.11 and abs(zone['area_sf']-w['area_sf'])<.11
            assert self.lv[l]['height_above_grade_ft']==w['scaffold_height_ft']
            assert self.lv[l]['clear_height_ft']==w['clear_height_ft']
            assert slab['mix_id']==w['mix_id'] and self.mixes[w['mix_id']]['full_strength_days']==self.p['full_strength_days']
            assert set(self.stages[i])==set('COL SCAF SHOR RBAR POUR STRK SCST'.split())
            prior=self.lv[l]['supported_by']
            self.earlier[i]=self.loc.get((prior,z))
            if l!=self.order[0]:assert self.earlier[i]
            if zone['stair_core']=='yes':self.cores.add(i)
        self.pre={k:set() for k in self.work}
        for h,k in self.links:
            i,j=[self.act[n]['zone_lift'] for n in (h,k)]
            if i!=j:self.pre[j].add(i)
        from frame_geometry import envelopes
        envelopes(self)
if __name__=='__main__':
    x=Job()
    print(len(x.work),len(x.links),len(x.cores))

