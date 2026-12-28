"""Derive unit prices and a common, two-pass contract roll-up from job documents.

No project output is read. Price the installed quantities first; choose one
alternative per circuit; call set_bond with the sum of those seven prices
through profit; then roll up all alternatives again using that effective rate.
"""
from datetime import date, datetime
from math import inf, isfinite
from pathlib import Path
import json
import re

import openpyxl
import pymupdf


def _usd(text):
    return float(text.replace(",", "").replace("$", ""))


def _single(root, pattern):
    result, = root.glob(pattern)
    return result


def _pdf(root, pattern, pages=None):
    with pymupdf.open(str(_single(root, pattern))) as doc:
        if pages is None:
            pages = range(1, len(doc) + 1)
        return "\n".join(doc[p-1].get_text() for p in pages)


def _book(root, pattern, sheets):
    book = openpyxl.load_workbook(_single(root, pattern), read_only=True, data_only=True)
    try:
        return [[r for r in book[sheet].values if any(r)] for sheet in sheets]
    finally:
        book.close()


def _between(x, lo, hi, a, b):
    return a + (b-a) * ((x-lo)/(hi-lo))


def _escalation(root, study, midpoint):
    tab, = _book(root, "10_criteria/dod/UFS*Data*.xlsx", ["Table 4-2"])
    pairs = sorted((r[5].date(), r[6]) for r in tab if isinstance(r[5], datetime))
    def factor(d):
        return next(_between(d, a, b, f, g) for (a, f), (b, g) in zip(pairs, pairs[1:]) if a <= d <= b)
    return factor(midpoint) / factor(study)


def _profit(rfp):
    # UFC 3-740-05, 11-2.2. Treat the 30-day anchor as month one.
    amount, dur, sub = re.search(
        r"amount of (\$[0-9,]+), the (\d+)-month performance period and (\d+) percent subcontracting", rfp
    ).groups()
    size = _usd(amount)
    w = {
        "Size of the Job": (_between(max(size, 100000), 100000, 5000000, .12, .05)
                            if size < 5000000 else .04 if size <= 10000000 else .03),
        "Period of Performance": _between(min(max(int(dur), 1), 24), 1, 24, .03, .12),
        "Subcontracting": _between(min(float(sub), 80), 0, 80, .12, .03),
    }
    factors = re.findall(r"([\w' ]+)\n(\d+)\n(0\.\d+|per 11-2.2)", rfp)
    if sum(int(rate) for _, rate, _ in factors) != 100:
        raise ValueError("Incomplete profit computation sheet")
    return sum(float(rate) * (w[k] if k in w else float(weight)) for k, rate, weight in factors), w


def _labor(cost, cutoff):
    # Latest supplied modification effective at least ten days ahead of sealed bid.
    choices = []
    for f in (cost / "wage_determinations").glob("*.txt"):
        text = f.read_text(encoding="utf-8-sig")
        num, stamp = re.search(r"General Decision Number:\s*(\w+)\s+([0-9/]+)", text).groups()
        dt = datetime.strptime(stamp, "%m/%d/%Y").date()
        if (cutoff - dt).days >= 10:
            mod = re.search(r"(?m)^[ \t]*(\d+)[ \t]+" + re.escape(stamp), text).group(1)
            choices.append((dt, f"{num} Mod {mod}", text))
    issued, wd, text = max(choices)
    burden, assignment = _book(cost, "Payroll*.xlsx", ["Burden_2026", "Class_Assignment"])
    wc = {str(row[0]): row[3] for row in burden if isinstance(row[3], (int, float))}
    tax = sum(wc[x] for x in ("FICA", "FUTA", "CA_SUI"))
    wages = []
    for craft, group, job, risk in assignment[2:]:
        section = re.split(r"(?m)^\s*[A-Z]{4}\d{4}-\d{3}\s+\d{2}/\d{2}/\d{4}",
                           text.split(group, 1)[1], maxsplit=1)[0]
        # WD group may contain an inapplicable premium in running prose.
        # End-of-line wages always have a second column for the fringe.
        idx = re.search(r"(?:GROUP |LINE CONSTRUCTION: \()(\d+)", job)
        pos = int(idx.group(1)) - 1 if idx else 0
        pairs = re.findall(r"\$\s*([\d.]+)[ \t]+([\d.]+)[ \t]*$", section, re.M)
        base, fringe = map(float, pairs[pos])
        if craft == "SPLICER_IN":
            premium = re.search(r"CABLE SPLICER[^%]*?\b(\d+)% ADDITIONAL", section, re.S)
            base *= (1 + float(premium.group(1)) / 100)
        pct = tax + wc[str(risk)]
        row = dict(wd_group=group, classification=job, base_usd=base, fringe_usd=fringe,
                   burden_pct=pct, loaded_rate_usd=base * (1+pct/100) + fringe)
        wages.append({"class": craft, **row})
    return wages, wd, issued


