#!/usr/bin/env python3
"""Metal-bearing waste streams in the region, from two public EPA datasets (no key). Writes
data/waste.json, shown in the Materials & recovery tab and on company cards.

    python3 scripts/pull_waste.py
    python3 scripts/pull_waste.py --rematch   # only match the saved plants to company files again

Both also write audits/epa-unmatched.csv, the EPA plants in manufacturing or recycling that have no company
file on the map (a review list for adding plants or restoring renamed ones).

- Toxics Release Inventory (TRI), basic data files for Indiana and Michigan, the latest year
  published: for every plant in the region's counties that reports a metal, the pounds of
  production-related waste and how they were managed (recycled on or off site, treated, burned for
  energy, or disposed of and released); and for every plant and chemical, the pounds discharged to
  surface water and sent to sewer treatment plants (POTWs). TRI covers plants with 10 or more employees in listed
  industries that handle a listed chemical above a threshold; it does not list rare earths,
  lithium, gallium, germanium, tungsten, tantalum or titanium metal.
- TRI per-report tables (Envirofacts tri_transfer_qty and tri_off_site_transfer_location), for each
  metal report above: every off-site shipment, with the receiving facility and EPA's handling code
  (metals recovery, broker for recycling, landfill, ...), so the page can say where the metal goes.
  Recycling on site is kept apart from recycling off site: a mill that remelts the scrap it buys
  reports that scrap as waste recycled on site.
- RCRA Biennial Report (Envirofacts table br_reporting), the latest cycle: hazardous waste streams
  of large-quantity generators in the region that carry metals (EPA waste codes for plating
  sludge, steel-mill dust, pickle liquor and toxic metals, or a description naming a metal,
  batteries or catalysts), in tons, with how they were managed; and the streams EPA flags as
  wastewater (its own definition, from the waste's form and management codes), with where they were
  shipped (receiving facilities looked up by EPA ID in the same table).
Each plant is matched to a company file on the map by hand (data/waste_matches.toml), then by street
address and city, then by name and city. Each
dataset is independent; one that fails keeps its part of the previous file.
"""
import csv, datetime, io, json, math, os, re, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
import tomllib
from common import P, COUNTIES, companies, matcher, norm
from import_osha import addr_key, county_of
from import_hifld import titlecase

UA = {"User-Agent": "michiana-manufacturing/1.0 (github.com/nd-pair/michiana-manufacturing)"}
TRI = "https://data.epa.gov/efservice/downloads/tri/mv_tri_basic_download/%d_%s/csv"
BR = "https://data.epa.gov/efservice/br_reporting/county_code/%s/report_cycle/%d/JSON"
ABBR = {"18": "IN", "26": "MI"}
EF = "https://data.epa.gov/efservice/%s/doc_ctrl_num/%s/JSON"
# TRI off-site waste management codes (Form R section 6.2): [what happened, in plain words]; grouped as EPA's
# basic data file groups them: recycled, energy recovery, treated, or disposed of / released
MCODES = {
    "M20": ["recycled", "solvent recovery"], "M24": ["recycled", "metals recovery"], "M26": ["recycled", "other reuse or recovery"],
    "M28": ["recycled", "acid regeneration"], "M93": ["recycled", "broker, for recycling"],
    "M56": ["energy", "energy recovery"], "M92": ["energy", "broker, for energy recovery"],
    "M40": ["treated", "solidification or stabilization"], "M50": ["treated", "incineration"], "M54": ["treated", "incineration"],
    "M61": ["treated", "wastewater treatment"], "M69": ["treated", "other treatment"], "M95": ["treated", "broker, for treatment"],
    "M10": ["disposed", "storage only"], "M41": ["disposed", "solidification or stabilization"], "M62": ["disposed", "wastewater treatment"],
    "M63": ["disposed", "surface impoundment"], "M64": ["disposed", "landfill"], "M65": ["disposed", "hazardous-waste landfill"],
    "M66": ["disposed", "hazardous-waste surface impoundment"], "M67": ["disposed", "surface impoundment"], "M71": ["disposed", "underground injection"],
    "M72": ["disposed", "land disposal"], "M73": ["disposed", "land treatment"], "M79": ["disposed", "land disposal"],
    "M81": ["disposed", "underground injection"], "M82": ["disposed", "underground injection"], "M90": ["disposed", "other off-site management"],
    "M94": ["disposed", "broker, for disposal"], "M99": ["disposed", "unknown"]}
