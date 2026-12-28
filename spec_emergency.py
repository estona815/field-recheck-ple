"""Emergency-system schedule and coordinated project edits from project records.

The normal-source fault study is the separate source of UL 1008 ratings.
No measured frequency response is inferred from the voltage-only model.
"""
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile
import re
import spec_references as ref

import openpyxl
import pymupdf


GEN, ATS = "26 32 15", "26 36 23"
BOTH = GEN + ", " + ATS


def _file(root, pat):
    src, = root.glob(pat)
    return src


def _text(root, pat):
    path = _file(root, pat)
    if path.suffix.lower() == ".docx":
        with ZipFile(path) as z:
            tree = ElementTree.fromstring(z.read("word/document.xml"))
        text = " ".join(t.text or "" for t in tree.findall(".//{*}t"))
    else:
        with pymupdf.open(str(path)) as f:
            text = " ".join(p.get_text() for p in f)
    return " ".join(text.split())


def _read(root, pat, sheet):
    book = openpyxl.load_workbook(_file(root, pat), read_only=True, data_only=True)
    try:
        return [r for r in book[sheet].values if r[0] is not None][1:]
    finally:
        book.close()


def _values(text, regex):
    m = re.search(regex, text, re.I)
    if not m:
        raise ValueError(f"Missing specification input {regex!r}")
    return tuple(float(x) for x in m.groups())


def _inputs(root):
    engine = _text(root, "40_product_data/GEN-1*pdf")
    ies = _text(root, "01_owner/IES-26*Rev4.pdf")
    opr = _text(root, "01_owner/OPR*RevB.docx")
    gsb = _text(root, "40_studies/GSB*Rev1.pdf")
    glc = _read(root, "40_studies/GLC*.xlsx", "GLC-01")
    loads = _read(root, "40_studies/M-601*.xlsx", "Generator transfer loads")
    kw, kva = _values(engine, r"Rating, standby ([\d.]+) kW / ([\d.]+) kVA")
    pf, = _values(engine, r"Rated power factor ([\d.]+) lagging")
    x, base = _values(engine, r"saturated\) ([\d.]+) per unit on the ([\d.]+) kVA base")
    if base != kva or abs(kva*pf - kw) > .001:
        raise ValueError("GEN-1 alternator and power bases disagree")
    vd, band, seconds, hz = _values(
        ies, r"voltage dip must not exceed (\d+) percent.*?within (\d+) percent of rated voltage "
        r"within (\d+) seconds.*?frequency deviation must not exceed (\d+) percent")
    a, b = _values(gsb, r"t\(recovery, seconds\) = ([\d.]+) \+ ([\d.]+) x dip")
    delay, = _values(ies, r"standby switch transfers (\d+) seconds")
    restore, = _values(gsb, r"restores its loads within (\d+) seconds")
    min_hours, = _values(ies, r"10.2 On-site fuel: (\d+) hours")
    requested, = _values(opr, r"on-site fuel for (\d+) hours")
    noise, distance = _values(ies, r"Sound: (\d+) dBA maximum at (\d+) ft")
    test_hours, percent = _values(ies, r"Field test: (\d+)-hour resistive load bank test at (\d+) %")
    gen_years, ats_years = _values(opr, r"engine-generator set (\d+) years.*?automatic transfer switch (\d+) years")
    gen_training, ats_training = _values(opr, r"engine-generator set (\d+) hours.*?transfer switch (\d+) hours")
    nonlinear, = _values(str(glc[-1][-1]), r"nonlinear loads (\d+) %")
    desk, room = ref.annunciator(opr)
    ann = float(room)
    data = {r[0]: (r[2], float(r[4]), float(r[5])) for r in loads}
    if len(data) != len(loads) or data != {r[0]:(r[2],float(r[4]),float(r[6])) for r in glc[:-1]}:
        raise ValueError("Reconcile M-601 transfer tags or kVA against GLC-01")
    # Read the issued one-line text entities only, not DXF header/version metadata.
    drawing = _file(root, "30_drawings/E-601*RevC.dxf").read_text(encoding="utf-8-sig").splitlines()
    one = " ".join(v.strip() for k,v in zip(drawing[::2],drawing[1::2]) if k.strip()=="1")
    amps = dict(re.findall(r"(ATS-\w+)\s+AUTOMATIC TRANSFER SWITCH\s+480Y/277V\s+3PH\s+4W\s+(\d+)A BUS",one))
    switches = {int(re.search(r"\d+", r[3]).group()):r[2] for r in loads}
    for article, ident in switches.items():
        if ident not in amps or f"{ident} (ARTICLE {article}" not in one:
            raise ValueError(f"One-line and M-601 conflict at {ident}")
    life = [r[0] for r in loads if r[2]==switches[700]]
    optional = [r[0] for r in loads if r[2]==switches[702]]
    direct = [r[0] for r in loads if r[0] in optional and r[6]=="non-motor load"]
    machine = _read(root, "40_studies/M-601*.xlsx", "M-601")
    motors = [r for r in machine if r[12]==switches[702]]
    if abs(sum(float(r[10]) for r in motors) - sum(data[k][2] for k in optional if k not in direct)) > .001:
        raise ValueError("Nameplate locked-rotor sum conflicts with transferred motors")
    return dict(data=data, life=life, optional=optional, direct=direct, life_id=switches[700],
                opt_id=switches[702], amps=amps, x=x, kva=kva, pf=pf, kw=kw, a=a, b=b, vd=vd, band=band,
                seconds=seconds, hz=hz, delay=delay, restore=restore, runtime=max(requested,min_hours),
                noise=noise, distance=distance, test_hours=test_hours, percent=percent, ann=ann, desk=desk,
                gen_years=gen_years, ats_years=ats_years, gen_training=gen_training, ats_training=ats_training,
                nonlinear=nonlinear)


