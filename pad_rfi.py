"""Resolve decision scope from closed RFIs and the referenced design manual.
A conflict is a reason to withhold the project-specific package.
"""
from dataclasses import dataclass
import re


def require(condition, field):
    if not condition:
        raise ValueError("unresolved basis: " + field)


def clean(value):
    require(isinstance(value, str) and value.strip() and value[0] != "=", "source cell")
    return " ".join(value.lower().replace("–", "-").split())


def single(regex, text, field):
    hits = re.findall(regex, text)
    require(len(hits) == 1, field)
    return hits[0]


def rigid_ratio(pages):
    # The flexible-load range and general field observations are different cases.
    hits = []
    for page, raw in enumerate(pages, 1):
        line = " ".join(raw.lower().split())
        if "structure foundation support under rigid" not in line:
            continue
        pattern = (r"structure foundation support under rigid footings?\s+"
                   r"(?:a [a-z ]+ )?stress ratio\s*\((\d+(?:\.\d+)?)\)"
                   r"\s+may be considered\b")
        value = float(single(pattern, line, "rigid support"))
        require(1 < value < 100, "concentration factor range")
        hits.append((value, page))
    require(len(hits) == 1, "manual edition or conflicting factors")
    return hits[0]


@dataclass(frozen=True)
class Policy:
    ref: dict
    period: str
    phase: int
    spacing: float
    ns: float
    page: int
    pitch: float
    floor: float
    widths: int
    methods: int

    def depth(self, width):
        return max(self.floor, self.widths * width)

    def entries(self):
        """Column headings are authored here. Numbers and references come from the sources."""
        r = self.ref
        return [
            (r["climate"], "Current AFI product", self.period),
            (r["preliminary"], "Exclude preliminary pressure", "site analysis"),
            (r["ratio"], f"Rigid supports, FHWA PDF p. {self.page}", self.ns),
            (r["parcel"], "Adjacent property excluded", "site data only"),
            (r["piles"], f"Phase {self.phase} deep option", "comparison only"),
            (r["spacing"], f"Below {self.spacing:g}B, study individual units", "no overlap factor"),
            (r["compression"], "Midpoint integration with 2:1 spread",
             f"{self.pitch:g} ft to max({self.widths}B,{self.floor:g} ft)"),
            (r["capacity"], f"{self.methods} methods, one net pressure", "conservative envelope"),
        ]


TOPICS = {
    "climate": r"air[- ]freezing",
    "preliminary": r"presumptive",
    "ratio": r"(?:pier|aggregate).*stress ratio",
    "parcel": r"adjacent (?:parcel|property)",
    "piles": r"deep foundation",
    "spacing": r"footing spacing",
    "compression": r"settlement method",
    "capacity": r"bearing[- ]capacity methods",
}

NUMBERS = dict(one=1, two=2, three=3, four=4, five=5, six=6)


def number(s):
    return NUMBERS[s] if s in NUMBERS else int(s)


def guard_scope(topic, text):
    # Require a known purpose for each sentence, including a late addendum.
    # Multiple decisions or a qualified/withdrawn answer require manual review.
    require(not re.search(
        r"\b(?:revok\w*|rescind\w*|invalid\w*|cancel(?:s|led)? response|void\w*|"
        r"disregard|retract\w*|replac\w*|withdraw\w*|revis\w*|defer\w*|pending|"
        r"clarification|conditional|amend\w* answer|but now|permitted|not valid)\b",
        text), topic)
    scope = {
        "climate": (r"current .*governs", r"\d{4}-\d{4}.*superseded"),
        "piles": (r"comparison.*will not accept",),
        "spacing": (r"preliminary", r"combined footings", r"individual units.*no reduction"),
        "compression": (r"compression.*stress", r"equation.*zone",
                        r"depth.*width", r"uniform layers.*mid-height",
                        r"not the settlement method"),
        "capacity": (r"analyses", r"net allowable", r"does not exceed.*not more permissive",
                     r"least of .*accepted", r"one-sided.*settlement"),
    }
    if topic in scope:
        clauses = re.split(r"(?<=[.!?])\s+", text)
        roles = []
        for clause in clauses:
            matches = [i for i, pat in enumerate(scope[topic]) if re.search(pat, clause)]
            require(len(matches) == 1, topic)
            roles.extend(matches)
        require(sorted(roles) == list(range(len(scope[topic]))), topic)


