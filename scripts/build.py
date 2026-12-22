#!/usr/bin/env python3
"""Build docs/ (the published site) from companies/*.toml, data/ and site/.

    python3 scripts/build.py

Reads every company file, checks it, and writes docs/index.html (the map), docs/about.html (sources
and methods), docs/brief.html (printable sector briefs), all framed in the Notre Dame web theme from
site/partials/, plus docs/data.js (everything the pages need) and the scripts and stylesheet from
site/. The GitHub Action runs the same command on every push.
Needs Python 3.11 or newer (for tomllib), and the theme: scripts/fetch_theme.sh once per clone.
"""
import datetime, json, os, sys, tomllib, shutil, re, hashlib
import humanoid, opportunity

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
THEME = os.environ.get("THEME_DIR") or P(".theme")
GENERIC_DOMAINS = {"gmail.com", "yahoo.com", "hotmail.com", "aol.com", "outlook.com", "facebook.com", "linkedin.com", "comcast.net", "att.net", "sbcglobal.net", "msn.com", "google.com", "sites.google.com"}

def read(*a):
    with open(P(*a), encoding="utf-8") as fh:
        return fh.read()

def load_toml(path):
    with open(path, "rb") as fh:
        return tomllib.load(fh)

def check(c, path, sectors):
    problems = []
    for k in ("name", "city", "state", "sector", "products"):
        if not c.get(k):
            problems.append("missing %s" % k)
    if c.get("sector") and c["sector"] not in sectors:
        problems.append("sector %r is not in data/sectors.toml (%s)" % (c["sector"], ", ".join(sectors)))
    if ("lat" in c) != ("lon" in c):
        problems.append("lat and lon must both be given, or neither")
    if c.get("employees") is not None and not isinstance(c["employees"], int):
        problems.append("employees must be a whole number")
    if c.get("employees_scope") not in (None, "site", "company"):
        problems.append("employees_scope must be \"site\" or \"company\"")
    if c.get("employees_quality") not in (None, "reported", "estimate"):
        problems.append("employees_quality must be \"reported\" or \"estimate\"")
    if c.get("location_precision") not in (None, "address", "city"):
        problems.append("location_precision must be \"address\" or \"city\"")
    if problems:
        sys.exit("%s: %s" % (os.path.relpath(path, ROOT), "; ".join(problems)))

def headcount_year(note):
    years = re.findall(r"\b(19[89]\d|20[0-3]\d)\b", note or "")
    return max(years) if years else ""

def headcount_quality(c):
    if not c.get("employees"):
        return ""
    note = (c.get("employees_note") or "").lower()
    return "estimate" if re.search(r"estimate|aggregator|range|approx|about|planned", note) else "reported"

def domain(u):
    u = (u or "").lower().strip()
    for pfx in ("https://", "http://", "www."):
        if u.startswith(pfx):
            u = u[len(pfx):]
    return u.split("/")[0]

LEGAL_PART = re.compile(r"^(inc|incorporated|llc|l\.?l\.?c|corp|corporation|co|company|ltd|lp|llp)\.?$", re.I)
LEGAL = re.compile(r"[,\s]+(inc|incorporated|llc|l\.l\.c|corp|corporation|co|company|ltd|lp|llp)\.?$", re.I)

def base_name(name):
    """The company name without plant, division or site qualifiers: 'Skyline Corp., Bristol Div.' -> 'Skyline Corp.',
    'Lippert Components, Inc., Plt. 37' -> 'Lippert Components, Inc.', 'Damon Corp. (HQ)' -> 'Damon Corp.'."""
    name = re.sub(r"\s*\(hq\)\s*", " ", name, flags=re.I).strip()
    parts = [p.strip() for p in name.split(",") if p.strip()]
    keep = parts[:1]
    for p in parts[1:]:
        if not LEGAL_PART.match(p):
            break
        keep.append(p)
    return ", ".join(keep) if keep else name

def group_key(name):
    b = LEGAL.sub("", LEGAL.sub("", base_name(name))).lower()
    return re.sub(r"[^a-z0-9]+", " ", b).strip()

RECYCLING = "Recycling & recovery"   # resource providers: on the map, not counted as manufacturers

def is_manufacturer(c):
    """Whether a company file counts as a manufacturer in the site's counts. Investors, universities and
    anchors never do, nor does anything in the "Capital & anchors" or "Recycling & recovery" sectors (recyclers are counted
    separately, as resource providers); `manufacturer = true/false` in the file wins; a NAICS 31-33 code counts; software and
    services firms and SBIR research firms with no evidence of production do not; other hand-written
    company entries do (they were added as manufacturers)."""
    if c.get("kind", "company") != "company" or c.get("sector") in ("Capital & anchors", RECYCLING):
        return False
    if "manufacturer" in c:
        return bool(c["manufacturer"])
    if str(c.get("naics", "")).strip()[:2] in ("31", "32", "33"):
        return True
    if c.get("sector") == "Software & services" or list(c.get("products", [])) == ["SBIR/STTR research and development"]:
        return False
    return True

