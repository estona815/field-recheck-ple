"""Generate alternatives in memory. Reopen and check every archive before offering it."""
from pathlib import Path
import sys,json
from lift_plan import Job
from sequence_search import alternatives
from lift_report import report
from lift_replay import replay
def prepare(j):
    pool=[]
    for metrics,plan in alternatives(j):
        raw=report(j,metrics,plan)
        proof=replay(j,raw)
        assert proof['checked']==metrics
        stock_left = j.p["shoring_stock_sf"]-metrics["peak"]["shoring_stock_sf"]
        crane_left = j.p["crane_shift_hours"]-metrics["peak"]["crane_shift_hours"]
        if stock_left + 1e-7 < j.p["shoring_stock_sf"]*.01 or crane_left + 1e-7 < .5:
            raise ValueError("Planning reserves lost in replay")
        option=dict(stock_left_sf=round(stock_left,3),finish=metrics['last_activity'],last_release=metrics['last_reshore'],
            time_cost=metrics['sum_finishes']*j.p['programme_day_cost_units'],
            crane_hours_left=round(j.p['crane_shift_hours']-metrics['peak']['crane_shift_hours'],3))
        pool.append((option,raw,proof))
    return pool
if __name__=='__main__':
    root=Path(__file__).resolve().parent
    proposals=prepare(Job())
    print('OPTIONS '+json.dumps([r[0] for r in proposals]))
    for i,(opts,raw,proof) in enumerate(proposals):
        with (root/f'plan{i}.zip').open('xb') as f:f.write(raw)
        print('VERIFIED',i,proof['activities'],proof['links'],proof['sha256'])