def _schedule(p):
    """Minimize step count, then worst voltage dip, with independent ATS timing.

    A non-motor standby circuit is energized with its switch. Only loads
    controlled by motor starters can wait for the next load permissive.
    """
    loads, first, opt = p["data"], tuple(p["life"]), tuple(p["optional"])
    if len(set(first + opt)) != len(loads) or len(first + opt) != len(loads):
        raise ValueError("Transfer groups must partition all loads")
    run = lambda group: sum(loads[k][1] for k in group)
    running = run(first+opt)
    if running*p["pf"] > p["kw"] + 1e-8:
        raise ValueError("Standby kilowatt capacity exceeded")

    def evaluate(group, before):
        start = sum(loads[k][2] for k in group)
        dip = 100*p["x"]*start / (p["kva"]+p["x"]*(before+start))
        return dict(loads=", ".join(group), step_kva_start=start, voltage_dip_pct=dip,
                    recovery_s=p["a"] + p["b"]*dip, running_kva_before=before)

    def feasible(row):
        return row["voltage_dip_pct"] <= p["vd"] and row["recovery_s"] <= p["seconds"]

    emergency = evaluate(first, 0.)
    if not first or not feasible(emergency) or emergency["recovery_s"] > p["delay"]:
        raise ValueError("Emergency transfer cannot meet recovery limits")
    all_at_once = evaluate(opt, run(first))
    n = len(opt)
    full = (1<<n)-1
    immediate = sum(1<<i for i,k in enumerate(opt) if k in p["direct"])
    tags = lambda bits: tuple(k for i,k in enumerate(opt) if bits & (1<<i))

    @lru_cache(None)
    def solve(left):
        if left == 0:
            return 0., ()
        held = run(first) + run(tags(full ^ left))
        best = None
        bits = left
        while bits:
            if left != full or (bits & immediate) == immediate:
                row = evaluate(tags(bits), held)
                if feasible(row):
                    if bits == left:
                        return row["voltage_dip_pct"], (bits,)
                    tail = solve(left ^ bits)
                    if tail is not None:
                        steps = (bits,) + tail[1]
                        candidate = (len(steps),max(row["voltage_dip_pct"],tail[0]),steps)
                        if best is None or candidate < best:
                            best = candidate
            bits = (bits-1)&left
        return best[1:] if best else None

    solution = solve(full)
    if solution is None:
        raise ValueError("No feasible starter sequence")
    steps, held = [emergency], run(first)
    for mask in solution[1]:
        group = tags(mask)
        steps.append(evaluate(group, held))
        held += run(group)
    return [dict(step=i, **row) for i,row in enumerate(steps,1)], running, all_at_once