def _equipment(root, cost, owned):
    inv = _pdf(cost, "Fuel*.pdf")
    fuel = {}
    for product, qty, rate in re.findall(r"(Gasoline,.*|Diesel No\..*)\n(\d+)\n\$([\d.]+)", inv):
        key = "G" if product.startswith("Gasoline") else "D-off"
        fuel.setdefault(key, []).append((int(qty), float(rate)))
    prices = {k: sum(q*p for q, p in v)/sum(q for q, _ in v) for k, v in fuel.items()}
    # Fixed page locators in the issued Region VII PDF: Table 2-1 (engine),
    # Table 2-2 (average hourly rate elements), and p. B-1 (regional prices).
    schedule = "10_criteria/usace/*Vol7*.pdf"
    eng = _pdf(root, schedule, [72, 94, 133, 164, 188, 236])
    elements = _pdf(root, schedule, [280, 288, 299, 308, 315, 330])
    area = _pdf(root, schedule, [423])
    gas, diesel, _ = map(float, re.findall(r"\$([\d.]+)\s+/gal", area))
    ratios = {"G": prices["G"]/gas, "D-off": prices["D-off"]/diesel}
    result = []
    for key, desc in owned.items():
        kind = re.search(r"\b(G|D-off)\s+\$", eng.split(key, 1)[1]).group(1)
        fields = list(map(float, elements.split(key, 1)[1].split()[:8]))
        if abs(sum(fields[:7]) - fields[7]) > .05:
            raise ValueError(f"Unbalanced schedule for {key}")
        ratio = ratios[kind]
        rate = fields[7] + ((fields[2]+fields[3])*(ratio-1) if abs(ratio-1) > .1 else 0)
        src = f"EP 1110-1-8 Region VII Table 2-2, {kind} fuel + FOG x {ratio:.6f}"
        result.append(dict(equipment_id=key, description=desc, source=src, hourly_rate_usd=rate))
    rentals = _pdf(cost, "Rental*.pdf")
    for key, desc, rate in re.findall(r"(RQ-[A-Z]+)\n([^\n]+)\n\$([\d.]+)", rentals):
        result.append(dict(equipment_id=key, description=desc, source="RQ-26-0419", hourly_rate_usd=float(rate)))
    return result, ratios


def _materials(cost, study, sales_tax):
    quote = _pdf(cost, "Supplier*.pdf")
    idx, base = re.search(r"series\s+(WPU\d+)[^\n]+base month [A-Za-z]+ \d{4} \(([\d.]+)\)", quote).groups()
    data = json.loads(_single(cost, "BLS*.json").read_text())
    series, = [r for r in data["Results"]["series"] if r["seriesID"] == idx]
    # The supplied publication snapshot includes through the prior month.
    yr, mo, ppi = max((int(r["year"]), int(r["period"][1:]), float(r["value"]))
                      for r in series["data"] if r["period"] != "M13" and
                      (int(r["year"]), int(r["period"][1:])) < (study.year, study.month))
    ratio = ppi / float(base)
    lines = re.findall(r"(?:^|\n)(\d+)\n([A-Z0-9./-]+)\n([^$]*?)\n(LF|EA|LB|CY|SY)\n\$([\d,.]+)\n(\d+)\s*%", quote)
    if not lines or len(lines) != int(lines[-1][0]):
        raise ValueError("Incomplete supplier quote")
    rates = {}
    for _, code, desc, unit, rate, waste in lines:
        adj = ratio if "(I)" in desc else 1.
        rates[code] = (unit, _usd(rate)*(1+float(waste)/100)*adj*(1+sales_tax/100))
    return rates, f"{idx} {yr}-{mo:02}: {ppi}/{base}", ratio


