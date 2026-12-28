"""Route-based net quantities for the simulated conveyance study, RFP 01 11 00 §§3.7-3.8.

Lengths are feet and diameters are inches. Price adjustments, productivity
multipliers and subcontract minimums belong solely to mv_rates.
"""
import csv
from collections import Counter, defaultdict
from itertools import groupby
import math
from pathlib import Path
import re

import ezdxf
import openpyxl
import pymupdf

from feeder_check import current


def _clip(a, b, box):
    """Station fractions inside an axis-aligned rectangle, excluding point touches."""
    lo, hi = 0., 1.
    for i in (0, 1):
        d = b[i] - a[i]
        if not d:
            if not box[i] <= a[i] <= box[i + 2]:
                return None
        else:
            x, y = sorted((box[i + j] - a[i]) / d for j in (0, 2))
            lo, hi = max(x, lo), min(y, hi)
        if hi <= lo:
            return None
    return lo, hi


def _length(points):
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def _bends(points):
    corners = 0
    for a, b, c in zip(points, points[1:], points[2:]):
        x, y = b[0] - a[0], b[1] - a[1]
        u, v = c[0] - b[0], c[1] - b[1]
        if abs(math.atan2(x*v-y*u, x*u+y*v)) > 1e-6:
            corners += 1
    return corners


def _share(record):
    if record.get("share") is not None:
        return float(record["share"])
    others = record.get("shared_with") or []
    if isinstance(others, str):
        others = [s.strip() for s in others.split(",") if s.strip()]
    return 1 / (1 + len(set(others) - {record.get("item_id")}))


def _points(s):
    if "points" in s:
        return [tuple(map(float, p)) for p in s["points"]]
    return [tuple(map(float, p.split(","))) for p in s["route"].split(";") if p.strip()]


def _pdf(root, glob):
    with pymupdf.open(current(root, glob)) as doc:
        return "\n".join(page.get_text() for page in doc)


