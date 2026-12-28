"""Version the simulation deliverable entirely from the participant workspace."""
from water_register import *
def procedure(root,data,opt,tables,res):
    c,p,b=opt['check'],opt['plan'],opt['buffer']
    sites=circuits(root)['circuits'];plant=source(root)['plant']
    tests=csv.DictReader(next(root.glob('commissioning/CX-02*')).read_text().splitlines())
    missing=[];ok=[]
    for j in tests:
        k,=[a for a,z in sites.items() if sorted(z['ties'])==sorted(s.strip() for s in j['circuit_tie_in'].split('/'))]
        (missing if data[k]['needs_hydro'] else ok).append(k+' '+j['chart_record'])
    text=f"""# Closed PCW | proposed turnover sequence
Design exercise for a simulated installation. No witnessed readings, contractor releases or site certification are implied. Stop at every failed gate. The commissioning authority must confirm actual supply, equipment, personnel and disposal before use.

## Basis for release
Use only approved construction sheets and M-601/602/603 Rev C. The earlier M-PID-103 Rev A is superseded. Resolve each title and pair of tie-ins in drawing space. Reject roof flashing correspondence, domestic pumps and air-cooled chiller submittal as other scopes. Exclude the cancelled 2005 water manual in favor of UFC 3-230-13 (2023). Apply closed-system paragraphs and only the suspension, cleaning and film provisions invoked by 23 25 16. Program text controls over Table 6-2. Do not use a tower maintenance table for film formation. Use DOE-HDBK-1012/3-92 for hydraulics. The POTW connection has no direct discharge right under 40 CFR 122.

CX-02 alone overstates completion. Missing pressure chart evidence for {', '.join(missing)} means these tests are outstanding under 01 91 13 §1.3. Log a deficiency for each and close with calibrated records and witness signoff before functional testing. Preserve accepted chart pairs {', '.join(ok)}. Do not retest these. Inspect and isolate, lock out and verify boundaries, remove debris, fill slowly, vent high points, check relief and restrain hoses. Use a dedicated hydrostatic test pump, never the circulating skids. Verify the weakest rating including temporary components (150 psig). Test with water at 127.5 psig for 120 min without pressure loss or visible leakage. Isolate, depressurize safely and log the result. Stop for any missing witness, leak, damage or rating conflict.

## Circuits and margins
Inside area times length times count gives pipe volume. Vf includes equipment left in the path. Vs adds all isolated hold-up. Use the greater of 3.28 ft/s and the class minimum even where the plate assembly is bypassed. Divide flow among parallel legs. Calculate Darcy friction with iterated Colebrook at 68 F, roughness per 23 21 16, equivalent fitting length and single-leg mains only. Add static lift, retained device drops at actual flow, and each skid's own 300 ft hose and 40 mesh basket drop. Interpolate within each published curve. Commission with clean screens and confirm dirty-screen differential and actual operating point before proceeding. No allowance for a plugged basket.

|Circuit|Drawing and limits|Vf / Vs (gal)|Slowest segment|gpm|Head needed / available (ft)|Rinses|Predicted uS/cm|
|---|---|---:|---|---:|---:|---:|---:|"""
    notes=[];margins=[]
    for k,r in data.items():
        v=sites[k];u=p['assignments'][k];q=r['duty']
        text+=f"\n|{k}|{v['sheet']} {' / '.join(v['ties'])}|{r['vf']:.2f} / {r['vs']:.2f}|{q['limiting_line']}|{q['flow_gpm']:.1f}|{u['need']:.3f} / {u['avail']:.3f}|{r['cycles']}|{r['conductivity']:.3f}|"
        for tag in q['retained']:
            a=plant[tag];dp=float(a['F'])*(q['flow_gpm']/float(a['G']))**2
            notes.append(f"{k} {tag} at {dp:.3f}/{a['H']} ft, 68/{a['I']} F and 380/{a['J']} micron.")
        risk=res['limits_fraction'][k];bind=min(risk,key=risk.get)
        label={'discharge':'discharge volume cap','head':'skid capability','power':'temporary power',
               'rinse':'rinse adequacy','water':'water budget'}[bind]
        service=u['service']
        drops=', '.join(f"{tag} {info['dp']:.2f}/{info['limit']:.0f} ft" for tag,info in service['equipment'].items())
        notes.append(f"At turnover {k} uses {service['flow']:.2f} gpm with {service['need']:.2f} ft required of {service['avail']:.2f} ft available. Device drops {drops}.")
        margins.append(f"GOVERNING CONSTRAINT {k}: {label} (margin {risk[bind]:.8f})")
    text+="""

Fractional room is one minus demand divided by capacity. Compare limiting pump head, final conductivity vs 676.5 uS/cm, cumulative sanitary volume vs permit, peak fraction of combined daily supply on draw days, and coincident panel load. All five values per circuit are in resources.json.

"""+'\n\n'.join(margins)+"""

## Site controls and sequence
Mobilize at hour zero. SI-05 delays FS-1200-A to hour 48. Only FS-600-A/B are available earlier. SI-04 overrides normal metered supply on days 2, 3 and 6. Observe 31,000 / 31,000 / 0 gallons respectively plus up to 30,000 potable delivered each day. Check E-701 against SW-04 before connecting a skid. One attended line at a time, relief personnel by shift. Release equipment on unattended holds. Never count idle gaps toward contact. Log actual duties, spools, screen mesh, water quality, doses, times and waste manifests in CX-03. Verify TM-1/2/3/4 by days 6/22/44/47.

Fit all scheduled temporary bypass spools for construction flushing, cleaning and rinsing. Protect the plate packs and cold plates from debris. VD-03's rated 46 ft is distinct from the 58 ft limit. Keep chlorinated solvents and incompatible acids away from nitrile. Provide fine filtration at 50 micron or finer before reinstatement. After full bypass removal use the separate reduced service duties for filling. Limit each reinstated device to 90% of its rated differential ceiling and reserve 15 ft for ancillary losses. Verify actual differential before opening each device. Confirm filtration losses against available head before transfer. Retained and reinstated equipment demand/limit: """+' '.join(notes)+f"""

Flush one full volume at scheduled flow, sample debris and repeat only under a revised balance if needed. Circulate the appropriate cleaner on the full Vs basis with PD-45 at 4.5 ppm active for 24 occupied hours. Use neutral CL-210 for wetted aluminium or galvanized material, including the fill train confirmed by RFI-022. VD-04 excludes dry aluminium fins from the wetted path. The other circuits use CL-100. Isolate aluminium cold plates from all construction cleaning. Drain and clean strainers at each drain. Do not use the as-shipped pH for a spent bath.

Rinse using 615 + (spent minus 615) times exp(-eta times n), eta 0.45 for coil or cold plate banks and 0.62 otherwise. Transfer one receiver displacement only after the donor passes. Use a dedicated clean portable holding tank, confirm identity and quality again, and protect against backflow. Transfers in order: {', '.join(k+' to '+v for k,v in p['transfer'].items())}. Leave the last fill standing. Before sampling circulate at least 30 minutes and sample the circulating return. Match clarity and suspended solids below 1 mg/L, require conductivity within 10% and control pH to 7.5–7.9 within both 7.6 plus or minus 0.3 and the absolute window. Record measured results. Repeat failed gates only after rechecking water and discharge limits.

Apply the closed-loop polysilicate programme throughout. High chloride plus sulfate (860 mg/L combined) and wet aluminium favor avoiding alkaline nitrite service. Molybdate would add a restricted waste constituent. Confirm raw hardness 288 mg/L as CaCO3 and soften treatment makeup above the 250 threshold. Use unblended SV-2 water below 20 mg/L for the final fresh displacement and top-up. Reserve SF-1 at most {b['max_per_day']} gal/day on a zero residual hardness basis within {b['capacity_grains']:.0f} grains between overnight regenerations. Verify clean covered storage for at least {math.ceil(b['peak_buffer'])} gal separately from cascade and waste tanks, turnover quality and site space before mobilisation. The supplemental stock ledger reconciles actual production and withdrawal. Bill at allocated activity time under §3.9 and take no advance-production credit. Recheck residual hardness and conductivity in the mixed loop before passivation. Obtain approval for remedial softening if the mixed water fails.

Use 42 ppm SiO2 for film formation, plus 10 ppm TTA where copper is wetted. Interpret the time unit in the TTA dosage cell of Table 5-14 as a typographical issue, using the active concentration basis and separate 14–21 day film column. Verify with the engineer. Form the film for 336 occupied hours. Monitor residual and pH while isolated. Retain and top up to Vs, adjusting to 85 ppm and 11 ppm TTA where applicable. Report absolute residuals and incremental quantities on Vs per §3.8, verify by assay and correct for background silica. The pH target for both stages is 7.5–7.9. Circulate 30 minutes after charge and again after final fill, sampling during circulation. Check treatment monthly. Require undetectable sulfate-reducing bacteria. Reject a total aerobic count at or above 1000 CFU/mL, including equality. Document screen removal before TM-4 turnover and restore service boundaries after acceptance.

## Disposal and costs
SW-03 Rev B §2 supersedes 540,000 gal in the original permit and RFI-031. §3 retains the local limits. Confirm active permit dates, through 31 December 2026, before any discharge. Hold and sample each batch before release. No release to storm drains, the creek or surface water. Record volume, route, pH and temperature for every event. Release only conforming batches to metered MH-14 with pH 6–9, temperature at most 104 F, total Mo at most 0.5, Zn and Cu each at most 1 and TSS at most 300 mg/L. Reject fire, explosion, obstruction, oil, corrosive, toxic gas, slug, heat, interference and pass-through hazards under 40 CFR 403.5, including heat raising the POTW above 40 C. Never dilute to comply. Send metal-bearing spent cleaners AND the complete associated rinses by permitted vacuum tanker from the yard pad. Conservatively assume the spent metals concentration at the start of every such rinse. Only transfer tested, compliant final effluent. Any other off-spec or excess batch must be hauled and repriced before proceeding. These are design assumptions, not test certificates.

Scheduled draw {c['draw_gal']:.3f} gal, sewer {c['sewer_gal']:.3f} gal, haul {c['haul_gal']:.3f} gal and retained {sum(z['vs'] for z in data.values()):.3f} gal. Finish hour {c['end_h']:.5f}. Count {c['crew_shifts']} engaged shifts and {c['unit_days']} hired unit-days. Apportion by attended hours and hours held respectively. Price all supply at the blended rate and all dosing rows in whole packs, including advance orders. Provide test pump, temporary transfer storage and fine filtration in mobilisation. Total scoped cost USD {res['cost']['total_usd']:.2f}. No global optimality claim.

## Hazard communication and emergency hold points
Under 29 CFR 1910.1200(e) maintain a written hazard communication program and chemical inventory by product identifier, covering nonroutine work, unlabeled pipes, contractors and other employers' access to SDS, labels and protective measures. Under (f) preserve shipped labels and identify workplace containers and transfers. Verify product identifier, signal word, hazard statements, pictograms, precautionary statements and supplier contact. Never use unmarked containers. Under (g) obtain complete current 16-section safety data sheets for every product, accessible each shift without barriers and with backup. VD-07 excerpts alone do not discharge this duty. Under (h) train workers before initial assignment and new hazards on detection, exposure routes, health and physical hazards, labels, SDS access, preventive controls, safe transfer and emergency action. Document attendance.

### Product safety data sheet register
The VD-07 safety data sheet (SDS) extracts identify the following products. Require complete supplier sheets in the field book and at each use location.

- CL-100 SDS sections 2, 4 and 8. DANGER. Alkaline cleaner. Skin corrosion 1B and serious eye damage 1.
- CL-210 SDS sections 2, 4 and 8. DANGER. Neutral cleaner. Skin corrosion 1B and serious eye damage 1.
- PS-330 SDS sections 2, 4 and 8. WARNING. Polysilicate inhibitor. Eye irritation 2A.
- TA-90 SDS sections 2, 4 and 8. WARNING. Tolyltriazole solution. Eye irritation 2A.
- PD-45 SDS sections 2, 4 and 8. WARNING. Polyacrylate dispersant. Eye irritation 2A.

### Common precautions
For every listed product use the following protections. Verify containment, compatible segregation, ventilation, chemical-resistant gloves and apron, splash goggles and face shield. Confirm functional emergency eyewash and quick-drench shower within 10 seconds. For eye exposure use immediate water flushing for at least 15 minutes per VD-07 and obtain emergency medical attention. For a spill stop work, isolate, warn others, protect drains and call trained responders per the full SDS and site plan. Verify real emergency contacts before release.
"""
    return text
def encoded(t):
    buf=io.StringIO(newline='')
    w=csv.DictWriter(buf,fieldnames=list(t[0]),lineterminator='\n')
    w.writeheader();w.writerows(t)
    return buf.getvalue().encode()
def make_zip(root,data,fleet,opt):
    sheets,res=compose(root,data,fleet,opt)
    sheets['constraint_register']=register(root,data,fleet,opt)
    docs={k+'.csv':encoded(t) for k,t in sheets.items()}
    docs['resources.json']=json.dumps(res,indent=2,sort_keys=True,allow_nan=False).encode()
    docs['MOP.md']=procedure(root,data,opt,sheets,res).encode()
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        for n,v in sorted(docs.items()):z.writestr(zipfile.ZipInfo(n),v)
    raw=b.getvalue()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.testzip() or len(z.namelist())!=7 or any(z.read(n)!=b for n,b in docs.items()):raise ValueError('bad ZIP')
    return raw