def assign_groups(companies):
    """Plants of one company share a group: explicit `parent` first, then a shared website domain, then the same base name."""
    from collections import defaultdict
    by_parent, by_dom, by_base = defaultdict(list), defaultdict(list), defaultdict(list)
    for o in companies:
        if o["parent_field"]:
            by_parent[o["parent_field"]].append(o)
        d = domain(o["website"])
        if d and d not in GENERIC_DOMAINS and not o["standalone"]:
            by_dom[d].append(o)
        by_base[group_key(o["name"])].append(o)
    for o in companies:
        o["group"], o["parent"] = o["id"], ""
    from collections import Counter
    def label_for(ms):
        hq = [o for o in ms if re.search(r"\(hq\)", o["name"], re.I)]
        if hq:
            return base_name(hq[0]["name"])
        common = Counter(base_name(o["name"]) for o in ms).most_common()
        return common[0][0] if common[0][1] > 1 else min((base_name(o["name"]) for o in ms), key=len)
    def tie(members, label):
        gid = "g-" + re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
        for o in members:
            if o["group"] == o["id"]:
                o["group"], o["parent"] = gid, label
    for label, ms in by_parent.items():
        tie(ms, label)
    for d, ms in by_dom.items():
        if len(ms) > 1:
            tie(ms, label_for(ms))
    for k, ms in by_base.items():
        ms = [o for o in ms if not o["standalone"]]
        if k and len(ms) > 1:
            tie(ms, label_for(ms))
    for o in companies:          # a group of one is not a group
        pass
    from collections import Counter
    sizes = Counter(o["group"] for o in companies)
    for o in companies:
        if sizes[o["group"]] == 1:
            o["group"], o["parent"] = o["id"], ""
        o.pop("parent_field", None); o.pop("standalone", None)

def bls_month(bls):
    """The latest month in the CES series, e.g. "September 2026"."""
    ms = [m["months"][-1][0] for m in (bls.get("ces") or {}).values() if m.get("months")]
    if not ms:
        return "not yet pulled"
    y, m = max(ms).split("-")
    return datetime.date(int(y), int(m), 1).strftime("%B %Y")

def _aq_receivers(handlers):
    """Tons of EPA-flagged wastewater sent to each receiving facility (or managed on site), and how many sites sent it;
    a stream sent to several receivers is split evenly among them, since the report does not say how much went where."""
    agg = {}
    for h in handlers:
        for s in h["streams"]:
            for i in s["receivers"]:
                a = agg.setdefault(i, [0.0, set(), {}])
                a[0] += s["tons"] / len(s["receivers"])
                a[1].add(h["id"])
                if h.get("company"):
                    a[2][h["company"]] = a[2].get(h["company"], 0) + s["tons"] / len(s["receivers"])
    return agg

def rare_earth_magnets(companies):
    """Hand-written notes on rare-earth magnets in local products and scrap (data/rare_earth_magnets.toml);
    company files become links, and a file that is not on the map stops the build."""
    path = P("data", "rare_earth_magnets.toml")
    if not os.path.exists(path):
        return {}
    d, ids = load_toml(path), {o["id"] for o in companies}
    for e in d.get("entry", []):
        e["companies"] = []
        for f in e.get("files", []):
            cid = re.sub(r"[^a-z0-9]+", "-", f.lower()).strip("-")
            if cid not in ids:
                sys.exit("data/rare_earth_magnets.toml: %s is not a company on the map" % f)
            e["companies"].append(cid)
    return d