def _composition(root, cost, wages):
    units, crews, notes = _book(cost, "Labor*.xlsx", ["LaborUnits", "Crews", "Notes"])
    owned = {r[3]: r[4] for r in crews[3:] if "(owned," in r[2]}
    equipment, ratios = _equipment(root, cost, owned)
    hourly = {r["equipment_id"]: r["hourly_rate_usd"] for r in equipment}
    loaded = {r["class"]: r["loaded_rate_usd"] for r in wages}
    totals = {}
    for name, n, resource, code, _, _, count in crews[3:]:
        row = totals.setdefault(name, [0., 0., 0, n])
        if resource == "Labor":
            row[0] += count * loaded[code]
            row[2] += count
        else:
            row[1] += count * hourly[code]
    crew_rates = {}
    for name, (pay, tools, count, size) in totals.items():
        if count != size:
            raise ValueError(f"Crew headcount conflict for {name}")
        crew_rates[name] = (pay/size, tools/size)
    a, b = re.search(r"MH x (\d+)/(\d+)", notes[0][0]).groups()
    eff = float(a)/float(b)
    pull, truck = (float(re.search(r"use ([\d.]+) multiplier", r[0]).group(1)) for r in notes[1:3])
    heavy = float(re.search(r"use ([\d.]+) MH/ft", notes[3][0]).group(1))
    costs = {}
    for code, _, unit, qty, basis, name, _ in units[4:]:
        if "P-405" in basis:
            qty *= eff
            if code in ("PULL-MV", "DBC-LAY"):
                qty *= pull
            if code in ("XARM", "GUY", "STRING"):
                qty *= truck
        costs[code] = (unit, qty, name)
    return equipment, crew_rates, costs, heavy*eff*truck, ratios