# EPA hazardous waste codes whose streams carry recoverable metals
METAL_CODES = {
    "F006": "electroplating wastewater sludge", "F007": "spent plating bath (cyanide)", "F008": "plating bath residue (cyanide)",
    "F009": "spent stripping and cleaning bath (cyanide)", "F019": "aluminum conversion coating sludge",
    "K061": "electric arc furnace dust", "K062": "spent pickle liquor", "K069": "lead smelting emission sludge",
    "D004": "arsenic", "D005": "barium", "D006": "cadmium", "D007": "chromium", "D008": "lead", "D009": "mercury",
    "D010": "selenium", "D011": "silver"}
METAL_WORDS = re.compile(r"(?i)nickel|cobalt|chrom|carbide|tungsten|batter|lithium|zinc|copper|silver|\blead\b|catalyst|plating|"
                         r"precious|platinum|palladium|rhodium|tantal|titan|magnet|rare earth|mercury|cadmium|e-?waste|electronic|"
                         r"circuit|solder|baghouse|furnace dust|grinding swarf|metal fines|metal hydroxide")
GENERIC = set("indiana michigan hoosier north south east west american america plant plants products product systems system "
              "technologies technology industries industrial services service solutions metal metals building dept department "
              "division facility mfg manufacturing engineered elkhart goshen warsaw".split())
num = lambda v: float(v) if v not in (None, "") else 0.0

def get(url, timeout=300):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()

def company_index():
    """find(name, street, city, lat, lon, epa_id) -> company id: a hand match (data/waste_matches.toml; an empty
    file means no match), then the street address, then the name and city, then a nearby file with a shared
    distinctive word. Only files on the map are matched automatically: a closed or presumed-closed file at the
    same address may be a former occupant, so plants that reported before they closed are matched by hand."""
    cs = companies()
    try:
        hand = {m["epa_id"]: m["file"] for m in tomllib.load(open(P("data", "waste_matches.toml"), "rb")).get("match", [])}
    except FileNotFoundError:
        hand = {}
    open_cs = [c for c in cs if not any(c.get(x) for x in ("closed", "removed", "presumed_closed"))]
    by_addr = {}
    for c in open_cs:
        k = addr_key((c.get("address") or "").split(",")[0], c.get("city"))
        if k:
            by_addr.setdefault(k, c["_id"])
    match = matcher(open_cs)
    pts = [(c["lat"], c["lon"], c["_id"], set(norm(c["name"]).split())) for c in open_cs if "lat" in c]
    def near(name, lat, lon):
        """The closest company file within 300 m whose name shares a distinctive word with this one."""
        words, best = set(norm(name).split()) - GENERIC, None
        for la, lo, cid, w in pts:
            d = math.hypot((la - lat) * 111000, (lo - lon) * 83000)
            if d < 300 and words & w:
                if best is None or d < best[0]:
                    best = (d, cid)
        return best and best[1]
    def find(name, street, city, lat=None, lon=None, epa_id=None):
        if epa_id in hand:
            return hand[epa_id] or None
        return (by_addr.get(addr_key(street, city)) or match(name, city.title()) or (near(name, lat, lon) if lat is not None else None))
    return find

def metal_name(chem):
    """'Chromium compounds(except chromite ore ...)' -> 'Chromium'; 'Aluminum (fume or dust)' -> 'Aluminum'."""
    return re.split(r"[\s(,]", chem.strip())[0].title()

def chem_name(chem):
    """'Nitrate compounds (water dissociable; reportable only when in aqueous solution)' -> 'Nitrate compounds'."""
    return re.sub(r"\s+", " ", chem.split(" (")[0]).strip().capitalize()

