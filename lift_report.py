"""Render the six-file simulation package from a selected feasible schedule."""
import io,json,csv,zipfile
from lift_register import register
from access_geometry import access_note
from frame_geometry import schedule_note
from lift_design import design
from lift_plan import block,resources
def tab(records):
    f=io.StringIO(newline='')
    w=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(records)
    return f.getvalue()
def report(j,stats,plan):
    data=dict(designer='Field Recheck simulation | qualified designer review pending',
              drawing_reference='FR-TW-01 / method study / hold for qualified review',zone_lifts={})
    activity=[];stability=[];occupancy=[];matrix=[]
    for i,start in sorted(plan.items(),key=lambda x:(x[1],x[0])):
        w=j.work[i]
        tw,check=design(j,i,start)
        stability.append(check);data['zone_lifts'][i]=tw
        deck=tw['scaffold'];post=tw['shoring'];crane=tw['crane']
        spans,end,full,_=block(j,i)
        hours=0
        for k,(a,b) in spans.items():
            r=j.stages[i][k];hours+=r['crane_hours']
            volume=w['area_sf']*w['clear_height_ft']
            if k in ('SCAF','SCST'):volume=w['face_length_ft']*deck['base_width_ft']*deck['height_ft']
            activity.append(dict(activity_id=r['activity_id'],zone=w['zone'],level=w['level'],activity_type=k,predecessors=r['predecessors'],
                duration_days=b-a,start_day=a+start,finish_day=b+start,crew=r['crew_type'],crane_hours=r['crane_hours'],workspace_volume_cf=round(volume,4)))
        occupancy.append(dict(zone_lift=i,zone=w['zone'],level=w['level'],occupied_from_day=start,occupied_to_day=start+end,
            shored_from_day=start+spans['SHOR'][0],shored_to_day=start+spans['STRK'][1],crane_hours_total=round(hours,5),laydown_units=int(w['laydown_units'])))
        plank=j.comp['PL-95']
        checks={'shore':(post['design_load_per_post_lb'],j.shores[post['post_type']]['rated_capacity_lb']),
                'pick':(w['heaviest_pick_lb'],crane['rated_capacity_lb']),
                'brace':(check['demand_lb'],check['capacity_lb']),
                'platform':(deck['planks_per_bay']*plank['weight_lb']+j.p['scaffold_capacity_factor']*deck['maximum_intended_load_lb'],deck['platform_capacity_lb']),
                'leg':(deck['design_reaction_lb'],j.system[deck['system']]['leg_ultimate_lb']),
                'bearing':(deck['bearing_pressure_psf'],j.p['allowable_bearing_psf'])}
        factor,name=min((1-d/c,n) for n,(d,c) in checks.items())
        assert factor>=0
        d,c=checks[name]
        matrix.append(f"| {i} | {name} | {d:.1f} | {c:.1f} | {factor:.2%} | {tw['reshore']['install_day']} | {tw['reshore']['remove_day']} |")
    activity.sort(key=lambda r:(r['start_day'],r['activity_id']))
    p=j.p
    resource_lines=[f"| {k.replace('_',' ')} | {stats['peak'][k]:g} | {p[k]:g} | {p[k]-stats['peak'][k]:.3f} |" for k in resources]
    note=f"""# Occupied frame extension · FR-TW-01

**Simulation only. Hold for qualified design review.** The engineering schedules govern quantities because the architectural exports cover only part of the columns. The handover identifies the issued activity list as current. TWP-09 revision C governs and supersedes revision B. The superseded revision A programme and the separate facade package have no authority for this sequence. Keep the current drawings and revisions at the jobsite. This study provides no professional sign-off.

## Sequence and load path

The schedule contains {len(activity)} activities in {len(plan)} zone-lifts. Every issued duration and predecessor is retained. Day zero starts the work. Finish days are exclusive. Crews set columns and erect access in separate work areas within a lift. Allow shoring only after both have finished. Do not start the next lift in that zone before the lower slab reaches full strength. Keep two exits unobstructed on each level. The site-wide calendar permits at most one shored stair zone and reserves crane hours evenly over each activity. Keep staged stock clear of exits, at least six feet from floor openings and within verified floor ratings. Hold floor storage until that rating is established.

Use the self-weight from the slab schedule with form weight and the live allowance for the placement method. Add a protective deck above occupied rooms. Check each square shore grid at its full tributary area. Count perimeter rows on both axes. Cross-brace every stage independently for the larger of construction wind and the notional fraction of supported vertical load. The design relies on no adjacent diaphragm.

Measure early-strike age from the end of placement. The mix schedule governs the waiting period. Confirm specified strength before striking. Install RS-16 reshores at {p['reshore_spacing_ft']:g} ft centres as original posts come out. Reserve both systems during the changeover. Retain reshoring until age {p['full_strength_days']:g} days and confirm the slab can carry all imposed loads before removal.

## Access and lift constraints

The simulated access package includes full bays, full planking with controlled joints, guardrails on all sides and ends, a stair tower with intermediate landings, and fall arrest. Check the nearest horizontal member for the first tie and subsequent intervals against the frame spacing. Include all loaded levels at once. The leg check splits each transverse reaction equally. It includes the peak plank reaction from longitudinal equilibrium, half the factored uniform live load per bay per level, half a frame stack, 300 lb for accessories and the ties. Review concentrated loads, splice bearing and eccentricity separately. Provide base plates on mud sills and verify foundation conditions. Bearing area is rounded up in square feet with a ten percent reserve target. Verify anchors, material allowances and load distribution before release.

Select a standing position for each lift by rated capacity at the centroid. Interpolate the issued chart and cap the inner range at the first chart rating pending confirmation. Repositioning and rigging need separate field review. Apply Option 3 to the uninsulated {j.line['nominal_voltage_kv']:g} kV line. Table A gives {j.clear:g} ft of minimum approach. Conduct the planning meeting, mark the boundary and set a range limiter for the whole moving envelope including rigging and load. A centroid check alone cannot establish the swept envelope.

## Calendar reserves

The last activity finishes on day {stats['last_activity']}. The last reshores come out on day {stats['last_reshore']}, leaving {int(p['programme_deadline_days'])-stats['last_reshore']} days to the contractual deadline.

I reserved 1% of the shoring stock and 0.50 crane hours per shift during the search. These are planning allowances. The limits below are the issued quantities. The programme component is {stats['sum_finishes']:,} zone-finish days × {p['programme_day_cost_units']:g} units per day = {stats['sum_finishes']*p['programme_day_cost_units']:,.2f} units. Temporary equipment costs are separate. Compare only replayed schedules meeting both planning allowances. With identical equipment quantities the lower programme cost takes priority. For equal prices compare release timing and resource margins.

| Site constraint | Peak | Limit | Reserve |
|---|---:|---:|---:|
"""+'\n'.join(resource_lines)+"""

"""+access_note(j,data['zone_lifts'],stats)+"""

## Governing capacity by zone and level

The smallest proportional margin governs among post, brace, pick, platform, leg and bearing checks. Demand and capacity are pounds except for bearing in psf. Margin equals unused capacity divided by capacity. Dates show the independent strength hold.

| Lift | Governing | Demand | Capacity | Margin | Reshore | Release |
|---|---|---:|---:|---:|---:|---:|
"""+'\n'.join(matrix)+"""

Derived schedules use the LivingBIM Dataset, As-designed and As-built Dataset for an Academic Building including BIM 3d models, Point Clouds, and Panoramic Images, DOI 10.5281/zenodo.17934615 under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This simulation adds sequencing, access, quantities and calculations.
"""
    note+='\n'+schedule_note(j,data['zone_lifts'],stats['peak']['scaffold_stock_ft'])+'\n'
    files={'construction_sequence.csv':tab(activity),'stability_check.csv':tab(stability),'occupancy_report.csv':tab(occupancy),
        'temporary_works.json':json.dumps(data,indent=2,allow_nan=False),'constraint_register.csv':tab(register(j,data['zone_lifts'])),'method_note.md':note}
    return pack(files)
def pack(files):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for k,v in sorted(files.items()):z.writestr(zipfile.ZipInfo(k),v,compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()
if __name__=='__main__':
    from lift_plan import Job,portfolio
    j=Job()
    for result in portfolio(j):print(len(report(j,*result)))
