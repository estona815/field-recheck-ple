"""Interior lighting design from the issued IFC4 geometry and LM-63 tables.

The method and units follow PCB-01 Rev 1. The IFC reader accepts the issued
rectangular, unrotated, storey-relative model and rejects other geometry.
"""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import math
from pathlib import Path
import re
import spec_references as ref
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np
import openpyxl
import pymupdf


def _file(root, pattern):
    path, = root.glob(pattern)
    if path.is_symlink() or not path.is_file() or "_superseded" in path.parts:
        raise ValueError(path)
    return path


def _pdf(root, pattern):
    with pymupdf.open(_file(root, pattern)) as doc:
        return "\n".join(p.get_text() for p in doc)


def _word(root, pattern):
    with ZipFile(_file(root, pattern)) as z:
        doc = ET.fromstring(z.read("word/document.xml"))
    return " ".join(t.text or "" for t in doc.iter() if t.tag.endswith("}t"))


def _rows(root, pattern, sheet=None):
    book = openpyxl.load_workbook(_file(root, pattern), read_only=True, data_only=True)
    try:
        return list((book[sheet] if sheet else book.active).values)[1:]
    finally:
        book.close()


@dataclass
class Lamp:
    mark: str
    watts: float
    vertical: np.ndarray
    horizontal: np.ndarray
    table: np.ndarray
    lumens: float
    description: str

    @classmethod
    def read(cls, root, row):
        mark, desc, _, rated, watts, _, cct, cri, volts, driver, filename = row[:11]
        if not re.fullmatch(r"40_product_data/photometrics/[A-Za-z0-9_-]+\.ies", filename):
            raise ValueError(filename)
        text = _file(root, filename).read_text()
        a = np.array(text.split("TILT=NONE")[1].split(), dtype=float)
        nv, nh = map(int, a[3:5])
        if not (a[2] == a[5] == a[10] == 1 and a[12] == float(watts) and a[1] == float(rated)):
            raise ValueError(f"{mark} requires schedule or photometry reconciliation")
        v = a[13:13+nv]
        h = a[13+nv:13+nv+nh]
        table = a[13+nv+nh:].reshape(nh, nv)
        if v[0] or v[-1] != 90 or np.any(np.diff(v) <= 0) or h[0] or (nh > 1 and h[-1] != 90):
            raise ValueError(f"{mark} signed quadrant or missing plane")
        # PCB-01 §2 trapezoidal mean through quadrant, then solid-angle sum.
        mean = table[0] if nh == 1 else np.average(
            (table[1:]+table[:-1])/2, axis=0, weights=np.diff(h))
        flux = math.pi * np.dot(mean[:-1]+mean[1:], -np.diff(np.cos(np.deg2rad(v))))
        return cls(mark, float(watts), v, h, table, float(flux), desc)

    def intensity(self, theta, phi):
        def span(knots, x):
            k = np.clip(np.searchsorted(knots, x, side="right")-1, 0, len(knots)-2)
            return k, (x-knots[k])/(knots[k+1]-knots[k])
        if len(self.horizontal) == 1:
            return np.interp(theta, self.vertical, self.table[0], right=0.)
        fold = np.abs(phi) % 180
        i, f = span(self.horizontal, np.minimum(fold, 180-fold))
        j, g = span(self.vertical, theta)
        def vertical(k):
            return self.table[k, j]*(1-g) + self.table[k, j+1]*g
        return np.where(theta >= 90, 0., (1-f)*vertical(i)+f*vertical(i+1))