def tri(find):
    year = datetime.date.today().year - 1
    for year in range(year, year - 4, -1):
        try:
            files = {st: get(TRI % (year, st)).decode("latin-1") for st in ("IN", "MI")}
            if all(len(t) > 100000 for t in files.values()):
                break
        except Exception:
            continue
    else:
        raise RuntimeError("no TRI basic data file found")
    plants = {}
    col = lambda r, n: next(v for k, v in r.items() if k.split(". ", 1)[-1] == n)   # headers are numbered: "37. CHEMICAL"
    for st, text in files.items():
        for r in csv.DictReader(io.StringIO(text)):
            if not col(r, "UNIT OF MEASURE").startswith("P"):
                continue
            surface, sewer = num(col(r, "5.3 - WATER")), num(col(r, "POTW - TOTAL TRANSFERS"))
            is_metal = col(r, "METAL") == "YES"
            if not is_metal and not (surface or sewer):
                continue
            try:
                lat, lon = float(col(r, "LATITUDE")), float(col(r, "LONGITUDE"))
            except ValueError:
                continue
            fips = county_of(lat, lon)
            if fips not in COUNTIES:
                continue
            fid = col(r, "TRIFD")
            p = plants.setdefault(fid, {"trifd": fid, "frs": col(r, "FRS ID"), "name": col(r, "FACILITY NAME"), "street": col(r, "STREET ADDRESS"),
                                        "city": col(r, "CITY").title(), "state": st, "zip": col(r, "ZIP")[:5], "county": fips, "lat": lat, "lon": lon,
                                        "naics": col(r, "PRIMARY NAICS"), "parent": col(r, "STANDARD PARENT CO NAME") or col(r, "PARENT CO NAME"), "metals": {}, "water": {}})
            if surface or sewer:   # pounds discharged to surface water, and sent to sewer treatment plants
                w = p["water"].setdefault(chem_name(col(r, "CHEMICAL")), [0, 0])
                w[0] += surface; w[1] += sewer
            if not is_metal:
                continue
            recycled = num(col(r, "8.4 - RECYCLING ON SITE")) + num(col(r, "8.5 - RECYCLING OFF SIT"))
            energy = num(col(r, "8.2 - ENERGY RECOVER ON")) + num(col(r, "8.3 - ENERGY RECOVER OF"))
            treated = num(col(r, "8.6 - TREATMENT ON SITE")) + num(col(r, "8.7 - TREATMENT OFF SITE"))
            disposed = sum(num(col(r, k)) for k in ("8.1A - ON-SITE CONTAINED", "8.1B - ON-SITE OTHER", "8.1C - OFF-SITE CONTAIN", "8.1D - OFF-SITE OTHER R"))
            metal = metal_name(col(r, "CHEMICAL"))
            m = p["metals"].setdefault(metal, [0, 0, 0, 0])   # recycled, treated or burned, disposed or released, total
            for i, v in enumerate((recycled, treated + energy, disposed, recycled + treated + energy + disposed)):
                m[i] += v
            p.setdefault("onsite", {})[metal] = p.get("onsite", {}).get(metal, 0) + num(col(r, "8.4 - RECYCLING ON SITE"))
            p.setdefault("_docs", []).append((metal, col(r, "DOC_CTRL_NUM")))
    out = []
    for p in plants.values():
        p["metals"] = {k: [round(x) for x in v] for k, v in sorted(p["metals"].items()) if v[3] > 0}
        p["water"] = {k: [round(x, 1) for x in v] for k, v in sorted(p["water"].items()) if v[0] + v[1] > 0}
        p["onsite"] = {k: round(v) for k, v in sorted(p.get("onsite", {}).items()) if k in p["metals"] and v >= 0.5}
        if p["metals"] or p["water"]:
            p["company"] = find(p["name"], p["street"], p["city"], p["lat"], p["lon"], p["trifd"])
            out.append(p)
    out.sort(key=lambda p: (-sum(v[3] for v in p["metals"].values()), -sum(v[0] + v[1] for v in p["water"].values())))
    receivers = shipments(out, find)
    return {"year": year, "receivers": receivers, "mcodes": MCODES, "units": "pounds a year; per metal: recycled, treated or burned for energy, disposed of or released, total; "
                                   "per chemical in water: to surface water, to sewer treatment plants",
            "facilities": out}

def _ef(table, doc):
    for i in range(6):
        try:
            v = json.loads(get(EF % (table, doc), timeout=60))
            if isinstance(v, list):
                return v
        except urllib.error.HTTPError as e:   # Envirofacts answers 429 when asked too fast: back off longer
            time.sleep((15 if e.code == 429 else 3) * (i + 1))
            continue
        except Exception:
            pass
        time.sleep(3 * (i + 1))
    return None