def resolve(rows, county, frost, ratio):
    head, *body = rows
    columns = list(map(clean, head))
    require(len(set(columns)) == len(columns) and
            set("rfi_no subject question answer status".split()) <= set(columns), "columns")
    ids, ref, data = set(), {}, {}
    for row in body:
        if all(x is None for x in row):
            continue
        item = dict(zip(columns, row))
        code = clean(item["rfi_no"]).upper()
        require(re.fullmatch(r"RFI-\d+", code) and code not in ids, "duplicate or missing reference")
        ids.add(code)
        subject = clean(item["subject"])
        topics = [k for k, rx in TOPICS.items() if re.search(rx, subject)]
        if not topics:
            # Do not silently discard a conflicting replacement with a new heading.
            require(not re.search(r"supersed|override|revis|withdraw|amend|clarif|revok|rescind|retract|RFI-\d+", subject + " " + clean(item["answer"]), re.I), "new scope")
            continue
        require(len(topics) == 1 and topics[0] not in data, "ambiguous topic")
        key = topics[0]
        require(clean(item["status"]) == "closed", key)
        question, answer = clean(item["question"]), clean(item["answer"])
        require(not re.search(r"\b(?:override|instead|withdrawn|except|unless|correction|reversed|cancelled response|reopened|amended answer|however)\b", answer), key)
        guard_scope(key, answer)
        ref[key], data[key] = code, (question, answer)
    require(data.keys() == TOPICS.keys(), "incomplete decisions")
    letter = clean(county)
    q, a = data["climate"]
    periods = re.findall(r"\b\d{4}-\d{4}\b", a)
    require("current" in a and "governs" in a and "superseded" in a and "not" not in a and
            periods == [frost["afi_product_period"], frost["superseded_product_period"]] and
            all(p in letter for p in periods), "climate period")
    q, a = data["preliminary"]
    require("presumptive" in q and re.fullmatch(r"no\.\s+[^.]*preliminary [^.]*\.\s+a site-specific analysis is required[^.]*\.", a) and
            "may not be used" in letter and "site-specific" in letter and "not required" not in letter,
            "bearing authority")
    q, a = data["ratio"]
    require("rigid" in q and re.fullmatch(r"use [^.]*fhwa [^.]*rigid footings\.\s+[^.]*vendor [^.]*not accepted\.", a)
            and not re.search(r"\d|\bnot\b", a.split(".")[0]), "rigid or flexible loading")
    ns, page = ratio
    q, a = data["parcel"]
    require("report" in q and re.fullmatch(r"no\. different (?:site|property)\. information only\.?", a), "site applicability")
    q, a = data["piles"]
    phase = int(single(r"will not accept a deep[- ]foundation alternative in phase (\d+)\b", a, "phase"))
    require("piles" in q and "comparison" in a and not re.search(r"(?:will|may) accept|permitted|approved", a), "owner scope")
    q, a = data["spacing"]
    spacing = float(single(r"at least ([\d.]+) times the width", q, "spacing multiplier"))
    require(0 < spacing < 10 and f"phase {phase}" in q and f"phase {phase}" in a and
            "combined footings" in a and "individual units" in a and
            re.search(r"apply no reduction factor for overlapping [^.]+\.$", a) and
            not re.search(r"apply (?:a |the |\d)|do not|% reduction", a), "interaction")
    q, a = data["compression"]
    require("settlement" in q and a.startswith("apply layered elastic compression") and
            "2 vertical to 1 horizontal" in a and "mid-height" in a and "not the settlement method" in a and
            not re.search(r"\b(?:do not|change|bottom of each|top of each|replace|alternate|must|rather)\b", a), "midpoint method")
    widths = number(single(r"depth of (\w+) times the footing width", a, "width multiple"))
    floor = float(single(r"no case less than ([\d.]+) ft\b", a, "integration floor"))
    pitch = float(single(r"uniform layers ([\d.]+) ft thick\b", a, "layer step"))
    # Restrict to meshes that align with the geometry grid and integer pier cutoffs.
    require(1 <= widths <= 12 and 1 <= floor <= 200 and 1/64 <= pitch <= .25 and
            (.25/pitch).is_integer() and (floor/pitch).is_integer() and
            len(re.findall(r"\b[\d.]+ ft\b", a)) == 2, "mesh")
    q, a = data["capacity"]
    methods = number(single(r"perform the (\w+) analyses", a, "capacity methods"))
    require(methods == number(single(r"minimum of (\w+) widely", q, "method count")) == 3 and
            "one net allowable" in a and "not more permissive" in a and
            "does not exceed" in a and re.search(r"least of the \w+ methods[^.]*accepted without penalty\.", a)
            and not re.search(r"less conservative|may exceed|use the (?:highest|largest|maximum)|not accepted", a), "capacity envelope")
    return Policy(ref, periods[0], phase, spacing, ns, page, pitch, floor, widths, methods)