def main():
    sectors_t = load_toml(P("data", "sectors.toml"))["sector"]
    sectors = [s["name"] for s in sectors_t]
    places = load_toml(P("data", "places.toml"))
    cities = {c["name"]: (c["lat"], c["lon"]) for c in places["city"]}

    companies, closed, removed, presumed, closed_on = [], [], [], [], {}
    for name in sorted(os.listdir(P("companies"))):
        if not name.endswith(".toml"):
            continue
        path = P("companies", name)
        c = load_toml(path)
        check(c, path, sectors)
        if c.get("closed"):
            # kept on file so the importers do not add it again, but not shown
            closed.append(name); closed_on[re.sub(r"[^a-z0-9]+", "-", name[:-5].lower()).strip("-")] = str(c["closed"])[:4]; continue
        if c.get("presumed_closed"):
            # an imported record that a check found closed or without any current trace: not shown, since listing a plant
            # that does not exist is worse than missing one; a same-name OSHA filing or a dated source brings it back
            presumed.append(name); continue
        if c.get("removed"):
            # taken off the map (duplicate, not a manufacturer, outside the region); kept on file for the same reason
            if not c.get("removed_reason"):
                sys.exit("%s: removed needs a removed_reason" % name)
            removed.append(name); continue
        cid = re.sub(r"[^a-z0-9]+", "-", name[:-5].lower()).strip("-")
        if "lat" in c:
            lat, lon, prec = float(c["lat"]), float(c["lon"]), c.get("location_precision", "address")
        else:
            if c["city"] not in cities:
                sys.exit("%s: no lat/lon, and city %r is not in data/places.toml; add lat/lon (scripts/geocode.py) or the city"
                         % (name, c["city"]))
            lat, lon = cities[c["city"]]; prec = "city"
        companies.append({
            "id": cid, "name": c["name"], "kind": c.get("kind", "company"), "city": c["city"], "state": c["state"],
            "addr": c.get("address", ""), "website": c.get("website", ""), "lat": lat, "lon": lon, "prec": prec,
            "sector": c["sector"], "tags": list(c["products"]), "emp": c.get("employees") or None,
            "emp_scope": c.get("employees_scope", "site"), "emp_note": c.get("employees_note", ""),
            "blurb": c.get("description", ""), "naics": str(c.get("naics", "")), "certs": list(c.get("certifications", [])),
            "source": c.get("source", "company website, filings, press and directories"), "updated": str(c.get("updated", "")),
            "uei": c.get("uei", ""), "cage": c.get("cage", ""), "formerly": c.get("formerly", ""), "status": c.get("status_note", ""), "parent_field": c.get("parent", ""), "standalone": bool(c.get("standalone")),
            "emp_year": str(c.get("employees_year") or headcount_year(c.get("employees_note", ""))),
            "emp_quality": c.get("employees_quality") or headcount_quality(c),
            "hum_add": list(c.get("humanoid", [])), "hum_not": list(c.get("humanoid_not", [])),
            "hum_ev": c.get("humanoid_evidence", "inferred"), "hum_note": c.get("humanoid_note", ""),
            "mfg": is_manufacturer(c), "occupant": c.get("osha_occupant", ""), "recovers": list(c.get("recovers", [])),
            "unconf": (c.get("unconfirmed_reason") or "address unconfirmed") if c.get("unconfirmed") else "",
        })
    # spread companies that share one address in a small ring (in degrees)
    import math
    from collections import defaultdict
    grp = defaultdict(list)
    for o in companies:
        grp[(round(o["lat"], 4), round(o["lon"], 4))].append(o)
    for k, os_ in grp.items():
        if len(os_) > 1:
            for i, o in enumerate(os_):
                a = 2 * math.pi * i / len(os_)
                o["lat"] = round(o["lat"] + 0.0045 * math.sin(a), 5); o["lon"] = round(o["lon"] + 0.006 * math.cos(a), 5)

    assign_groups(companies)
    # sidecar datasets produced by the pull scripts (optional; the build works without them)
    def sidecar(name):
        try:
            return json.load(open(P("data", name)))
        except FileNotFoundError:
            return {"companies": {}}
    federal, fda, qcew, sbir, patents = sidecar("federal.json"), sidecar("fda.json"), sidecar("qcew.json"), sidecar("sbir.json"), sidecar("patents.json")
    bls = sidecar("bls.json")
    qwi, bea, taskfit = sidecar("qwi.json"), sidecar("bea.json"), sidecar("task_fit.json")
    warn = sidecar("warn.json")
    census = sidecar("census.json")
    show_ndr = load_toml(P("data", "opportunity.toml")).get("display", {}).get("nd_research", False)
    ndr = sidecar("nd_research.json") if show_ndr else {}   # pulled every month; shown only when switched on
    for o in companies:
        f = federal["companies"].get(o["id"]); o["federal"] = {"contracts": f["contracts"], "grants": f["grants"], "total": f["total"]} if f else None
        sb = sbir["companies"].get(o["id"]); o["sbir"] = {"count": sb["count"], "amount": sb["amount"], "agencies": sb.get("agencies", [])} if sb else None
        pt = patents["companies"].get(o["id"]); o["patents"] = {"count": pt["count"], "latest": pt.get("latest", [])} if pt else None
        d = fda["companies"].get(o["id"])
        if d:
            o["certs"] = o["certs"] + ["FDA registered device establishment"]
            o["fda"] = {"fei": d.get("fei"), "types": d.get("establishment_types", []), "devices": d.get("device_names", [])}
    # organizations with a Notre Dame (iNDustry Labs) senior-leadership relationship (data/nd_relationships.toml)
    ndrel = load_toml(P("data", "nd_relationships.toml")) if os.path.exists(P("data", "nd_relationships.toml")) else {}
    by_id = {o["id"]: o for o in companies}
    nd_ids = set()
    for org in ndrel.get("org", []):
        for f in org.get("files", []):
            if f in by_id:
                nd_ids |= {o["id"] for o in companies if o["group"] == by_id[f]["group"]} if org.get("group") else {f}
            else:
                print("nd_relationships.toml: %s links %s, which is not on the map" % (org["name"], f))
        if org.get("names"):   # a company whose plants carry several names or groups (Lippert, LCI, Kinro)
            nd_ids |= {o["id"] for o in companies if re.search(org["names"], o["name"], re.I)}
    for o in companies:
        o["nd"] = o["id"] in nd_ids
    nd_page = {"updated": ndrel.get("updated", ""), "source": ndrel.get("source", ""),
               "linked": sum(1 for org in ndrel.get("org", []) if any(f in by_id for f in org.get("files", []))),
               "off": [{"name": org["name"], "why": org["off_map"]} for org in ndrel.get("org", []) if org.get("off_map")],
               "open": [org["name"] for org in ndrel.get("org", []) if not org.get("off_map") and not any(f in by_id for f in org.get("files", []))]}
    # layoff and closing notices (WARN), matched to a plant; a closing never marks a company closed by itself
    wn = {}
    for n in warn.get("notices", []):
        if n.get("match"):
            wn.setdefault(n["match"], []).append({"type": n["type_name"], "date": n["notice_date"], "effective": n["effective"], "workers": n["workers"]})
    for o in companies:
        o["warn"] = wn.get(o["id"]) or None
    # process capabilities from NAICS prefixes and product keywords
    caps = load_toml(P("data", "capabilities.toml"))["capability"]
    for o in companies:
        text = " ".join(o["tags"] + [o["blurb"]]).lower()
        o["caps"] = [] if o["sector"] == RECYCLING else \
            [k["name"] for k in caps if any(o["naics"].startswith(pfx) for pfx in k["naics"]) or any(kw in text for kw in k["keywords"])]
    # metal-bearing waste streams (EPA TRI and RCRA via scripts/pull_waste.py) and the critical materials a
    # company likely works with (inferred from products and NAICS, data/critical_materials.toml)
    waste, crit = sidecar("waste.json"), load_toml(P("data", "critical_materials.toml"))
    from import_hifld import titlecase
    wtri, wrcra, wship = {}, {}, {}
    for f in (waste.get("tri") or {}).get("facilities", []):
        if f.get("company"):
            m = wtri.setdefault(f["company"], {})
            for k, v in f["metals"].items():
                m[k] = [a + b for a, b in zip(m.get(k, [0, 0, 0, 0]), v)]
            wship.setdefault(f["company"], []).extend(f.get("shipped", []))
    for h in (waste.get("rcra") or {}).get("handlers", []):
        if h.get("company"):
            wrcra.setdefault(h["company"], []).extend(h["streams"])
    # aqueous streams: TRI pounds to surface water and to sewer plants, and the Biennial Report streams EPA flags as wastewater
    rcv = (waste.get("rcra") or {}).get("receivers", {})
    rname = lambda i: "on site" if i == "onsite" else ("%s, %s" % (rcv[i]["name"], rcv[i]["state"]) if i in rcv else i)
    aq_streams = lambda ss, n: [{"description": s["description"], "codes": s["codes"], "tons": s["tons"], "managed": s["managed"],
                                 "to": [rname(i) for i in s["receivers"]]} for s in ss[:n]]
    wwat, waq = {}, {}
    for f in (waste.get("tri") or {}).get("facilities", []):
        if f.get("company") and f.get("water"):
            m = wwat.setdefault(f["company"], {})
            for k, v in f["water"].items():
                m[k] = [a + b for a, b in zip(m.get(k, [0, 0]), v)]
    for h in (waste.get("rcra") or {}).get("aqueous", []):
        if h.get("company"):
            waq.setdefault(h["company"], []).extend(h["streams"])
    # Clean Water Act permits and discharge reports (EPA ECHO via scripts/pull_discharge.py)
    dis = sidecar("discharge.json")
    PK = {"discharge": "wastewater discharge permit", "sewer": "sewer-use permit", "stormwater": "industrial stormwater permit"}
    slim = lambda p: {"id": p["id"], "kind": p["kind"], "label": PK[p["kind"]], "gpd": round(p["flow_mgd"] * 1e6) if p.get("flow_mgd") else None,
                      "lb": [[k, v] for k, v in sorted((p.get("lb") or {}).items(), key=lambda kv: -kv[1])[:3]], "expires": p.get("expires")}
    wper = {}
    for p in dis.get("permits", []):
        if p.get("company"):
            wper.setdefault(p["company"], []).append(slim(p))
    # industrial water withdrawals, Indiana counties (Indiana DNR via scripts/pull_withdrawals.py)
    wdr = sidecar("withdrawals.json")
    wwd = {}
    for f in wdr.get("facilities", []):
        if f.get("company") and f["years"]:
            wwd.setdefault(f["company"], []).append({"name": f["name"], "years": f["years"]})
    for o in companies:
        o["withdrawals"] = wwd.get(o["id"])
    # aqueous waste shipped on manifests (EPA e-Manifest via scripts/pull_manifests.py)
    emf = sidecar("manifests.json")
    br_ids = {h["id"] for h in (waste.get("rcra") or {}).get("aqueous", [])}
    wem = {}
    for g in emf.get("generators", []):
        if g.get("company"):
            e = wem.setdefault(g["company"], {"water": 0, "acid": 0, "streams": [], "to": []})
            e["water"] = round(e["water"] + g["water"], 2); e["acid"] = round(e["acid"] + g["acid"], 2)
            e["streams"] += g["streams"][:2]; e["to"] += [n for n, _ in g["to"][:2] if n not in e["to"]]
    for o in companies:
        o["shipped"] = wem.get(o["id"])
    for o in companies:
        o["permits"] = sorted(wper.get(o["id"], []), key=lambda x: list(PK).index(x["kind"])) or None
    for o in companies:
        t, r = wwat.get(o["id"]), sorted(waq.get(o["id"], []), key=lambda s: -s["tons"])
        o["aqueous"] = {"tri": dict(sorted((t or {}).items(), key=lambda kv: -sum(kv[1]))[:5]), "rcra": aq_streams(r, 4)} if t or r else None
    for o in companies:
        t, r = wtri.get(o["id"]), sorted(wrcra.get(o["id"], []), key=lambda s: -s["tons"])[:5]
        o["waste"] = {"tri": t or {}, "rcra": [{k: s[k] for k in ("description", "codes", "tons", "managed")} for s in r],
                      "ship": sorted(wship.get(o["id"], []), key=lambda x: -x[2])[:6]} if t or r else None
        text = " ".join(o["tags"] + [o["blurb"]]).lower()
        o["mat"] = [] if o["kind"] != "company" or o["sector"] == RECYCLING else \
            [m["group"] for m in crit["material"] if any(o["naics"].startswith(p) for p in m["naics"]) or any(k in text for k in m["keywords"])]
    ids_shown = {o["id"] for o in companies}
    co = lambda cid: cid if cid in ids_shown else None
    waste_page = {
        "triYear": (waste.get("tri") or {}).get("year"), "rcraCycle": (waste.get("rcra") or {}).get("cycle"), "pulled": waste.get("pulled", ""),
        "usgs": crit["lists"]["usgs"], "doe": crit["lists"]["doe_energy"], "alias": crit["lists"].get("tri_alias", {}),
        "usgsSource": crit["lists"]["usgs_source"], "doeSource": crit["lists"]["doe_source"],
        "materials": [{k: m[k] for k in ("group", "materials", "note")} for m in crit["material"]],
        "tri": [{"name": titlecase(f["name"]), "city": f["city"], "company": co(f.get("company")), "closed": closed_on.get(f.get("company")), "metals": f["metals"],
                 "onsite": f.get("onsite", {}), "ship": f.get("shipped", []), "inc": bool(f.get("shipped_incomplete"))}
                for f in (waste.get("tri") or {}).get("facilities", [])],
        "triRecv": {k: {**r, "company": co(r.get("company"))} for k, r in ((waste.get("tri") or {}).get("receivers") or {}).items()},
        "mcodes": (waste.get("tri") or {}).get("mcodes", {}),
        "rcra": [{"name": titlecase(h["name"]), "city": h["city"], "company": co(h.get("company")), "closed": closed_on.get(h.get("company")), "tons": h["tons"],
                  "streams": [{k: s[k] for k in ("description", "codes", "tons", "managed")} for s in h["streams"][:4]]}
                 for h in (waste.get("rcra") or {}).get("handlers", [])],
        "codes": (waste.get("rcra") or {}).get("codes", {}),
        "water": [{"name": titlecase(f["name"]), "city": f["city"], "company": co(f.get("company")), "closed": closed_on.get(f.get("company")),
                   "surface": round(sum(v[0] for v in f["water"].values())), "sewer": round(sum(v[1] for v in f["water"].values())),
                   "chems": sorted(([k] + v for k, v in f["water"].items()), key=lambda x: -(x[1] + x[2]))[:3]}
                  for f in (waste.get("tri") or {}).get("facilities", []) if f.get("water")],
        "aqueous": [{"name": titlecase(h["name"]), "city": h["city"], "company": co(h.get("company")), "closed": closed_on.get(h.get("company")),
                     "tons": h["tons"], "streams": aq_streams(h["streams"], 3)} for h in (waste.get("rcra") or {}).get("aqueous", [])],
        "receivers": sorted(({"name": "Managed on site" if i == "onsite" else rcv.get(i, {}).get("name", i), "id": "" if i == "onsite" else i,
                              "place": ", ".join(x for x in (rcv.get(i, {}).get("city", ""), rcv.get(i, {}).get("state", "")) if x), "tons": round(t, 1), "plants": len(n),
                              "by": [[k, round(v, 2)] for k, v in sorted(by.items()) if co(k)]} for i, (t, n, by) in
                             _aq_receivers((waste.get("rcra") or {}).get("aqueous", [])).items()), key=lambda x: -x["tons"]),
        "withdrawals": [{"name": f["name"], "county": {"18039": "Elkhart", "18049": "Fulton", "18085": "Kosciusko", "18087": "LaGrange", "18091": "LaPorte", "18099": "Marshall", "18113": "Noble", "18141": "St. Joseph", "18149": "Starke", "18183": "Whitley"}.get(f["county"], ""), "company": co(f.get("company")),
                         "closed": closed_on.get(f.get("company")), "years": f["years"], "gpm": f["gpm"], "wells": f["wells"], "intakes": f["intakes"],
                         "water": f["water"]} for f in wdr.get("facilities", []) if f["years"]],
        "withdrawalsPulled": wdr.get("pulled", ""),
        "emYear": emf.get("year"), "emAll": [len(emf.get("generators", [])), round(sum(g["water"] for g in emf.get("generators", []))),
                                             round(sum(g["acid"] for g in emf.get("generators", []))), round(sum(g["nonhaz"] for g in emf.get("generators", [])))],
        "manifests": [{"name": titlecase(g["name"]), "city": g["city"], "company": co(g.get("company")), "closed": closed_on.get(g.get("company")),
                       "water": g["water"], "acid": g["acid"], "nonhaz": g["nonhaz"], "n": g["manifests"], "streams": g["streams"][:2], "to": g["to"][:2],
                       "br": g["id"] in br_ids} for g in emf.get("generators", []) if g["water"] + g["acid"] >= 1 or g.get("company")],
        "dmrYear": dis.get("dmr_year"), "permitsPulled": dis.get("pulled", ""),
        "permits": [{**slim(p), "name": titlecase(p["name"]), "city": p["city"], "company": co(p.get("company")), "closed": closed_on.get(p.get("company"))}
                    for p in dis.get("permits", [])],
        "sites": load_toml(P("data", "waste_sites.toml")).get("site", []) if os.path.exists(P("data", "waste_sites.toml")) else [],
        "ree": rare_earth_magnets(companies),
    }
    # humanoid supply chain: which components each company could supply (inferred, or set in its file)
    hspec = humanoid.load(); hids = {c["id"] for c in hspec["component"]}
    for o in companies:
        text = " ".join([o["name"]] + o["tags"] + [o["blurb"]])
        inferred = [] if o["kind"] != "company" or o["sector"] == RECYCLING else humanoid.infer(hspec, text, o["naics"])
        bad = [k for k in o["hum_add"] + o["hum_not"] if k not in hids]
        if bad:
            sys.exit("%s: unknown humanoid component(s) %s; see data/humanoid.toml" % (o["id"], ", ".join(bad)))
        o["hum"] = [k for k in hids if (k in inferred or k in o["hum_add"]) and k not in o["hum_not"]]
        o["hum"].sort(key=[c["id"] for c in hspec["component"]].index)
        if not o["hum"]:
            o["hum_ev"] = ""
        o.pop("hum_add"); o.pop("hum_not")
    try:
        events = json.load(open(P("data", "events_auto.json")))["events"]
    except FileNotFoundError:
        events = []
    events += patents.get("events", [])
    ids_now = {o["id"] for o in companies}
    events = sorted((e for e in events if not e.get("company") or e["company"] in ids_now), key=lambda e: e["date"], reverse=True)
    # Notre Dame's physical-AI research awards join the timeline
    agency_short = {"National Science Foundation": "NSF", "Department of Defense": "DoD", "National Aeronautics and Space Administration": "NASA",
                    "Department of Health and Human Services": "NIH/HHS", "Department of Energy": "DOE"}
    for a in ndr.get("awards", []):
        who = agency_short.get(a["agency"], a["agency"]) + (" via " + a["via"] if a.get("via") else "")
        events.append({"kind": "research", "date": a["start"], "company": "", "amount": a["amount"], "source": a["url"],
                       "title": "Notre Dame research (%s): %s%s" % (who, a["title"][:160], " · " + a["pi"] if a.get("pi") else "")})
    # WARN notices from manufacturers join the timeline, matched to a plant where one fits
    fmt_d = lambda d: datetime.date.fromisoformat(d).strftime("%b %-d, %Y") if d else ""
    for n in warn.get("notices", []):
        events.append({"kind": "warn", "date": n["notice_date"], "company": n["match"] if n.get("match") in ids_now else "", "amount": None,
                       "source": "https://www.in.gov/dwd/warn-notices/current-warn-notices/",
                       "title": "WARN notice of a %s: %s, %s%s%s" % (n["type_name"], n["company"], n["city"],
                                ", %d workers" % n["workers"] if n.get("workers") else "", ", effective " + fmt_d(n["effective"]) if n.get("effective") else "")})
    # milestones toward the humanoid goal, entered by hand, join the timeline
    for m in load_toml(P("data", "milestones.toml")).get("milestone", []):
        events.append({"kind": "milestone", "date": str(m["date"]), "title": m["title"], "company": m.get("company", ""),
                       "amount": None, "source": m.get("source", "")})
    events.sort(key=lambda e: e["date"], reverse=True)
    hcov = humanoid.coverage(hspec, companies)
    opp = opportunity.compute(bls, qcew, qwi, bea, taskfit, hcov["available_two_plus"])
    hcov["pillars"] = {p["id"]: p["score"] for p in opp["pillars"]}
    hcov["parts"] = {p["id"]: [x["score"] for x in p["parts"]] for p in opp["pillars"]}
    progress_path = P("data", "progress.json")
    try:
        progress = json.load(open(progress_path))
    except FileNotFoundError:
        progress = {}
    month = datetime.date.today().strftime("%Y-%m")
    if progress.get(month) != hcov:
        progress[month] = hcov
        json.dump(dict(sorted(progress.items())), open(progress_path, "w"), indent=1)
    counties = json.load(open(P("data", "region_counties.json")))
    lakes = [o["ring"] for o in json.load(open(P("data", "great_lakes.json"))) if len(o["ring"]) >= 80 and "Cabonga" not in o["name"]]
    data = {
        "companies": companies,
        "sectors": sectors, "sectorColors": {s["name"]: s["color"] for s in sectors_t},
        "counties": [{"name": c["name"], "state": c["state"], "core": c["core"],
                      "rings": [[[p[1], p[0]] for p in ring] for ring in c["rings"]]} for c in counties],
        "lakes": lakes,
        "cities": cities,
        "metros": {m["name"]: [m["lat"], m["lon"], bool(m.get("major"))] for m in places["metro"]},
        "states": {s["name"]: [s["lat"], s["lon"]] for s in places["state"]},
        "center": [places["view"]["center_lat"], places["view"]["center_lon"]],
        "landmark": {"name": places["view"]["landmark_name"], "lat": places["view"]["landmark_lat"], "lon": places["view"]["landmark_lon"]},
        "built": datetime.date.today().isoformat(),
        "capabilities": [k["name"] for k in caps],
        "events": events,
        "federalAgencies": federal.get("agencies", []), "federalSource": federal.get("source", ""), "federalPulled": federal.get("pulled", ""),
        "fdaSource": fda.get("source", ""), "qcew": qcew.get("counties", {}), "qcewSource": qcew.get("source", ""),
        "qcewSectors": qcew.get("sectors", {}), "qcewPulled": qcew.get("pulled", ""),
        "humanoid": {"groups": hspec["group"], "components": [{k: v for k, v in c.items() if not k.startswith("_") and k not in ("patterns", "exclude", "exclude_naics", "naics")} for c in hspec["component"]],
                     "funding": humanoid.funding(events), "progress": progress},
        "nd": nd_page, "opportunity": opp, "ndResearch": {k: ndr.get(k) for k in ("awards", "pulled", "source", "scanned")} if ndr.get("awards") else {},
        "qcewSpec": qcew.get("specialization", {}), "waste": waste_page, "census": {k: census.get(k) for k in ("economic_census", "acs", "bds", "nonemployer", "pulled") if census.get(k)}, "bls": {k: bls.get(k) for k in ("occupations", "ces", "laus", "pulled") if bls.get(k)},
        "sbirPulled": sbir.get("pulled", ""), "fdaPulled": fda.get("pulled", ""), "patentsPulled": patents.get("pulled", ""),
    }
    # a content hash in the asset URLs, so browsers and the Pages CDN never serve a stale script with a new page
    stamp = hashlib.sha1((json.dumps(data, sort_keys=True) + "".join(read("site", f) for f in ("app.js", "app.css", "brief.js"))).encode()).hexdigest()[:10]
    os.makedirs(P("docs"), exist_ok=True)
    with open(P("docs", "data.js"), "w", encoding="utf-8") as fh:
        fh.write("window.MM_DATA=" + json.dumps(data, separators=(",", ":")) + ";\n")
    for f in ("app.js", "brief.js"):
        shutil.copy(P("site", f), P("docs", f))
    # textures for the Main Building model (and their license); the cached source photo stays out
    shutil.copytree(P("site", "img"), P("docs", "img"), dirs_exist_ok=True, ignore=shutil.ignore_patterns(".source-*"))

    # The pages are pages of the Physical AI and Robotics Initiative site: header (with
    # PAIR's logo and PAIR's navigation), footer and global menu come from pair-theme,
    # exactly as on the main site. site.json says what the chrome needs to know.
    if not os.path.isdir(os.path.join(THEME, "partials")):
        sys.exit("No theme at %s -- run scripts/fetch_theme.sh (or set THEME_DIR)." % THEME)
    sys.path.insert(0, os.path.join(THEME, "scripts"))
    from pair_theme.build import Site
    site = Site(ROOT, THEME)
    shutil.copy(P("site", "app.css"), P("docs", "styles.css"))    # the theme's head links styles.css
    # Light or dark follows the visitor, as on every other PAIR page: ndt.js sets
    # body[data-theme] on load (from the University's preference cookie, else the OS
    # setting) and on every switch, and the map follows that attribute. On pair.nd.edu
    # the cookie is shared with the rest of nd.edu, so the choice carries over.
    def page(fname, title, desc, body, scripts):
        fm = {"title": title, "description": desc, "nav_current": "../projects.html",
              "app": False, "script": scripts.replace("{{BUILD}}", stamp) + ("\n" if scripts else "")}
        with open(P("docs", fname), "w", encoding="utf-8") as fh:
            fh.write(site.frame(fname, fm, body))

    n_groups = len({o["group"] for o in companies if o["mfg"]})
    n_mfg_sites = sum(1 for o in companies if o["mfg"])
    title = "Michiana Manufacturing"
    desc = ("The manufacturing and technology companies of the South Bend–Elkhart region on one map: "
            "%d manufacturers at %d sites, by sector, product and headcount." % (n_groups, n_mfg_sites))
    three = '<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>\n'
    page("index.html", title, desc, read("site", "page.html"), three + '<script src="data.js?v={{BUILD}}"></script>\n<script src="app.js?v={{BUILD}}"></script>')
    src_counts = {"hifld": sum(1 for o in companies if o["source"].startswith("HIFLD")), "sbir": sum(1 for o in companies if o["source"].startswith("SBIR")),
                  "osha": sum(1 for o in companies if o["source"].startswith("OSHA"))}
    news_ids = {re.sub(r"[^a-z0-9]+", "-", n[:-5].lower()).strip("-") for n in os.listdir(P("companies")) if n.endswith(".toml")
                and "Added by the automated news review" in open(P("companies", n), encoding="utf-8").read(400)}
    src_counts["news"] = sum(1 for o in companies if o["id"] in news_ids)
    src_counts["epa"] = sum(1 for o in companies if o["source"].startswith("EPA"))   # EPA-reporting plants added after a dated check
    src_counts["hand"] = len(companies) - src_counts["hifld"] - src_counts["sbir"] - src_counts["news"] - src_counts["osha"] - src_counts["epa"]
    osha = sidecar("osha.json")
    osha_ids = {o["id"] for o in companies if o["source"].startswith("OSHA")}
    qyears = sorted({y for d in qcew.get("counties", {}).values() for y in d.get("years", {})})
    # freshness: how many imported HIFLD records were taken off the map, and what the shown plants rest on
    raw = [load_toml(P("companies", n)) for n in sorted(os.listdir(P("companies"))) if n.endswith(".toml")]
    hidden = lambda c: any(c.get(k) for k in ("closed", "presumed_closed", "removed"))
    hifld_all = [c for c in raw if (c.get("source") or "").startswith("HIFLD")]
    hifld_off = [c for c in hifld_all if hidden(c)]
    shown = [c for c in raw if not hidden(c) and is_manufacturer(c)]
    n_osha = sum(1 for c in shown if c.get("osha_id"))
    n_web = sum(1 for c in shown if not c.get("osha_id") and not c.get("unconfirmed") and c.get("verified"))
    n_unc = sum(1 for c in shown if not c.get("osha_id") and c.get("unconfirmed"))
    pct = lambda a, b: "%d%%" % round(100 * a / b) if b else "–"
    fresh = {"{{HIFLDALL}}": "{:,}".format(len(hifld_all)), "{{HIFLDOFF}}": "{:,}".format(len(hifld_off)), "{{HIFLDOFFPCT}}": pct(len(hifld_off), len(hifld_all)),
             "{{FRESHPCT}}": pct(n_osha + n_web, len(shown)), "{{OSHAPCT}}": pct(n_osha, len(shown)), "{{WEBPCT}}": pct(n_web, len(shown)),
             "{{UNCONFPCT}}": pct(n_unc, len(shown)), "{{OTHERPCT}}": pct(len(shown) - n_osha - n_web - n_unc, len(shown)), "{{SHOWN}}": "{:,}".format(len(shown))}
    fill = {"{{SITES}}": "{:,}".format(n_mfg_sites), "{{OTHERS}}": "{:,}".format(len(companies) - n_mfg_sites - sum(1 for o in companies if o["sector"] == RECYCLING)),
            "{{RECYCLERS}}": "{:,}".format(sum(1 for o in companies if o["sector"] == RECYCLING)),
            "{{TRIYEAR}}": str((waste.get("tri") or {}).get("year", "–")), "{{RCRACYCLE}}": str((waste.get("rcra") or {}).get("cycle", "–")),
            "{{WASTEPULLED}}": waste.get("pulled", "not yet pulled"),
            "{{TRIN}}": str(sum(1 for f in (waste.get("tri") or {}).get("facilities", []) if f["metals"])),
            "{{TRIWATERN}}": str(sum(1 for f in (waste.get("tri") or {}).get("facilities", []) if f.get("water"))),
            "{{AQN}}": str(len((waste.get("rcra") or {}).get("aqueous", []))),
            "{{EMN}}": str(len(emf.get("generators", []))), "{{EMYEAR}}": str(emf.get("year", "–")), "{{EMPULLED}}": emf.get("pulled", "not yet pulled"),
            "{{NDN}}": "%d organizations, %d sites" % (len(ndrel.get("org", [])), len(nd_ids)), "{{NDUPDATED}}": ndrel.get("updated", "–"),
            "{{WDN}}": str(sum(1 for f in wdr.get("facilities", []) if f["years"])), "{{WDPULLED}}": wdr.get("pulled", "not yet pulled"),
            "{{DMRYEAR}}": str(dis.get("dmr_year", "–")), "{{PERMITSPULLED}}": dis.get("pulled", "not yet pulled"),
            "{{PERMITS}}": "%d discharge, %d sewer-use, %d stormwater" % tuple(sum(1 for p in dis.get("permits", []) if p["kind"] == k) for k in ("discharge", "sewer", "stormwater")), "{{RCRAN}}": str(len((waste.get("rcra") or {}).get("handlers", []))), "{{COMPANIES}}": "{:,}".format(n_groups), "{{HIFLD}}": "{:,}".format(src_counts["hifld"]),
            "{{SBIRFIRMS}}": str(src_counts["sbir"]), "{{OSHA}}": "{:,}".format(src_counts["osha"]), "{{OSHAYEAR}}": osha.get("latest_year", "–"),
            "{{OSHAMATCHED}}": "{:,}".format(sum(1 for o in companies if o["emp_note"].startswith("OSHA") and o["id"] not in osha_ids)), "{{WARNN}}": str(len(warn.get("notices", []))), "{{HAND}}": str(src_counts["hand"]), "{{EPA}}": str(src_counts["epa"]), "{{HANDEPA}}": str(src_counts["hand"] + src_counts["epa"]), "{{BUILT}}": data["built"],
            "{{UEI}}": str(sum(1 for o in companies if o["uei"])), "{{CAGEN}}": str(sum(1 for o in companies if o["cage"])), "{{SAMPULLED}}": sidecar("sam.json").get("pulled", "2026-11-20"), "{{FEDN}}": str(sum(1 for o in companies if o.get("federal"))),
            "{{FEDPULLED}}": federal.get("pulled", "not yet pulled"), "{{SBIRN}}": str(sum(1 for o in companies if o.get("sbir"))),
            "{{SBIRPULLED}}": sbir.get("pulled", "not yet pulled"), "{{FDAN}}": str(sum(1 for o in companies if o.get("fda"))),
            "{{FDAPULLED}}": fda.get("pulled", "not yet pulled"), "{{QCEWYEARS}}": ("%s–%s" % (qyears[0], qyears[-1])) if qyears else "none",
            "{{QCEWPULLED}}": qcew.get("pulled", "not yet pulled"), "{{EVENTS}}": "{:,}".format(len(events)),
            "{{PATENTS}}": ("%d companies, pulled %s" % (sum(1 for o in companies if o.get("patents")), patents.get("pulled"))) if patents.get("pulled") else "not yet available (needs a PatentsView API key)",
            "{{SPECYEAR}}": str(qcew.get("specialization", {}).get("year", "not yet pulled")),
            "{{OEWSYEAR}}": str((bls.get("occupations") or {}).get("year") or "–"),
            "{{BLSMONTH}}": bls_month(bls), "{{BLSPULLED}}": bls.get("pulled", "not yet pulled"),
            "{{NDRESEARCH}}": ("<p><strong>Notre Dame research</strong> in the same panel lists the federal grants, cooperative agreements and contracts to the University of Notre Dame since FY2016, and its subawards on other institutions' awards, whose title (or description, at least three times) is about robots, autonomy and drones, prosthetics and exoskeletons, haptics, legged or humanoid systems or robotic manufacturing, from USAspending.gov, with investigators for NSF awards from the NSF Award Search. Amounts are obligations so far; industry, foundation and state funding are not included.</p>" if show_ndr else ""),
            "{{HUMCOMP}}": str(len(hspec["component"])),
            "{{REMOVED}}": str(len(removed)), "{{UNCONF}}": str(sum(1 for o in companies if o["unconf"])), "{{PRESUMED}}": str(len(presumed)),
            "{{NEWSADDED}}": str(src_counts["news"]), **fresh,
            "{{OPENITEMS}}": str(len((sidecar("open_items.json").get("items") or {}))),
            "{{NEWSSOURCES}}": str(len(load_toml(P("data", "news_sources.toml")).get("domains", []))),
            "{{CITYLEVEL}}": str(sum(1 for o in companies if o["prec"] == "city")), "{{CLOSED}}": str(len(closed)), "{{GROUPED}}": str(sum(1 for o in companies if o["parent"])),
            "{{PARENTS}}": str(len({o["group"] for o in companies if o["parent"]}))}
    about = read("site", "about.html")
    for k, v in fill.items():
        about = about.replace(k, v)
    # ndt.js wraps wide tables in a scrolling .tablewrap; on a phone that region has to
    # take keyboard focus, or a keyboard user cannot scroll it (axe scrollable-region-focusable).
    focus_wraps = ('<script>document.querySelectorAll(".tablewrap").forEach(function(w,i){if(!w.hasAttribute("tabindex")){'
                   'w.tabIndex=0;w.setAttribute("role","region");w.setAttribute("aria-label","Table "+(i+1)+", scrolls sideways")}})</script>')
    page("about.html", "About the data", "Sources, methods and known gaps behind the Michiana Manufacturing map.", about, focus_wraps)
    page("brief.html", "Sector brief", "Printable one-page summaries of each manufacturing sector in the South Bend–Elkhart region.",
         read("site", "brief.html"), '<script src="data.js?v={{BUILD}}"></script>\n<script src="brief.js?v={{BUILD}}"></script>')
    open(P("docs", ".nojekyll"), "w").close()

    print("built docs/ with %d sites (%d manufacturing sites of %d manufacturers; %d at street-address precision, %d with a headcount, %d with a UEI, %d with federal awards, %d with SBIR, %d FDA-registered, %d in multi-site groups, %d events)"
          % (len(companies), n_mfg_sites, n_groups, sum(1 for c in companies if c["prec"] == "address"), sum(1 for c in companies if c["emp"]), sum(1 for c in companies if c["uei"]),
             sum(1 for c in companies if c.get("federal")), sum(1 for c in companies if c.get("sbir")), sum(1 for c in companies if c.get("fda")),
             sum(1 for c in companies if c["parent"]), len(events)))

if __name__ == "__main__":
    main()