def shipments(plants, find):
    """Every off-site shipment in the plants' metal reports: p["shipped"] = [[metal, code, pounds, receiver key], ...],
    largest first, and the receiving facilities {key: {name, street, city, state, zip, where, company}}; `where` is
    "region" for a receiver in the region's ZIP codes, else its state. Envirofacts answers one report per request
    and drops connections, so requests run in parallel with retries; a plant whose reports could not all be read
    keeps its shipments from the previous pull and is marked shipped_incomplete."""
    try:
        old = {f["trifd"]: f for f in json.load(open(P("data", "waste.json")))["tri"]["facilities"]}
    except Exception:
        old = {}
    zips = json.load(open(P("data", "region_zips.json")))["zips"]
    docs = sorted({d for p in plants for _, d in p.get("_docs", [])})
    with ThreadPoolExecutor(4) as ex:
        qty = dict(zip(docs, ex.map(lambda d: _ef("tri_transfer_qty", d), docs)))
        loc = dict(zip(docs, ex.map(lambda d: _ef("tri_off_site_transfer_location", d), docs)))
    receivers, failed = {}, 0
    for p in plants:
        docs_p = p.pop("_docs", [])
        if any(qty[d] is None or loc[d] is None for _, d in docs_p):
            failed += 1
            p["shipped"] = (old.get(p["trifd"]) or {}).get("shipped", [])
            p["shipped_incomplete"] = True
            continue
        ship = {}
        for metal, d in docs_p:
            where = {l["transfer_loc_num"]: l for l in loc[d]}
            for q in qty[d]:
                code, lb = q.get("type_of_waste_management") or "", q.get("total_transfer") or 0
                if code not in MCODES or lb <= 0 or q["transfer_loc_num"] not in where:
                    continue
                l = where[q["transfer_loc_num"]]
                key = l.get("epa_registry_id") or "|".join((l.get("off_site_name") or "", l.get("city_name") or "", l.get("state_abbr") or ""))
                if key not in receivers:
                    z, stt = (l.get("zip_code") or "")[:5], l.get("state_abbr") or ""
                    city = (l.get("city_name") or "").title()
                    receivers[key] = {"name": titlecase(l.get("off_site_name") or ""), "street": (l.get("off_site_street_address") or "").title(),
                                      "city": city, "state": stt, "zip": z, "where": "region" if z in zips else stt,
                                      "company": find(l.get("off_site_name") or "", l.get("off_site_street_address") or "", city) if z in zips else None}
                ship[(metal, code, key)] = ship.get((metal, code, key), 0) + lb
        p["shipped"] = sorted(([m, c, round(v), k] for (m, c, k), v in ship.items() if v >= 0.5), key=lambda x: -x[2])
    print("tri: shipments read for %d of %d plants%s" % (len(plants) - failed, len(plants), "; the rest keep the previous pull" if failed else ""))
    if failed:   # keep the receivers the previous pull named
        try:
            prev = json.load(open(P("data", "waste.json")))["tri"].get("receivers", {})
            for p in plants:
                for _, _, _, k in p.get("shipped", []):
                    if k not in receivers and k in prev:
                        receivers[k] = prev[k]
        except Exception:
            pass
    return receivers