class Takeoff:
    def __init__(self, root):
        rfp = " ".join(_pdf(root, "00_admin/RFP*Amd0002.pdf").split())
        if not all(x in rfp for x in ("3.7 Take-off conventions", "7.33 x 9.33 ft",
                                      "2.155 x cable OD", "ceil(L/40)+ceil(L/80)", "3.8 Pairing")):
            raise ValueError("Verify current estimating basis")

        def read_number(pattern, txt):
            return float(re.search(pattern, txt)[1].replace(",", ""))

        design = " ".join(_pdf(root, "10_criteria/installation/*Rev3.pdf").split())
        self.rise = read_number(r"Rises at .*? ([\d.]+) ft each", design)
        data = _pdf(root, "40_electrical_data/cable/TD*Sheet.pdf")
        self.reel = read_number(r"standard reel is ([\d,]+) ft", data)
        self.cables = {s: (float(k), float(od)) for s, k, od in re.findall(
            r"(?m)^(\S+) (?:AWG|kcmil)\n([\d.]+)\n[\d,]+\n([\d.]+)$", data)}
        quote = _pdf(root, "50_cost/Supplier*pdf")
        self.acsr = set(re.findall(r"(?m)^ACSR-(\S+)$", quote))
        self.ducts = {(m, int(n)): (float(out), float(inside)) for m, n, out, inside in re.findall(
            r"(?m)^(PVC Type EB-20|PVC Schedule 40|Rigid galvanized steel)\n(\d+)\n([\d.]+)\n([\d.]+)$", quote)}
        if not self.cables or not self.acsr or not self.ducts:
            raise ValueError("Missing physical dimensions")

        self.borings = {}
        for log in sorted(root.glob("30_geotech/boring_logs/B-*.csv")):
            if log.is_symlink():
                raise ValueError(log)
            with log.open() as f:
                meta = {a[0]: a[1] for a in csv.reader(f) if len(a) == 2}
            gw = meta["groundwater_depth_ft"]
            xy = float(meta["x_ft"]), float(meta["y_ft"])
            self.borings[xy] = math.inf if gw == "not encountered" else float(gw)
        if not self.borings:
            raise ValueError("Missing boring logs")

        plan = ezdxf.readfile(current(root, "20_drawings/C-101*Rev4.dxf"))
        if plan.units != 2:
            raise ValueError("Expected site feet")
        self.paving = []
        for entity in plan.modelspace().query('LWPOLYLINE[layer=="PAVEMENT"]'):
            pts = {(float(x), float(y)) for x, y in entity.get_points("xy")}
            xs, ys = zip(*pts)
            if len(pts) != 4 or len(set(xs)) != 2 or len(set(ys)) != 2:
                raise ValueError("Expected rectangular paving polygons")
            self.paving.append((min(xs), min(ys), max(xs), max(ys)))

        book = openpyxl.load_workbook(current(root, "20_drawings/A-501*Rev1.xlsx"),
                                      data_only=True, read_only=True)
        self.rooms = {r[0]: (tuple(r[1:5]), r[7]) for r in book.active.values
                      if isinstance(r[1], (int, float))}
        book.close()
        if not self.rooms or not self.paving:
            raise ValueError("Missing room or paving boundaries")

        rfp_doc = "01 11 00 Amd 0002"
        self.register = [dict(document=d, clause=c, requirement=req, value=v, applies_to=a)
                         for d, c, req, v, a in [
            (rfp_doc, "3.7", "Shared banks and manholes", "Divide civil quantities equally by users", "Site"),
            (rfp_doc, "3.7", "Trench width and depth", "Envelope + 12 in width, cover + envelope + 3 in depth", "CE, UE"),
            (rfp_doc, "3.7", "Concrete and steel", "Deduct duct ODs, longitudinal bars plus ties at 3 ft", "CE"),
            (rfp_doc, "3.7", "Narrow trench", "8 in wide, triplex height 2.155 OD, 3 in sand each side", "DB"),
            (rfp_doc, "3.7", "Shield and dewatering allowance", "20 LF per shielded MH, 25 LF per wet MH", "MH"),
            (rfp_doc, "3.7", "Cable footage per set", "Add 6 ft per MH, 18 ft per equipment end and 40 ft per riser pole", "Site"),
            (rfp_doc, "3.8", "Net material basis", "Three conductor feet per circuit foot", "All"),
            ("Q-2608-114", "Note 6", "Trench and displacement", "Supplier conduit OD, not trade size", "CE, UE"),
            ("TD-15AL-133 Rev 3", "4.9", "Maximum reel length", f"{self.reel:g} ft", "MV cable"),
            ("A-501 Rev 1", "Schedule note", "Common wall rating", "Higher of adjacent rooms", "C05"),
            ("PCSFA-IEDS Rev 3", "5.1–5.3", "Rises and seismic supports",
             f"{self.rise:g} ft each, transverse 40 ft and longitudinal 80 ft", "C05")]]
        self.findings = []

    def _paved_length(self, points):
        length = 0.
        for a, b in zip(points, points[1:]):
            overlaps = sorted(i for box in self.paving if (i := _clip(a, b, box)))
            end = 0.
            for lo, hi in overlaps:
                length += max(0., hi - max(end, lo)) * math.dist(a, b)
                end = max(end, hi)
        return length

    def _wet_length(self, points, depth):
        """Intersect the line with the Voronoi cells of wet borings.

        For a candidate nearest bore p, squared distance to p minus that
        to any competing bore is affine along a straight line.
        """
        length = 0.
        for a, b in zip(points, points[1:]):
            for p, gw in self.borings.items():
                if gw >= depth:
                    continue
                lo, hi = 0., 1.
                for q in self.borings:
                    if p == q:
                        continue
                    da, db = (sum((x[i]-p[i])**2 - (x[i]-q[i])**2 for i in (0, 1))
                              for x in (a, b))
                    if da == db:
                        if da > 0 or (da == 0 and p > q):
                            hi = lo
                            break
                    elif db > da:
                        hi = min(hi, da / (da-db))
                    else:
                        lo = max(lo, da / (da-db))
                    if hi <= lo:
                        break
                length += max(0., hi-lo) * math.dist(a, b)
        return length

    def _walls(self, points):
        """Count one penetration at each actual room transition."""
        walls, last = Counter(), None
        for a, b in zip(points, points[1:]):
            intervals = sorted((clip, name) for name, (box, _) in self.rooms.items()
                               if (clip := _clip(a, b, box)))
            for _, name in intervals:
                if last and last != name:
                    walls[max(self.rooms[last][1], self.rooms[name][1])] += 1
                last = name
        return walls

    def _trench(self, add, s, length, cable_od):
        m = s["method"]
        cover = float(s["cover_in"])
        share = _share(s)
        if m == "DB":
            width = 8/12
            height = 2.155*cable_od
            depth = (cover + height + 3)/12
            area = 0.
            sand = width*(height+6)/12
            add("EX-TRCH", length*share)
        else:
            rows, cols, n = (int(s[k]) for k in ("duct_rows", "duct_cols", "duct_size_in"))
            ce = m == "CE"
            od = self.ducts[("PVC Type EB-20" if ce else "PVC Schedule 40", n)][0]
            w, h = [(count*od + 3*(count-1) + (6 if ce else 0))/12 for count in (cols, rows)]
            width, depth, area = w+1, (cover+3)/12+h, w*h
            sand = 0 if ce else width*(h+9/12) - area
            ducts = rows*cols
            add("DUCT-"+m, ducts*length*share, ("EB20-" if ce else "SCH40-")+str(n))
            add("SPACER", ducts*(math.floor(length/5+1e-9)+1)*share)
            add("GND-DB", length*share, "GND-4/0")
            if ce:
                net = area - ducts*math.pi*(od/24)**2
                add("CONC-PL", net*length*share/27, "CONC-3000")
                if s.get("reinforced") == "Y":
                    longitudinal = (6 if w > 30/12 else 4)*0.668*length
                    ties = 2*(w+h-6/12)*0.376*(math.floor(length/3+1e-9)+1)
                    add("REBAR", (longitudinal+ties)*share, "REBAR-4")
        protection = s.get("protective_system")
        slope = float(s["slope_h_per_v"]) if protection == "slope" and depth >= 5 else 0.
        excavation = (width+slope*depth)*depth*length*share/27
        if m != "DB":
            add("EX-MACH", excavation)
        add("SAND-BED", sand*length*share/27, "SAND")
        add("BF-COMP", excavation - (area+sand)*length*share/27)
        add("TAPE", length*share, "TAPE-DET")
        points = _points(s)
        add("PAVE-CUT", self._paved_length(points)*(width+2*slope*depth+2)*share/9, "ASPHALT")
        add("DEWATER", self._wet_length(points, depth)*share)
        if protection == "box" and depth >= 5:
            add("TBOX", length*share)

    def _manhole(self, add, mh):
        share = _share(mh)
        slope = float(mh["slope_h_per_v"]) if mh.get("protective_system") == "slope" else 0.
        x, y, d, base = 7.33, 9.33, 8, 0.5
        def area(z):
            return (x+4+2*z*slope)*(y+4+2*z*slope)
        gross = d*(area(0)+4*area(d/2)+area(d))/6
        rock = area(0)*base
        add("MH-SET", share, "MH-PRECAST")
        add("MH-BASE", rock*share/27, "ROCK-BASE")
        add("EX-MACH", gross*share/27)
        add("BF-COMP", (gross-rock-x*y*(d-base))*share/27)
        if mh.get("protective_system") == "box":
            add("TBOX", 20*share)
        xy = float(mh["x_ft"]), float(mh["y_ft"])
        p = min(self.borings, key=lambda pos: (math.dist(pos, xy), pos))
        if d > self.borings[p]:
            add("DEWATER", 25*share)

    def _building(self, add, mode, points, length, sets, cable, boxes):
        walls = self._walls(points)
        rises = 2*self.rise
        add("PBOX", boxes, "PBOX-36")
        if mode in ("RMC", "EMT"):
            labor, material = ("RMC-5", "RGS-5") if mode == "RMC" else ("EMT-4", "EMT-4IN")
            add(labor, sets*(length + rises), material)
            add("ELBOW-5", sets*(_bends(points)+2), "ELBOW-RGS5")
            add("FIRE-RMC", sets*(walls[1]+walls[2]), "FIRESTOP-RMC5")
        elif mode in ("TRAY-EN", "TRAY-LD"):
            enclosed = mode == "TRAY-EN"
            add("TRAY-24", length, "TRAY-24-SB" if enclosed else "TRAY-24-LD")
            if enclosed:
                add("TRAY-COV", length, "TRAY-COV-24")
            add("TRAY-BOND", length, "BOND-2")
            add("RMC-5", sets*rises, "RGS-5")
            add("ELBOW-5", sets*2, "ELBOW-RGS5")
            sleeve_id = self.ducts["Rigid galvanized steel", 4][1]
            cables_per_sleeve = math.floor(0.4*(sleeve_id/self.cables[cable][1])**2)
            add("FIRE-SLV", walls[2]*sets*math.ceil(3/cables_per_sleeve), "FIRE-SLV-4")
            add("FIRE-RMC", walls[1]*sets, "FIRESTOP-RMC5")
        else:
            raise ValueError(mode)
        add("SEISMIC", math.ceil(length/40)+math.ceil(length/80), "SEISMIC-BR")
        add("PULL-IN", sets*(length+rises+20))
        add("CBL-"+cable, 3*sets*(length+rises+20))
        add("TERM-IN", 6*sets, "TERM-KIT")

    def quantities(self, item, segments, structures, pulls):
        q = defaultdict(float)
        def add(code, value, material=None):
            if not math.isfinite(value) or value < -1e-8:
                raise ValueError((code, value))
            if value > 1e-8:
                q[code] += value
                if material:
                    q[material] += value

        segments = list(segments)
        structures = list(structures)
        cable = item["cable_size"].split()[0]
        area, cable_od = self.cables[cable]
        sets = int(item["sets"])
        mode = item["type"]
        lengths = [float(s["length_ft"]) if "length_ft" in s else _length(_points(s))
                   for s in segments]
        if mode in ("RMC", "EMT", "TRAY-EN", "TRAY-LD"):
            points = [p for i, s in enumerate(segments) for p in _points(s)[int(i > 0):]]
            boxes = sum(s["kind"] == "PULLBOX" for s in structures)
            self._building(add, mode, points, sum(lengths), sets, cable, boxes)
            return dict(q)

        def group(i):
            s = segments[i]
            return s["method"], s.get("bore_id") or ("seg", i)

        oh = buried = direct = 0.
        for (m, _), indices in groupby(range(len(segments)), key=group):
            runs = list(indices)
            s, length = segments[runs[0]], sum(lengths[i] for i in runs)
            if m == "OH":
                oh += length
                continue
            buried += length
            if m in ("JB", "JS", "HDD"):
                ducts = int(s["duct_rows"])*int(s["duct_cols"])
                share = _share(s)
                cover = max(float(segments[i]["cover_in"]) for i in runs)
                if m == "HDD" and ducts not in (2, 4, 6):
                    raise ValueError(f"Unquoted HDD bundle of {ducts} ducts")
                q.setdefault("SUB-"+m, []).append((length, ducts, cover, share))
                if m != "HDD":
                    add("RGS-"+str(int(s["duct_size_in"])), ducts*length*share)
            elif m in ("CE", "UE", "DB"):
                self._trench(add, s, length, cable_od)
                if m == "DB":
                    direct += length
            else:
                raise ValueError(m)

        holes = risers = 0
        for st in structures:
            kind = st["kind"]
            if kind == "MH":
                holes += 1
                self._manhole(add, st)
            elif kind in ("RISER_POLE", "POLE"):
                add("POLE-SET", 1, "POLE-"+str(int(st["pole_height_ft"])))
                add("POLE-HOLE", 1)
                add("XARM", 2 if st["dead_end"] == "Y" else 1, "XARM-ASSY")
                add("GUY", int(st.get("guys") or 0), "GUY-ASSY")
                risers += kind == "RISER_POLE"
            else:
                raise ValueError(kind)
        if oh:
            size = next(t for t in item["overhead_conductor"].split() if t in self.acsr)
            add("STRING", 3*oh*1.015, "ACSR-"+size)
            add("RISER", risers, "RISER-ASSY")

        footage = sets*(buried + 6*holes + 2*(10+8) + 40*risers)
        add("DBC-LAY", sets*direct)
        add("PULL-MV-L" if area >= 250 else "PULL-MV", footage-sets*direct)
        add("CBL-"+cable, 3*footage)
        add("TERM-MV", 6*sets, "TERM-KIT")
        splice_count = sum(max(0, math.ceil(float(p["length_ft"])/self.reel)-1) for p in pulls)
        add("SPLICE-MV", 3*sets*splice_count, "SPLICE-KIT")
        add("FIREPROOF", 12*3*sets*holes, "FIRETAPE")
        return dict(q)


def build(root):
    return Takeoff(Path(root))