@dataclass
class Room:
    space: str
    name: str
    mark: str
    width: float
    depth: float
    ceiling: float
    mounting: float
    positions: tuple
    reflectances: tuple
    application: str
    average_target: float
    uniformity_limit: float

    @property
    def area(self):
        return self.width*self.depth

    def layout(self, n):
        if n == len(self.positions):
            return self.positions
        cols = min(n, max(1, math.floor(math.sqrt(n*self.width/self.depth)+0.5)))
        rows = math.ceil(n/cols)
        return tuple((self.width*(k%cols+0.5)/cols, self.depth*(k//cols+0.5)/rows)
                     for k in range(n))

    def passes(self, result):
        return (result["avg_maintained_fc"] >= 0.9*self.average_target and
                result["uniformity"] <= 1.1*self.uniformity_limit)


def _targets(standard):
    raw = standard.split("11.6 Interior illuminance targets.")[1].split("11.7 Interior")[0]
    # Join the wrapped communications application before parsing both pages.
    raw = raw.replace("telecommunications\nroom", "telecommunications room")
    targets = {name: (float(avg), float(limit)) for name, avg, limit in
               re.findall(r"(?m)^([A-Z][a-zA-Z, ()]+)\n([\d.]+)\n([\d.]+)$", raw)}
    if not targets:
        raise ValueError("Missing IES-26 targets")
    return targets


def _application(name, targets):
    # Classify from the room use, independently of any prefilled BIM target.
    tokens = set(re.findall(r"\w+", name.lower())) - {"and", "room", "office"}
    matches = [app for app in targets if tokens.intersection(re.findall(r"\w+", app.lower()))]
    if len(matches) != 1:
        raise ValueError((name, matches))
    return matches[0]


def _spaces(root, targets):
    model = _file(root, "50_bim/*RevC.ifc").read_text()
    if "FILE_SCHEMA(('IFC4'))" not in model or ".LENGTHUNIT.,.MILLI.,.METRE." not in model:
        raise ValueError("Expected IFC4 in millimetres")
    ents = {k:(t, a) for k, t, a in re.findall(r"(?m)^(#\d+)=(\w+)\((.*?)\);$", model)}
    def get(ref, kind):
        t, a = ents[ref]
        if t != kind:
            raise ValueError((ref, t, kind))
        return a
    def of(kind):
        return ((k, a.split(",")) for k, (t, a) in ents.items() if t == kind)
    @lru_cache(None)
    def offset(axis):
        point, z, x = get(axis, "IFCAXIS2PLACEMENT3D").split(",")
        for ref, vec in ((z,(0.,0.,1.)), (x,(1.,0.,0.))):
            if ref != "$" and tuple(map(float, get(ref, "IFCDIRECTION").strip("()").split(","))) != vec:
                raise ValueError(f"Rotated axis {axis}")
        return tuple(map(float, get(point, "IFCCARTESIANPOINT").strip("()").split(",")))
    def placement(ref):
        level, axis = get(ref, "IFCLOCALPLACEMENT").split(",")
        return level, offset(axis)
    def ft(mm):
        return round(float(mm)/304.8, 9)
    storeys = {a[5]:a[2].strip("'") for _, a in of("IFCBUILDINGSTOREY")}
    outlines = {}
    for _, a in of("IFCSPACE"):
        number = a[2].strip("'")
        level, xyz = placement(a[5])
        (rep,) = re.findall(r"#\d+", get(a[6], "IFCPRODUCTDEFINITIONSHAPE"))
        shape = get(rep, "IFCSHAPEREPRESENTATION")
        (solid,) = re.findall(r"#\d+", shape.split("SweptSolid")[1])
        profile, pos, _, height = get(solid, "IFCEXTRUDEDAREASOLID").split(",")
        w, d = map(float, get(profile, "IFCRECTANGLEPROFILEDEF").split(",")[-2:])
        cx, cy, cz = offset(pos)
        origin = (xyz[0]+cx-w/2, xyz[1]+cy-d/2, xyz[2]+cz)
        outlines[number] = level, origin, w, d, float(height)
    marks = {}
    for ref, a in of("IFCLIGHTFIXTURETYPE"):
        pset = get(a[-5].strip("()"), "IFCPROPERTYSET")
        values = [get(k,"IFCPROPERTYSINGLEVALUE") for k in re.findall(r"#\d+", pset.split(",$,(")[-1])]
        prop, = [s for s in values if s.startswith("'Reference'")]
        marks[ref] = re.search(r"IfcIdentifier\('(.+?)'\)", prop)[1]
    members = {}
    for _, a in of("IFCRELDEFINESBYTYPE"):
        if a[-1] in marks:
            for k in a[4:-1]:
                members[k.strip("()")] = marks[a[-1]]

    fixtures = defaultdict(list)
    for ref, a in of("IFCLIGHTFIXTURE"):
        level, (x, y, z) = placement(a[5])
        assigned = [(num, orig) for num, (story, orig, w, d, _) in outlines.items()
                    if level == story and 0 < x-orig[0] < w and 0 < y-orig[1] < d]
        (number, (ox, oy, oz)), = assigned
        if a[7].strip("'") != members[ref] or a[2].split("-")[1] != number:
            raise ValueError((ref, number, members[ref]))
        fixtures[number].append((members[ref], ft(x-ox), ft(y-oy), ft(z-oz)))

    finishes = {str(r[0]):r for r in _rows(root, "30_drawings/A-601*") if r[0]}
    if set(fixtures) != set(outlines) or set(finishes) != set(outlines):
        raise ValueError("Missing fixtures or room finish")
    spaces = []
    for number in sorted(outlines):
        level, _, w, d, ht = outlines[number]
        row = finishes[number]
        if row[2] != storeys[level]:
            raise ValueError(f"Storey mismatch at {number}")
        (mark, mount), = set((m,z) for m,x,y,z in fixtures[number])
        positions = tuple((x,y) for m,x,y,z in fixtures[number])
        app = _application(row[1], targets)
        spaces.append(Room(number, row[1], mark, ft(w), ft(d), ft(ht), mount, positions,
                           tuple(map(float, row[6:9])), app, *targets[app]))
    return spaces


def _result(room, lamp, n, llf=0.81):
    """Evaluate PCB-01 §§3–8 for one quantity, without rounding target checks."""
    h = room.mounting - 2.5
    if h <= 0 or n < 1 or room.mark != lamp.mark:
        raise ValueError((room.space, n, h))
    w, d = room.width, room.depth
    x = np.arange(max(1, math.floor(w))) + .5
    y = np.arange(max(1, math.floor(d))) + .5
    direct = np.zeros((len(y),len(x)))
    for sx, sy in room.layout(n):
        dx, dy = np.abs(x-sx), np.abs(y[:,None]-sy)
        horizontal = np.hypot(dx, dy)
        theta = np.degrees(np.arctan2(horizontal, h))
        phi = np.degrees(np.arctan2(dy, dx))
        direct += lamp.intensity(theta, phi) * h/(horizontal**2+h*h)**1.5
    direct *= llf
    mean = float(direct.mean())
    walls = 2*room.ceiling*(w+d)
    surfaces = 2*room.area+walls
    cr, wr, fr = room.reflectances
    rho = ((cr+fr)*room.area+wr*walls)/surfaces
    reflected = rho/(1-rho)*max(0., n*lamp.lumens*llf-mean*room.area)/surfaces
    avg, minimum = mean+reflected, float(direct.min())+reflected
    return dict(space=room.space, luminaire_type=lamp.mark, quantity=n,
                avg_maintained_fc=avg, min_fc=minimum, uniformity=avg/minimum,
                lpd_w_ft2=n*lamp.watts/room.area)


def _evaluate(root):
    standard = _pdf(root, "01_owner/IES*Rev4.pdf")
    targets = _targets(standard)
    limit = float(re.search(r"must not exceed ([\d.]+) watts per square foot", standard)[1])
    rooms = _spaces(root, targets)
    data = [row for row in _rows(root, "30_drawings/E-501*RevC.xlsx")
            if row[0] in {room.mark for room in rooms}]
    lamps = {row[0]: Lamp.read(root, row) for row in data}
    evaluated = []
    for r in rooms:
        lamp = lamps[r.mark]
        n0 = len(r.positions)
        initial = _result(r, lamp, n0)
        # A partially filled last row can worsen uniformity when n increases.
        # Test consecutive counts, with no monotonicity assumption.
        for n in range(1, max(80, 4*n0)+1):
            candidate = initial if n == n0 else _result(r, lamp, n)
            if r.passes(candidate):
                break
        else:
            raise ValueError(f"No compliant uniform layout for {r.space}")
        evaluated.append((r, initial, candidate))
    return lamps, evaluated, limit, targets, data



def build(root):
    root = Path(root)
    refs = ref.references(root)
    lamps, runs, cap, targets, rows = _evaluate(root)
    section = "26 51 00"
    owner = _word(root, "01_owner/OPR*RevB.docx")
    sow = _word(root, "00_contract/SOW*")
    basis = " ".join(_pdf(root, "40_studies/PCB*Rev1.pdf").split())
    standard = " ".join(_pdf(root, "01_owner/IES*Rev4.pdf").split())
    notes = dict(_rows(root, "30_drawings/E-501*RevC.xlsx", "Notes"))
    if not ("DOR provides the photometric calculations" in sow and
            "light loss factor used for every LED luminaire in this project is 0.81" in basis and
            "2.5 feet above" in basis and "10 percent" in basis and "UL 924" in notes[6]):
        raise ValueError("Lighting design basis changed")
    cct = int(re.search(r"Lighting: interior (\d+) K", owner)[1])
    warranty = int(re.search(r"LED luminaires (\d+) years", owner)[1])
    training = int(re.search(r"lighting controls (\d+) hours", owner)[1])
    cri = int(re.search(r"CRI (\d+) minimum", standard)[1])
    troffer, linear, downlight = map(int, re.search(
        r"troffers (\d+) lm/W, linear ambient (\d+) lm/W, downlights (\d+) lm/W", standard).groups())
    minutes = int(re.search(r"Emergency lighting: (\d+) minutes", standard)[1])
    if not all(r[6] == cct and r[7] == cri and r[8] == 277 and
               "0-10 V dimming to 10 %" in r[9] for r in rows):
        raise ValueError("Resolve schedule color, voltage or driver discrepancy")

    before = sum(lamps[r.mark].watts*i["quantity"] for r,i,c in runs)
    watts = sum(lamps[r.mark].watts*c["quantity"] for r,i,c in runs)
    area = sum(r.area for r,i,c in runs)
    lpd = watts/area
    if lpd > cap or not all(r.passes(c) for r,i,c in runs):
        raise ValueError("Lighting design outside project limits")

    doc = "IES-26 Rev 4"
    opr = refs.opr
    pcb = "PCB-01 Rev 1"
    schedule = "E-501 Rev C"
    ifc = _file(root, "50_bim/*RevC.ifc").name
    reg, findings = [], []
    def add(source, clause, requirement, value):
        reg.append(dict(document=source, clause=clause, requirement=requirement,
                        value=value, applies_to=section))

    def note(source, location, defect, correction):
        findings.append(dict(document=source, location=location, defect=defect, correction=correction))

    add(f"A/E {refs.sow}", "3.2 and 4.2(b)", "Photometric plans and calculations",
        "Designer of Record in the design analysis. Contractor plan submittal excluded.")
    add(doc, "1.5", "Model dimensions and luminaire positions", f"{ifc}, including both storeys")
    add(doc, "11.1", "Interior LED color temperature and rendering",
        f"4100 K maximum, CRI {cri} minimum")
    add(opr, "5.6", "Catalog LED luminaires, standard dimming, including Training Room 140",
        f"{cct} K, standard color rendering, no samples")
    add(doc, "11.2", "Luminaire efficacy, minimum output per input watt",
        f"Troffers {troffer} lm/W, linear ambient {linear} lm/W, downlights {downlight} lm/W")
    add(doc, "11.3", "Room lighting controls", "Stand-alone local wired controls independent of networks, wireless and UMCS")
    add(schedule, "Notes 3, 5", "Integral drivers and daylight dimming in south and east offices",
        "277 V, 0-10 V dimming to 10 percent")
    add(schedule, "Note 6", "Corridor room controls under normal power failure", "UL 924 relays force full output")
    add(schedule, "Note 8", "Generator-backed exit and egress luminaires",
        "LE1 through ATS-L. Battery units only in Electrical Room 118 and at the generator.")
    add(opr, "5.6", "Egress and exit lighting supply", "Generator life-safety branch")
    add(doc, "11.5", "Emergency lighting duration", f"{minutes} minutes")
    add(opr, "6.2", "Approved extended LED luminaire warranty", f"{warranty} years")
    add(opr, "6.3", "Lighting controls training", f"{training} hours")
    add(pcb, "1 and 4", "Maintained illuminance of the full task area",
        "LLF 0.81, 1 ft grid, 0.5 ft wall offset, work plane 2.5 ft above floor")
    add(pcb, "1 and 7", "Average and average/minimum acceptance margin",
        "10 percent, average at least 0.90 times target and uniformity at most 1.10 times limit")
    add(pcb, "2, 3 and 5", "Luminaire light output and direct component",
        "LM-63 zonal candela integration and bilinear interpolation with cosine and inverse-square factors")
    add("A-601 Room Finish Schedule", "Notes 1–3", "Reflectances in PCB-01 paragraph 6",
        "Weight ceiling, floor and wall reflectances by their respective areas")
    add(pcb, "8", "Fixture positions", "Keep original points at original count. Center revised counts on the uniform grid.")
    add(doc, "11.7", "Whole-building interior lighting power density maximum", f"{cap:g} W/ft²")
    add(pcb, "7", "Calculated whole-building interior lighting power density",
        f"{watts:g} W / {area:g} ft² = {lpd:.8f} W/ft²")
    for name, (avg, ratio) in targets.items():
        spaces = ", ".join(r.space for r,i,c in runs if r.application == name)
        if spaces:
            add(doc, "11.6", f"{name} (rooms {spaces})",
                f"Minimum average {avg:g} fc, maximum average/minimum {ratio:g}:1")

    equipment = []
    for mark, lamp in sorted(lamps.items()):
        required = (downlight if "downlight" in lamp.description else
                    troffer if "troffer" in lamp.description else linear)
        if lamp.lumens/lamp.watts < required:
            raise ValueError(f"Scheduled type {mark} does not meet the luminaire efficacy minimum")
        qty = sum(c["quantity"] for r,i,c in runs if r.mark == mark)
        add(schedule, f"{mark}, Note 2 and {mark}.ies", "Luminaire flux and input",
            f"{lamp.lumens:.2f} lm at {lamp.watts:g} W, {lamp.lumens/lamp.watts:.2f} lm/W")
        equipment.append(f"{mark} ({lamp.description}, {lamp.watts:g} W, {qty} units)")

    guide = " ".join(_pdf(root, "20_guide_specifications/*PDF/*26 51 00.pdf").split())
    if "does not exceed the minimum luminaire efficacy" in guide:
        note("UFGS 26 51 00", "2.4(a)", "An upper bound on efficacy contradicts IES-26 paragraph 11.2.",
             f"Require at least {troffer} lm/W for troffers, {linear} lm/W for linear ambient fixtures and {downlight} lm/W for downlights.")
    if before/area > cap:
        note(ifc, "Interior lighting, both storeys",
             f"Model load {before:g} W over {area:g} ft² gives {before/area:.6f} W/ft², above IES-26 11.7 limit {cap:g} W/ft².",
             f"Rebalance room quantities under PCB-01 paragraph 8 to {watts:g} W and {lpd:.6f} W/ft².")
    revised = []
    for room, initial, chosen in runs:
        n, prev = chosen["quantity"], initial["quantity"]
        if n == prev:
            continue
        cols = len({x for x,y in room.layout(n)})
        count_y = math.ceil(n/cols)
        nx = f"{cols} column" + ("s" if cols != 1 else "")
        ny = f"{count_y} row" + ("s" if count_y != 1 else "")
        revised.append(f"Room {room.space}, {n} type {room.mark} in {nx} and {ny}")
        problems = []
        if initial["avg_maintained_fc"] < .9*room.average_target:
            problems.append(f"average {initial['avg_maintained_fc']:.3f} fc below the {0.9*room.average_target:g} fc acceptance floor")
        if initial["uniformity"] > 1.1*room.uniformity_limit:
            problems.append(f"average/minimum {initial['uniformity']:.3f} above {1.1*room.uniformity_limit:g}")
        if not problems:
            problems.append(f"avoidable connected load of {(prev-n)*lamps[room.mark].watts:g} W while the building exceeds the power budget")
        note(ifc, f"Room {room.space}, {room.name}, type {room.mark}",
             f"{prev} fixtures, " + " and ".join(problems) + ".",
             f"Use {n} type {room.mark} in a {cols} by {count_y} grid, filled by row per PCB-01 paragraph 8. "
             f"Maintained average {chosen['avg_maintained_fc']:.3f} fc, minimum {chosen['min_fc']:.3f} fc, "
             f"average/minimum {chosen['uniformity']:.3f}.")

    clauses = [
        f"Provide standard catalog LED luminaires with a nominal color temperature of {cct} K and a minimum color rendering index of {cri}. "
        f"Minimum luminaire efficacy is {troffer} lm/W for troffers, {linear} lm/W for linear ambient luminaires and {downlight} lm/W for downlights. "
        "Determine efficacy using delivered luminaire lumens and total input watts.",
        "Provide integral 277 V drivers with Class 2 low-voltage 0-10 VDC controls. Dim continuously to 10 percent output, including Training Room 140. "
        "Provide stand-alone wired controls for each room. Exclude networked controls, wireless controls and UMCS connections. "
        "Provide daylight-responsive dimming for offices on the south and east facades.",
        f"Use the E-501 fixture schedule with the following coordinated quantities. " + ", ".join(equipment) + ".",
        f"Limit whole-building interior lighting power density to {cap:g} W per square foot. "
        f"The coordinated layout uses {watts:,.0f} W over {area:,.0f} square feet, or {lpd:.6f} W per square foot.",
        "Supply egress luminaires and remote-powered exit signs from life-safety panel LE1 through generator transfer switch ATS-L. "
        "Provide UL 924 relays at corridor room controllers to force egress luminaires to full output on loss of normal power. "
        f"Provide {minutes} minutes of emergency lighting. Install battery unit equipment only in Electrical Room 118 and at the generator.",
        f"Provide a {warranty}-year warranty on LED luminaires and {training} hours of lighting controls training."
    ]
    if revised:
        clauses += ["Retain the model locations and mounting heights except for the quantity adjustments below. "
                    "In revised rooms retain the mounting height and center each fixture in an equal grid cell. "
                    "Fill each row along positive X before advancing along positive Y from the lower left of the room. "
                    "Leave any excess cells at the end of the last row empty."]
        clauses += [". ".join(revised[j:j+3]) + "." for j in range(0,len(revised),3)]
    return dict(Photometric=[c for r,i,c in runs], Register=reg,
                Findings=findings, clauses={section:clauses})