def rcra(find):
    cycle = datetime.date.today().year - 1
    cycle -= cycle % 2 == 0   # cycles are odd years
    for cycle in range(cycle, cycle - 6, -2):
        rows = []
        for f in COUNTIES:
            rows += json.loads(get(BR % (ABBR[f[:2]] + f[2:], cycle)))
        if len(rows) > 200:
            break
    else:
        raise RuntimeError("no Biennial Report cycle found")
    handlers, aqueous = {}, {}
    def handler(d, r):
        street = " ".join(x for x in (r.get("location_street_no"), r.get("location_street1")) if x)
        return d.setdefault(r["handler_id"], {"id": r["handler_id"], "name": r["handler_name"], "street": street, "city": (r.get("location_city") or "").title(),
                                      "state": r.get("location_state"), "zip": (r.get("location_zip") or "")[:5], "naics": r.get("primary_naics"),
                                      "county": {"IN": "18", "MI": "26"}.get(r.get("location_state"), "") + (r.get("county_code") or "")[2:], "streams": {}})
    for r in rows:
        if r.get("br_form") != "GM" or num(r.get("generation_tons")) <= 0:
            continue
        # codes can arrive run together ("D002D007") or mixed with state codes ("TCMT"): keep the federal ones
        codes = re.findall(r"[DFKPU]\d{3}", (r.get("federal_waste_codes") or "") + " " + (r.get("waste_code_group") or ""))
        metal = sorted({c for c in codes if c in METAL_CODES})
        desc = (r.get("description") or "").strip()
        if r.get("wastewater") == "Y":   # EPA's flag, from the waste's form code and how it was managed
            h = handler(aqueous, r)
            s = h["streams"].setdefault((desc.lower(), tuple(sorted(set(codes)))), {"description": desc, "codes": sorted(set(codes)), "tons": 0.0, "managed": set(), "receivers": set()})
            s["tons"] += num(r.get("generation_tons"))
            if r.get("management_category"):
                s["managed"].add(r["management_category"].lower())
            if r.get("receiver_id"):
                s["receivers"].add(r["receiver_id"])
            elif r.get("management_location") == "ONSITE":
                s["receivers"].add("onsite")
        if not metal and not METAL_WORDS.search(desc):
            continue
        h = handler(handlers, r)
        key = (desc.lower(), tuple(metal))
        s = h["streams"].setdefault(key, {"description": desc, "codes": metal, "tons": 0.0, "managed": set()})
        s["tons"] += num(r.get("generation_tons"))
        if r.get("management_category"):
            s["managed"].add(r["management_category"].lower())
    out = []
    for h in handlers.values():
        h["streams"] = sorted(({**s, "tons": round(s["tons"], 2), "managed": sorted(s["managed"])} for s in h["streams"].values()), key=lambda s: -s["tons"])
        h["tons"] = round(sum(s["tons"] for s in h["streams"]), 2)
        h["company"] = find(h["name"], h["street"], h["city"], epa_id=h["id"])
        out.append(h)
    out.sort(key=lambda h: -h["tons"])
    aq = []
    for h in aqueous.values():
        h["streams"] = sorted(({**s, "tons": round(s["tons"], 2), "managed": sorted(s["managed"]), "receivers": sorted(s["receivers"])}
                               for s in h["streams"].values()), key=lambda s: -s["tons"])
        h["tons"] = round(sum(s["tons"] for s in h["streams"]), 2)
        h["company"] = find(h["name"], h["street"], h["city"], epa_id=h["id"])
        aq.append(h)
    aq.sort(key=lambda h: -h["tons"])
    return {"cycle": cycle, "units": "tons generated in the year", "codes": METAL_CODES, "handlers": out,
            "aqueous": aq, "receivers": receivers({x for h in aq for s in h["streams"] for x in s["receivers"]} - {"onsite"}, cycle)}

def receivers(ids, cycle):
    """Name and place of each facility that received a stream, from its own Biennial Report rows (a receiver files
    the WR form, so it is in br_reporting); an ID that is not found keeps only the ID."""
    out = {}
    for i in sorted(ids):
        try:
            r = json.loads(get("https://data.epa.gov/efservice/br_reporting/handler_id/%s/rows/0:1/JSON" % i, timeout=60))
        except Exception:
            r = []
        if r:
            out[i] = {"name": titlecase(r[0].get("handler_name") or i), "city": (r[0].get("location_city") or "").title(), "state": r[0].get("location_state") or ""}
    return out