class Estimate:
    """Unit-rate catalogue. Dollar amounts are unrounded until display."""

    def __init__(self, root):
        cost = root / "50_cost"
        rfp = _pdf(root, "00_admin/RFP*0002.pdf")
        def d(label):
            return date.fromisoformat(re.search(re.escape(label) + r" (\d{4}-\d\d-\d\d)", rfp).group(1))
        study, bid = d("Study date"), d("Bid opening (sealed bidding)")
        midpoint = d("midpoint of construction")
        self.duration = int(re.search(r"duration (\d+)\s+months", rfp).group(1))
        tax = float(re.search(r"([\d.]+) percent sales tax", rfp).group(1))
        self.labor, wd, published = _labor(cost, bid)
        self.materials, quoted, self.ppi = _materials(cost, study, tax)
        self.equipment, self.crews, self.units, self.heavy_mh, ratios = _composition(root, cost, self.labor)
        self._quotes(cost)
        profit, weights = _profit(rfp)
        esc = _escalation(root, study, midpoint)
        def pct(label):
            return float(re.search(label + r" ([\d.]+) percent", rfp).group(1))
        self.params = dict(jooh_pct=pct("JOOH"), hooh_pct=pct("HOOH"), profit_pct=profit, bond_rate_pct=0.,
                           escalation_factor=esc, contingency_pct=pct("Design contingency"), sioh_pct=pct("SIOH"),
                           area_cost_factor_applied=1., wage_determination=wd)
        self.register = []
        self.findings = []
        self._references(cost, wd, published, bid, quoted, ratios, tax, weights, study, midpoint)

    def _quotes(self, cost):
        def rates(text):
            return [_usd(n) for n in re.findall(r"\$[\d,]+\.\d{2}", text)]
        hdd = _pdf(cost, "Subcontract*ADD*.pdf")
        self.foot = {int(n):_usd(v) for n, v in re.findall(r"(\d+) conduits\n\$([\d.]+)", hdd)}
        self.pits, self.minimum = rates(hdd)[-2:]
        limit, premium = re.search(r"exceeding (\d+) in\s+(\d+) %", hdd).groups()
        self.depth, self.premium = float(limit), float(premium)/100
        cross = _pdf(cost, "Subcontract*PJB*.pdf")
        self.jb, self.js = rates(cross)[:3], rates(cross)[3:]
        letter = _pdf(cost, "Surety*.pdf")
        self.blocks = [_usd(v) for v in re.findall(r"(?m)^(?:First|Next) \$([\d,]+)", letter)] + [inf]
        self.rates = rates(letter)
        months, surcharge = re.search(r"exceeds (\d+)\s+months, a surcharge of ([\d.]+) %", letter).groups()
        self.surcharge = 1 + max(self.duration-int(months), 0)*float(surcharge)/100
        if len(self.blocks) != len(self.rates):
            raise ValueError("Incomplete bond letter")

    def _references(self, cost, wd, issued, bid, quoted, ratios, tax, weights, study, midpoint):
        def req(doc, clause, text, value, where="All items"):
            self.register.append(dict(document=doc, clause=clause, requirement=text, value=value, applies_to=where))
        def defect(doc, loc, issue, action):
            self.findings.append(dict(document=doc, location=loc, defect=issue, correction=action))
        rfp = "01 11 00 Amd 0002"
        req(rfp, "2.1-2.2, 3.2", "Use designated crafts. Apply statutory taxes and WC to base only.",
            "Crew mean, no base premium. Splicing inside adds 5% to base only.")
        req("29 CFR 1.6", "(c)(2)(ii)(A)", "Apply WD revision issued at least ten days before sealed bid.",
            f"{wd}, {issued}, {(bid-issued).days} days before {bid}")
        req("PCEC Labor Unit Database 2026.1", "Notes 1-4, 7", "Convert only P-405 hours, match crew and equipment counts.",
            "67/80 efficiency. 0.85 for mechanical puller or bucket truck on designated units.")
        req("EP 1110-1-8 (2021), Region VII (2016)", "3.9-3.10, Table 2-2, B-1",
            "Scale average fuel and FOG where job prices differ over 10%.",
            f"FSI-0826-2207 gas x{ratios['G']:.6f}, diesel off-road x{ratios['D-off']:.6f}", "Owned equipment")
        req("RQ-26-0419", "Terms 1-4", "Use hourly rate including fuel and tax. Crew supplies operator.",
            "Unit count x crew hours", "Rental equipment")
        req("Q-2608-114", "Notes 2-3, RFP 3.4", "Use waste, index marked lines only, then tax.",
            f"{quoted}, sales tax {tax:g}%", "Materials")
        req("ADD-26-311", "Pricing 1-4", "Include conduit, charge depth premium before per-bore minimum.",
            f"{self.premium:.0%} above {self.depth:g} in, minimum USD {self.minimum:g}", "HDD")
        req("PJB-8817", "A-B", "Count pits once, prime furnishes RGS.", "JB first + additional, JS casing + carriers", "JB/JS")
        req("UFS 3-701-01 (2026)", "4-1.1", "Omit area adjustment on detailed take-offs.", 1.)
        req("UFC 3-740-05 C1", "11-2.1, 11-2.2, RFP 3.6", "Apply weighted profit after both overheads.",
            "Size, period, subcontract weights " + ", ".join(f"{v:.7f}" for v in weights.values())
            + f". Profit {self.params['profit_pct']:.7f}%.")
        req("Sierra Surety 2026", "Class B, RFP 3.6", "Tiered bond on recommended subtotal through profit.",
            f"Time adjustment x{self.surcharge:.3f}. One effective rate for all alternatives.")
        req("UFS 3-701-01, data tables", "Table 4-2, RFP 1.1 and 3.6", "Interpolate by day and take midpoint/study ratio.",
            f"{midpoint} / {study} = {self.params['escalation_factor']:.8f}")
        req("UFC 3-740-05 C1", "13-3.2, RFP 3.6", "Include contingency in base for SIOH.",
            f"{self.params['sioh_pct']:g}% of contract plus contingency")
        summary, = _book(cost, "Government*.xlsx", ["Summary"])
        local = next(r[2] for r in summary if str(r[0]) == '2')
        if local != 1:
            defect("Government Estimate Template FY26", "Summary lines 2-3, UFS 3-701-01 4-1.1",
                   f"Area cost factor {local:g} would adjust already local detailed prices a second time.",
                   "Use 1.00 for this bottom-up estimate.")
        defect("Attachment J-3, CA20260022", "Modification 2, 01 11 00 2.1",
               f"Mod 2 attached, but {wd} issued {issued} before the ten-day cutoff for {bid}.",
               f"Use {wd} per 29 CFR 1.6(c)(2)(ii)(A). Recheck for revisions before opening.")

    @property
    def markups(self):
        return [dict(parameter=k, value=v) for k, v in self.params.items()]

    def set_bond(self, prebond_usd):
        if not isfinite(prebond_usd) or prebond_usd <= 0:
            raise ValueError("Need positive combined pre-bond recommendations")
        premium, left = 0., prebond_usd
        for block, rate in zip(self.blocks, self.rates):
            premium += min(left, block) * rate / 1000
            left -= min(left, block)
        self.params["bond_rate_pct"] = 100 * premium * self.surcharge / prebond_usd
        return self.params["bond_rate_pct"]

    def sub(self, code, length_ft, ducts, cover_in=0., share=1.):
        """Price a complete crossing before splitting its common cost."""
        if not (0 < share <= 1 and length_ft > 0 and int(ducts) == ducts and ducts > 0):
            raise ValueError("Invalid crossing")
        if code == "SUB-HDD":
            price = self.foot[ducts] * length_ft
            if cover_in > self.depth:
                price *= 1 + self.premium
            return max(self.minimum, self.pits + price) * share
        if code == "SUB-JB":
            first, extra, pits = self.jb
            return (pits + length_ft * (first + extra*(ducts-1))) * share
        if code == "SUB-JS":
            casing, carrier, pits = self.js
            return (pits + length_ft * (casing + carrier*ducts)) * share
        raise KeyError(code)

    def price(self, item_id, type_code, quantities):
        lines = []
        heavy = sum(quantities.get(k, 0) for k in self.materials if k.startswith("ACSR-") and "/" not in k)
        all_acsr = sum(quantities.get(k, 0) for k in self.materials if k.startswith("ACSR-"))
        for code, value in quantities.items():
            if not value:
                continue
            qty = value
            mh = pay = equip = mat = sub = 0.
            if code in self.units:
                unit, per, crew = self.units[code]
                if code == "STRING" and all_acsr:
                    per += (self.heavy_mh-per)*heavy/all_acsr
                mh = qty * per
                labor, tools = self.crews[crew]
                pay, equip = mh*labor, mh*tools
            elif code in self.materials:
                unit, rate = self.materials[code]
                mat = qty * rate
            elif code in ("SUB-HDD", "SUB-JB", "SUB-JS"):
                if isinstance(value, (float, int)):
                    unit, sub = "USD", value
                else:
                    unit = "LF"
                    qty = sum(b[0] * (b[3] if len(b) > 3 else 1.) for b in value)
                    sub = sum(self.sub(code, *b) for b in value)
            else:
                raise KeyError(f"{item_id}/{type_code}: unknown take-off {code}")
            if not (isfinite(qty) and qty > 0):
                raise ValueError(f"Invalid take-off {code}: {qty}")
            lines.append(dict(item_id=item_id, type=type_code, code=code, quantity=qty, unit=unit, labor_mh=mh,
                              labor_usd=pay, equipment_usd=equip, material_usd=mat, subcontract_usd=sub))
        return lines

    def rollup(self, line_totals, length):
        m = self.params
        direct = sum(line_totals[k] for k in ("labor_usd", "equipment_usd", "material_usd", "subcontract_usd"))
        job = direct*m["jooh_pct"]/100
        home = (direct+job)*m["hooh_pct"]/100
        base = direct+job+home
        profit = base*m["profit_pct"]/100
        bond = (base+profit)*m["bond_rate_pct"]/100
        escal = (base+profit+bond)*(m["escalation_factor"]-1)
        contract = base+profit+bond+escal
        reserve = contract*m["contingency_pct"]/100
        sioh = (contract+reserve)*m["sioh_pct"]/100
        total = contract+reserve+sioh
        return dict(direct_cost_usd=direct, jooh_usd=job, hooh_usd=home, profit_usd=profit, bond_usd=bond,
                    escalation_usd=escal, contract_cost_usd=contract, contingency_usd=reserve, sioh_usd=sioh,
                    total_project_cost_usd=total, cost_per_lf_usd=total/length)


def build(root):
    return Estimate(Path(root))