def build(root):
    refs = ref.references(root)
    requirements = ref.terms(root)
    headings = ref.headings(root)
    p = _inputs(Path(root))
    rows, running, pickup = _schedule(p)
    kw = running * p["pf"]
    life, opt, amps = p["life_id"], p["opt_id"], p["amps"]
    register = []
    ies, opr = "IES-26 Rev 4", refs.opr
    sow = f"{refs.sow} final"
    ufc = "UFC 3-520-01 Change 1"
    gen_sheet = "GEN-1 Engine-Generator Data Sheet"
    single_line = "E-601 Rev C"
    basis = "GSB-01 Rev 1"

    def req(document, clause, requirement, value, applies=BOTH):
        register.append(dict(document=document, clause=clause, requirement=requirement,
                             value=value, applies_to=applies))

    rating = f"{p['kw']:g} kW / {p['kva']:g} kVA standby at {p['pf']:g} lagging power factor"
    voltage = "480Y/277 V, 3 phase, 4 wire, 60 Hz"
    timing = (f"Restore {life} within {p['restore']:g} seconds of normal source failure. "
              f"Transfer {opt} {p['delay']:g} seconds after {life} transfers.")
    step_limit = (f"On application or rejection of each load step, limit transient voltage dip to {p['vd']:g} percent "
                  f"of rated voltage and transient frequency deviation to {p['hz']:g} percent of rated frequency. "
                  f"Recover to within {p['band']:g} percent of rated voltage within {p['seconds']:g} seconds.")
    fuel = f"{p['runtime']:g} hours at full load"
    gen_spec = f"NFPA 110 Class {p['runtime']:g}, Type {p['restore']:g}, Level 1"
    sound = f"{p['noise']:g} dBA maximum at {p['distance']:g} ft from the enclosure"
    resistive = (f"{p['test_hours']:g}-hour resistive load bank test at {p['percent']:g} percent "
                 f"of nameplate output ({p['kw']*p['percent']/100:g} kW)")
    x = f"Xd'' = {p['x']:g} per unit on {p['kva']:g} kVA base"
    remote = f"{p['desk']}, Room {p['ann']:g}"
    output = f"{running:g} kVA, {kw:g} kW at {p['pf']:g} power factor"
    panel_ids = f"{life} {amps[life]} A, {opt} {amps[opt]} A"
    emergency = "Fire Protection/Life safety Equipment"
    witnessed = ("Have an independent NETA-accredited testing organization with a NETA Level III lead technician "
                 "witness field tests and document acceptance in accordance with NETA ATS and "
                 f"{ref.cite(headings, '26 08 00')}.")
    req(sow, "1.3 Table 1 and 1.5", "System configuration", "One engine-generator, separate Article 700 and 702 switches")
    req(sow, "3.4", "Delegate seismic design to a registered professional engineer", "DOR review")
    req("S-001", "Seismic design data and GEN-1", "Restraint", "SDC D, integral generator vibration isolators and seismic snubbers")
    req(ies, "7.2", "Designated seismic equipment importance factor", f"GEN-1 and {life} Ip 1.5, {opt} Ip 1.0")
    req(ies, "5.4", "Emergency and standby equipment nameplates", "White letters on red")
    req(ies, "9.1", "Acceptance and witnessed field tests", "Independent NETA-accredited company, NETA ATS, NETA Level III lead technician")
    req(opr, "6.1", "Acceptance", f"{requirements['testing']}")
    req(ufc, "3-2.7(c)-(d)", "Back up fire alarm and mass notification on life safety circuit. Label supply equipment.",
        f"{life}, supplemental red laminated label with white core reading {emergency}")
    req(ufc, "3-8 and 3-9", "Generator and transfer equipment", "UFC 3-540-01, coordinate backup circuit marking with Activity")
    req(single_line, "GEN-1 and emergency feeders", "Generator system", voltage)
    req(single_line, "ATS-L and ATS-E bus labels", "Transfer switch continuous current", panel_ids, ATS)
    req("UFC 3-501-01 (2024)", "3-3.18", "Three-phase transfer switch grounding", "Four switched poles including neutral", ATS)
    req("UFGS 26 36 23 (02/26)", "2.1, Electrical ratings", "Close on and withstand available fault current",
        "UL 1008 listed for available RMS symmetrical fault current with selected protection", ATS)
    req("SCB-01 Rev 1", "2-4 and DD-03 paragraphs 1-2", "Select next standard rating at or above available fault level",
        f"Use current {refs.active} and actual feeders, fully rated", ATS)
    req(ies, "10.6", "Transfer arrangement", "Separate 4-pole open transition switches with in-phase monitors", ATS)
    req(ies, "10.6", "Standby switch sequence", timing)
    req("GLC-01", "Notes 3 and 4", "Restore Article 700 loads before Article 702 loads", timing)
    req(opr, "5.5", "Life safety maintenance without outage", f"{life} bypass-isolation only", ATS)
    req("UFC 3-501-01 (2024)", "3-2.3, Follow-On Submittals (c)", "Generator load analysis including starting kVA", output, GEN)
    req(gen_sheet, "Rating, voltage and rated power factor", "Generator output at site", rating, GEN)
    req(gen_sheet, "Alternator, excitation, regulator and governor", "Machine configuration",
        "Brushless synchronous, PMG excitation, three-phase sensing digital regulator, electronic isochronous governor", GEN)
    req(gen_sheet, "Starting, frequency and connection", "Engine start and grounded wye output",
        "24 V DC electric, two lead-acid batteries and float charger, 1800 rpm, solidly grounded neutral", GEN)
    req(gen_sheet, "Subtransient reactance and Notes 1-2", "Saturated direct-axis reactance for voltage model", x, GEN)
    req("M-601", "Generator transfer loads and Notes 1-3", "Use tag-level running and locked-rotor kVA",
        f"{len(p['data'])} tags, {output}", GEN)
    req("GLC-01", "Total row and Notes 1-2", "Account for nonlinear generator load", f"{p['nonlinear']:g} percent", GEN)
    req(basis, "3-4", "Use full starting kVA and prior running kVA", f"{x}, recovery = {p['a']:g} + {p['b']:g} x voltage dip percent in seconds", GEN)
    req(basis, "5-6", "Pick up each load once with all life safety loads first", f"{len(rows)} steps with stable voltage between steps")
    req(ies, "10.1", "Fuel and emergency system classification", f"Ultra-low-sulfur No. 2 diesel without biodiesel blends, {gen_spec}", GEN)
    req(ies, "10.2", "Integral fuel containment", f"{requirements['tank']}", GEN)
    req(opr, "5.5", "On-site fuel for GEN-1", fuel, GEN)
    req(opr, "5.5", "Enclosure and remote annunciator", f"Outdoor sound-attenuated aluminum, remote annunciator at {remote}", GEN)
    req(ies, "10.3", "Sound level", sound, GEN)
    req(ies, "10.4", "Emission certification under installation air permit", "Submit EPA engine certificate per 40 CFR 60 Subpart IIII to installation environmental office", GEN)
    req(ies, "10.5", "Generator field load test", resistive, GEN)
    req(ies, "10.7", "Performance class and transient limits for every step", "ISO 8528 class G2. " + step_limit, GEN)
    for section, item, prefix in [(GEN,"Engine-generator","gen"), (ATS,"Transfer switches","ats")]:
        req(opr, "6.2", item + " extended warranty", f"{p[prefix+'_years']:g} years", section)
        req(opr, "6.3", item + " training", f"{p[prefix+'_training']:g} hours", section)

    findings = [dict(document="M-601 Mechanical Equipment Schedule", location="AHU-1 and AHU-2 starter column",
                     defect="M-601 shows across-the-line starters while SOW 1.3 Table 1 assigns variable frequency drives to Division 23.",
                     correction="Coordinate drives with Division 23 and keep the full scheduled locked-rotor kVA for GSB-01 paragraph 3. Take no starting credit.")]
    if pickup["voltage_dip_pct"] > p["vd"]:
        findings.append(dict(document="GLC-01 Generator Load Calculation", location=f"{opt} priority 2 and Note 4",
                             defect=f"Switch timing alone leaves starter sequencing unresolved. Simultaneous pickup of {pickup['step_kva_start']:g} kVA would cause {pickup['voltage_dip_pct']:.2f}% dip above the {p['vd']:g}% limit.",
                             correction=f"Keep the specified switch timing and stagger motor starts over {len(rows)-1} optional load groups with a recovery permissive."))

    g = [
        f"Provide one stationary diesel engine-generator set GEN-1, {rating}, {voltage}, solidly grounded wye. Operate on an isolated bus without paralleling. Provide {gen_spec} and ISO 8528 performance class G2.",
        f"Carry a connected load of {output} including {p['nonlinear']:g} percent nonlinear load. Provide a brushless synchronous alternator with permanent magnet generator excitation, three-phase sensing digital voltage regulator and electronic isochronous governor. Sustain fault current for selective tripping.",
        "Provide a 4-pole alternator driven at 1800 rpm. Provide 24 V DC electric starting with two lead-acid batteries and a float charger. Coordinate the system bonding jumper at the separately derived generator source with the switched neutral.",
        f"Provide an outdoor sound-attenuated aluminum enclosure rated for {sound}. Provide a remote annunciator at the {remote}.",
        f"Provide on-site fuel for {fuel} in a {requirements['tank']}. Use {requirements['grade']}. Biodiesel blends are prohibited. Coordinate replenishment for the balance of seven days with the installation fuel delivery service.",
        f"Provide an EPA-certified emergency stationary compression-ignition engine complying with 40 CFR 60 Subpart IIII. Submit the {requirements['filing']} under the existing installation air permit. No separate project air permit is required.",
        "Mount GEN-1 on its exterior concrete pad with integral vibration isolators and seismic restraint snubbers. Use Seismic Design Category D and component importance factor Ip = 1.5. Connect vibrating equipment with liquidtight flexible metal conduit, 6 ft maximum.",
        f'Provide a red nameplate with white lettering and a separate red laminated plastic label with white core reading "{emergency}".',
        timing + " Use starter permissives to release each subsequent load group only after the set has stabilized.",
        step_limit + " Demonstrate compliance on load application and rejection. The voltage calculations below are design predictions. Verify frequency deviation and actual recovery by test.",
    ]
    for row in rows:
        g.append(f"Step {row['step']}. Apply {row['loads']} together. Starting load {row['step_kva_start']:g} kVA with "
                 f"{row['running_kva_before']:g} kVA already running. Calculated voltage dip {row['voltage_dip_pct']:.3f} percent, "
                 f"recovery {row['recovery_s']:.3f} seconds.")
    g += [
        f"Perform a {resistive}. Separately test the scheduled transient response in the field. Record terminal voltage, frequency, maximum deviations and recovery times on application and rejection of each group.",
        witnessed,
        f"Provide a {p['gen_years']:g}-year engine-generator set warranty and {p['gen_training']:g} hours of onsite operation and maintenance training."
    ]
    a = [
        f"Provide two separate UL 1008 listed automatic transfer switches in Electrical Room 118, {voltage}. Each switch must be 4-pole, open transition, break-before-make, with switched neutral and an in-phase monitor. Prevent source paralleling.",
        f"Provide {life}, {amps[life]} A, exclusively for the NFPA 70 Article 700 emergency life safety branch. Include a bypass-isolation switch for uninterrupted maintenance and testing. Supply egress and exit lighting, fire alarm, mass notification and emergency communications through {life}.",
        f"Provide {opt}, {amps[opt]} A, for NFPA 70 Article 702 optional standby service to HE1. Use a standard automatic transfer switch without bypass-isolation for this branch.",
        f"Monitor voltage and frequency of the alternate source before transfer. {timing} Initiate motor start permissives on {opt} transfer. Release the remaining motors only after generator recovery as specified in the engine-generator load sequence.",
        f"Use Seismic Design Category D. Apply seismic component importance factor Ip = 1.5 to {life} and Ip = 1.0 to {opt}.",
        f'Provide white lettering on red nameplates. On {life} also provide a red laminated plastic label with a white core reading "{emergency}".',
        f"Simulate normal power loss and restoration at each switch. Record source qualification, transfer priority, elapsed times, retransfer and engine shutdown. Demonstrate maintenance bypass, isolation and restoration of {life} without interrupting the emergency load.",
        witnessed,
        f"Provide a {p['ats_years']:g}-year warranty on each transfer switch and {p['ats_training']:g} hours of onsite training in operation, maintenance and adjustment."
    ]
    return dict(StepLoad=rows, Register=register, Findings=findings, clauses={GEN:g, ATS:a})