def review_list(out):
    """audits/epa-unmatched.csv: EPA plants in manufacturing or recycling (NAICS 31-33, 4239, 5629) with no company file on
    the map, noting when a closed, presumed-closed or removed file has the same address (often a rename or a new occupant,
    as with plants presumed closed that kept reporting under another name). A review list; it changes nothing."""
    cs = companies()
    gone = {}
    for c in cs:
        st = next((k for k in ("closed", "presumed_closed", "removed") if c.get(k)), None)
        k = addr_key((c.get("address") or "").split(",")[0], c.get("city"))
        if st and k:
            gone.setdefault(k, "%s file %s (%s)" % (st.replace("_", " "), c["_id"], c["name"]))
    try:
        hand = {m["epa_id"]: m.get("note", "") for m in tomllib.load(open(P("data", "waste_matches.toml"), "rb")).get("match", []) if not m["file"]}
    except FileNotFoundError:
        hand = {}
    checked = {}   # earlier checks of these plants (audits/epa-plant-check-*.csv), so a review does not start over
    for n in sorted(f for f in os.listdir(P("audits")) if f.startswith("epa-plant-check-") and f.endswith(".csv")):
        for r in csv.DictReader(open(P("audits", n))):
            for i in r["epa_id"].split(" / "):
                checked[i.strip()] = "%s (%s): %s" % (r["decision"], n[16:-4], r["evidence"])
    rows, seen = [], set()
    rc = out.get("rcra") or {}
    for kind, items, idk in (("TRI", (out.get("tri") or {}).get("facilities", []), "trifd"), ("RCRA", rc.get("handlers", []) + rc.get("aqueous", []), "id")):
        for x in items:
            n = str(x.get("naics") or "")
            if x[idk] in seen:
                continue
            seen.add(x[idk])
            if x.get("company") or not (n[:2] in ("31", "32", "33") or n[:4] in ("4239", "5629")):
                continue
            note = hand.get(x[idk]) and "left unlinked by hand: " + hand[x[idk]] or gone.get(addr_key(x["street"], x["city"])) and "same address as a " + gone[addr_key(x["street"], x["city"])] or "no company file"
            if kind == "TRI":
                size = "%d lb metal waste" % sum(v[3] for v in x["metals"].values()) if x["metals"] else \
                    "%d lb to water or sewer" % sum(v[0] + v[1] for v in x.get("water", {}).values())
            else:
                size = "%s t %s" % (x["tons"], "wastewater" if x["streams"] and "receivers" in x["streams"][0] else "hazardous waste")
            rows.append([kind, x[idk], titlecase(x["name"]), "%s, %s, %s" % (x["street"].title(), x["city"], x.get("state", "")), n, size, note, checked.get(x[idk], "")])
    with open(P("audits", "epa-unmatched.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["dataset", "epa_id", "name", "address", "naics", "reported", "note", "last check"])
        w.writerows(rows)
    print("audits/epa-unmatched.csv: %d EPA plants without a company file on the map" % len(rows))

def main():
    path = P("data", "waste.json")
    try:
        out = json.load(open(path))
    except FileNotFoundError:
        out = {}
    find = company_index()
    if "--rematch" in sys.argv:
        for f in (out.get("tri") or {}).get("facilities", []):
            f["company"] = find(f["name"], f["street"], f["city"], f["lat"], f["lon"], f["trifd"])
        for r in ((out.get("tri") or {}).get("receivers") or {}).values():
            if r.get("where") == "region":
                r["company"] = find(r["name"], r["street"], r["city"])
        for h in (out.get("rcra") or {}).get("handlers", []) + (out.get("rcra") or {}).get("aqueous", []):
            h["company"] = find(h["name"], h["street"], h["city"], epa_id=h["id"])
        json.dump(out, open(path, "w"), indent=1, sort_keys=True)
        review_list(out)
        print("rematched: TRI %d, RCRA %d plants with a company file" % (sum(1 for f in out["tri"]["facilities"] if f["company"]),
                                                                       sum(1 for h in out["rcra"]["handlers"] if h["company"])))
        return
    ok = 0
    for name, fn in (("tri", tri), ("rcra", rcra)):
        try:
            out[name] = fn(find)
            ok += 1
            items = out[name].get("facilities") or out[name].get("handlers")
            print("%s: %d plants, %d matched to a company file" % (name, len(items), sum(1 for x in items if x.get("company"))))
        except Exception as e:
            print("%s: failed (%s); keeping the previous data" % (name, e))
    if not ok:
        raise SystemExit("no EPA dataset could be pulled")
    out["source"] = "U.S. EPA Toxics Release Inventory basic data files; RCRA Biennial Report (Envirofacts)"
    out["pulled"] = datetime.date.today().isoformat()
    json.dump(out, open(path, "w"), indent=1, sort_keys=True)
    print("wrote data/waste.json")
    review_list(out)

if __name__ == "__main__":
    main()
