# Michiana Manufacturing

An interactive map of the manufacturing and technology companies of the South Bend–Elkhart region,
by the [Correll Lab](https://correlllab.nd.edu) at the University of
Notre Dame, published as a project of the Physical AI and Robotics Initiative.

The pages are framed in the initiative's site chrome — header with the PAIR logo, navigation, footer —
from [`nd-pair/pair-theme`](https://github.com/nd-pair/pair-theme), pinned in `theme.lock`. A clone
needs it once before building: `scripts/fetch_theme.sh && python3 scripts/build.py`.

**Live:** https://nd-pair.github.io/michiana-manufacturing/

Each company stands as a column at its street address on a true-scale globe. Column height is
headcount (log scale), color is the sector. Pan and zoom from the Chicago–Cleveland span down to
the Notre Dame campus; filter by sector or by what companies make; sort the side panels by number
of companies or by staff.

Only **public information** belongs in this repository: what a company says about itself on its
website, in filings, press and business directories, and public government datasets.

Most of the roughly 1,200 companies were imported from the U.S. Department of Homeland Security's
**HIFLD General Manufacturing Facilities** dataset (every NAICS 31–33 facility, with address,
product line, website and an employee estimate), as served by the Department of Energy's NETL
ArcGIS service. `python3 scripts/import_hifld.py` fetches the Michiana counties and writes one
file per facility; it never overwrites a file that exists, and a hand-written file for the same
company (same website domain or name) always wins. Imported files are ordinary files: edit them,
rename them, or delete them.

HIFLD's base year is 2022, so plants with 20 or more employees are also imported from **OSHA's
establishment-specific injury and illness data** (Form 300A, which manufacturers of that size must
file every year, with the annual average number of employees). OSHA's site turns away scripts, so
download the latest "300A Summary Data" file by hand from
<https://www.osha.gov/Establishment-Specific-Injury-and-Illness-Data> once a year (filings are due
March 2) and run `python3 scripts/import_osha.py <file.csv or .zip>`. It keeps NAICS 31–33
establishments whose ZIP code lies mostly in a region county (`data/region_zips.json`), matches them
to existing files by OSHA ID, street address or name in the same city, replaces estimated headcounts
with OSHA's reported figure, and writes new files for the rest after checking the county with the
Census geocoder; departments a company files separately at one address become one plant.
`data/osha.json` keeps every year's establishments, so a plant that stops filing is flagged for review.
Rules worth knowing when reading its output:

- Town names are written one way (`canon_city`: "LaPorte" and "La Porte" are one town), and county
  grid roads match however they are written ("1350N" = "1350 North"), as do Saint, Mount and Fort
  ("Saint Jerome Street" = "St Jerome St"). A new file takes its state from the county it geocodes to.
- A filing at another house number on a file's street is its own plant once that file stands for
  another one (Keystone's numbered plants on Hackberry Drive). House numbers of different lengths
  stay together, since Elkhart County has two numbering systems.
- A file moves to its own filing's street address. A PO box or a repeated town name is stripped
  first; a filing that lists two addresses is not used.
- A new tenant at a closed plant's address gets its own file, so the closure stays on record.
- A plant that files under another industry code (a modular builder as construction, some makers as
  wholesalers) keeps a current headcount: a second pass refreshes the count of a file at the same
  address with a shared name word. It never adds or renames files, and farm filings are left out.
- One headcount filed for several addresses counts as company-wide only when the hours worked match
  too. A file's own single-establishment figure is corrected from its filing.
- Filed industry text that says only "Manufacturing", "Retail" or the code is replaced by the official
  title (`data/naics_titles.json`, made once by `scripts/make_naics_titles.py`).
- Industry codes are kept in NAICS 2022. Codes from the 2002 to 2017 editions (HIFLD still uses 332116
  for metal stamping) are converted through the Census concordances, chained in
  `data/naics_concordance.json` (made once by `scripts/make_naics_concordance.py`, which needs
  `pip3 install xlrd` for the two old-format files); the HIFLD import does the same.
- Indiana addresses that the Census geocoder and OpenStreetMap do not know (private and new industrial
  streets such as Brinkley Way, Lakota Lane, Decio Drive) are looked up in Indiana's statewide address
  points (Indiana Geographic Information Office, IndianaMap; `geocode.indiana_point`): same house
  number, street name and town or ZIP code, in a region county.
- A plant no geocoder can place goes to its town: `data/places.toml`, else the median of the plants
  mapped there, else the center of a small ZIP code area (`data/zip_centers.json`, made once by
  `scripts/make_zip_centers.py`). It is marked `location_precision = "city"`.

## Adding a company

A company is one short text file in [`companies/`](companies/). Copy the template below into a
new file named after the company (lowercase, hyphens, `.toml`), fill it in, and open a pull
request. The map rebuilds itself when the change is merged. You can do all of this in the
browser: open `companies/`, press **Add file → Create new file**.

```toml
name = "Acme Gear Works"
kind = "company"                 # or "university" for a university unit
city = "Elkhart"
state = "IN"
address = "123 Industrial Pkwy, Elkhart, IN 46516"
lat = 41.68570                   # optional; see "Positions" below
lon = -85.93470
website = "https://www.example.com"

sector = "Metal"                 # one of the names in data/sectors.toml
products = ["Gears & splines", "Precision machining"]

employees = 48                   # optional, whole number
employees_scope = "site"         # "site" = this location; "company" = company-wide
employees_note = "company website, 2026"

description = "One or two sentences on what the company makes, from its own public material."
```

Field by field:

| Field | Required | Notes |
| --- | --- | --- |
| `name`, `city`, `state` | yes | |
| `address` | no | Street address; used for the position and shown in the detail panel |
| `lat`, `lon` | no | Decimal degrees. Without them the column sits at the city center (the city must be in `data/places.toml`) |
| `website` | no | Public website |
| `sector` | yes | One of the ten sectors in [`data/sectors.toml`](data/sectors.toml); imported files get one from the facility's 3-digit NAICS code |
| `products` | yes | Free text, one or more. Reuse existing names where they fit so the product filter stays useful |
| `employees`, `employees_scope`, `employees_note` | no | Approximate is fine; say where the number comes from and whether it is this site or the whole company |
| `description` | no | Plain language, from public sources |
| `employees_year`, `employees_quality` | no | Year of the headcount and `"reported"` or `"estimate"`; shown with every figure |
| `parent` | no | Groups the plants of one company under this name (otherwise grouped by shared website or base name) |
| `standalone` | no | `true` keeps an entry out of automatic grouping, e.g. a fund whose page lives on another organization's site |
| `manufacturer` | no | `false` leaves the company out of every count (on the map still); `true` counts it. Without it, NAICS 31–33 and hand-written companies count, and software firms, SBIR research firms with no production, investors and universities do not |
| `presumed_closed`, `presumed_closed_reason` | no | Date of a verification check that found an imported record closed without a dated source, or with no current trace; the entry is left off the map until a same-name OSHA filing or a dated source shows it operating (see CURATION.md) |
| `unconfirmed`, `unconfirmed_reason` | no | The company operates in the region, but no current source confirms a plant at this address; shown as a dim column and a note on the card (see CURATION.md) |
| `verified`, `verified_note` | no | Date and finding of a verification check that found the plant operating at this address (`scripts/apply_checks.py`); later checks can skip it |
| `osha_occupant` | no | Set by `scripts/import_osha.py` when another name filed with OSHA at this file's address: a successor, rename or new tenant to review. Shown on the card |
| `uei` | no | Unique Entity ID; federal and SBIR awards then match exactly. Filled in automatically once a unique name match is found |
| `cage` | no | CAGE code from the site's SAM.gov registration (the record whose physical address is this site), shown on the card next to the UEI; kept current by `scripts/pull_sam.py` |
| `location_precision` | no | `"city"` when lat/lon is a city center rather than the address (used for SBIR firms) |
| `humanoid`, `humanoid_not`, `humanoid_evidence`, `humanoid_note` | no | Humanoid parts the company supplies (ids from [`data/humanoid.toml`](data/humanoid.toml)), inferred ones it does not, `"confirmed"` or `"self-reported"` once that is established, and a note on what was confirmed |
| `formerly`, `status_note` | no | A former name (still found by search) and a one-line note on ownership or status, both shown in the detail panel |
| `removed`, `removed_reason` | no | Takes an entry off the map that should not be on it (duplicate, outside the region, not a manufacturer), keeping the file; set with `scripts/remove_company.py` |
| `closed`, `closed_note`, `closed_source` | no | Date the site closed (`closed = 2009-11-04`, or `"2015"` when only the year is known), how we know, and a link. The entry is then left off the map |
| `made_to_order`, `job_shop`, `product_lines`, `end_markets`, `variety_scope`, `variety_source`, `variety_checked` | no | How the company describes its own production: built to order or from a catalog, contract and job-shop work, number of product families, and end markets from [`data/end_markets.toml`](data/end_markets.toml), with the pages read and the date. Rules in CURATION.md, "Variety and end markets"; summarized by `scripts/variety_summary.py` into `data/variety.json`. Not shown on the map |

**Closed companies.** Do not delete the file of a company that has shut down: the monthly HIFLD
import would add the facility again, since HIFLD lags closures by years. Add `closed` with the date
and a `closed_note` with the source instead. The build leaves the entry off the map and the
importers keep skipping it. To find candidates, run `python3 scripts/check_closed.py`: it checks every
company website (domain gone, parked, redirected to another company) and writes a review list to
`data/.closure-review.csv`, which is not committed. It adds two public-record signals: Indiana WARN
closing notices matched to a plant whose closing date has passed (`scripts/pull_warn.py`, monthly; a
notice filed under a new owner's name is matched by hand in `data/warn_matches.toml`,
`data/warn.json`; Michigan publishes no table), and plants that filed with OSHA one year but not the
next. A dead website is a lead, not proof; confirm each
closure from a dated source before marking it. `scripts/check_coverage.py` compares the map with the Census Bureau's County Business Patterns
(manufacturing establishments by county, size and industry, and by ZIP code and size, sorted by the
number of plants with 20 or more employees the map is missing; `audits/coverage-check.csv`).
`scripts/check_consistency.py` checks the files against each other: coordinates outside the region's
counties, two files at one address (also under two town names), with one name within 300 m, or with
related names next door on one street, site headcounts above 5,000,
sectors that disagree with NAICS, and city-level placements (`audits/consistency-check.csv`).
It places plants in counties with the Census Bureau's detailed county outlines,
`data/region_counties_detail.json`, made once by `scripts/make_county_detail.py`. The map's own
outlines in `data/region_counties.json` are simplified and are off by up to 2 km near county lines.
`scripts/check_sites.py` (monthly) reads the addresses on each company's own website and compares them
with the file's: `audits/site-address-check.csv` lists matches, the same street under another number
(Elkhart County's two numbering systems), other addresses in the region, and sites without one. It
changes nothing; a person moves a plant when the company's own site shows it elsewhere. Sample audits of the imported records, with every finding and its source, are in
[`audits/`](audits/) (November 2026: 100 HIFLD records, then the rest in batches). `scripts/apply_checks.py`
applies a batch of per-record web findings under CURATION.md and logs each action to a CSV.

**Positions.** If you give an address but no `lat`/`lon`, run `python3 scripts/geocode.py` and it
looks the address up on OpenStreetMap and writes the coordinates into the file. Check the result
on the map.

**Sectors and labels.** Sectors and their colors live in `data/sectors.toml`; cities, reference
metros, state labels and the campus landmark in `data/places.toml`.

## Layers and panels

The page has four tabs, each with its own link (`#tab=occupations`, `#tab=outlook`,
`#tab=humanoid`): **Companies** (the map, sectors, products, roster, federal footprint, capabilities
and timeline), **Occupations** (workforce, manufacturing employment and the occupations humanoids
could help), **Physical AI outlook** (the six humanoid deployment benefit pillars) and
**Humanoid supply chain**. Filters carry across tabs, and a company named on another tab opens on the map.
Without WebGL the map shows a notice and everything else still works. The page carries:

- **Federal footprint.** Procurement contracts and grants since FY2016 performed in the region (place of
  performance, not the recipient's address) for every company, from USAspending.gov, matched by UEI or
  recipient name, plus the region-wide totals by awarding agency.
  A filter shows only companies with federal awards. `scripts/pull_federal.py` → `data/federal.json`.
- **SAM.gov registrations.** CAGE codes (and UEIs where a file has none) from SAM.gov's monthly public entity
  extract, matched by UEI or by physical address and name, so each code sits on the site SAM lists.
  `scripts/pull_sam.py` → `data/sam.json` and the `cage`/`uei` fields; it also lists active registrations
  that match a presumed-closed file and registered manufacturers with no file
  (`audits/sam-manufacturers-not-on-map.csv`). Needs the `SAM_API_KEY` secret (a personal SAM.gov key: 10 requests a
  day; a run makes one) and runs on the 10th in [`sam.yml`](.github/workflows/sam.yml), through February 2027: the
  key is good for 99 days from 2026-11-21, so scheduled runs stop after that (see the workflow to resume with a new key).
- **Certifications.** FDA medical-device establishment registrations from openFDA
  (`scripts/pull_fda.py` → `data/fda.json`), shown as a badge and a filter. Other certifications
  (AS9100, ISO 9001, Nadcap, CMMC) go in a company file as `certifications = ["AS9100", ...]`
  from the company's own public statements; the registries themselves are not open for bulk use.
- **SBIR/STTR awards.** `scripts/pull_sbir.py` downloads SBIR.gov's public bulk award file
  (every award, refreshed monthly, about 65 MB), keeps awards to companies in the region's cities,
  matches them by website domain and then by name, and writes `data/sbir.json`; awards appear in
  the detail panel and the CSV export. Local SBIR firms that are not yet in the map are listed in
  that file for review. The script also accepts a CSV exported by hand from sbir.gov/awards.
- **Materials & recovery.** Its own tab, with seven views: metal in
  production waste by metal (EPA Toxics Release Inventory: how much is recycled, how much is not, and
  the largest unrecycled source), the largest unrecycled sources, metal-bearing hazardous waste (EPA
  RCRA Biennial Report), aqueous streams (TRI pounds of every listed chemical sent to sewer plants and
  surface water; the Biennial Report streams EPA flags as wastewater, with where each was shipped; and
  the Clean Water Act permits in effect, from EPA ECHO via `scripts/pull_discharge.py` → `data/discharge.json`:
  wastewater discharge permits with flow and pollutant loads from the latest year's discharge reports,
  sewer-use permits where the issuer reports them to EPA (Michigan City, La Porte, Plymouth, Bremen,
  Goshen and IDEM; not South Bend, Elkhart, Mishawaka or Warsaw), and industrial stormwater permits;
  matched to company files like the EPA plants, with hand matches in `data/waste_matches.toml`; and the
  industrial water withdrawals in the Indiana counties, from the Indiana DNR's Significant Water Withdrawal
  Facility data via `scripts/pull_withdrawals.py` → `data/withdrawals.json`, needs `xlrd`; Michigan's equivalent
  refuses automated requests; and the liquid waste the region's sites shipped on hazardous waste manifests,
  small generators included, from EPA's weekly e-Manifest bulk files via `scripts/pull_manifests.py` →
  `data/manifests.json`, which streams about 2 GB and deletes it), the critical materials companies likely work with (inferred from products
  and NAICS, `data/critical_materials.toml`, with the USGS 2025 and DOE lists; click to filter),
  the recyclers, coal ash at NIPSCO's Michigan City station (`data/waste_sites.toml`, by hand), and where
  rare-earth magnets show up in local products and scrap (`data/rare_earth_magnets.toml`, by hand, sourced).
  TRI metal waste is split into recycling on site and shipped off site, and every off-site shipment is
  listed with its receiving facility and EPA handling code (Envirofacts per-report tables) in the
  *Where it goes* view and on company cards; clicking a metal in *By metal* shows the companies whose
  reported waste contains it on the map.
  `scripts/pull_waste.py` → `data/waste.json` (EPA, no key; `--rematch` only re-matches plants to
  company files). EPA records filed under another name or address are matched by hand in
  `data/waste_matches.toml`; a plant that reported and has closed since is listed as closed. Each run
  also writes `audits/epa-unmatched.csv`, the EPA plants with no file on the map (including plants
  presumed closed that still report), noting any earlier check from `audits/epa-plant-check-*.csv`. Company
  cards show their reported metal waste, hazardous waste streams, releases to water and sewer, hazardous
  wastewater, liquid waste shipped, water permits, water withdrawn and likely critical materials; the
  "Metal waste reported to EPA" chip on the Companies tab filters the map. Company names in the tab open
  their card on the map, and the "Likely materials" rows filter the map and roster.
- **Notre Dame relationships.** The "Notre Dame relationship" chip on the Companies tab shows the
  organizations where Notre Dame's iNDustry Labs has a relationship at the senior leadership level
  (`data/nd_relationships.toml`, names and websites only; update it with
  `python3 scripts/import_nd_relationships.py <list.csv>` when iNDustry Labs sends a new list, then
  link new names by hand: `files`, `group = true` for every site of a company group, `names` for a
  company whose plants carry several names, or `off_map` with a reason). Company cards say so, and
  organizations outside the map's scope are listed in a note under the filters.
- **Recyclers.** The sector *Recycling & recovery* holds scrap yards, auto recyclers, secondary
  metal processors and plastics, paper, tire and e-waste recyclers. They are resource providers:
  shown on the map in their own color, with the materials they recover (`recovers`), but not counted
  as manufacturers. Unconfirmed leads are in `audits/recycler-leads-2026-11.csv`.
- **Capabilities.** `data/capabilities.toml` maps NAICS prefixes and product keywords to process
  capabilities (casting, machining, molding, circuit boards, ...). The panel counts companies per
  capability, names the largest site, flags capabilities with one or no company as a gap, and
  filters the map; with a sector or product filter active it becomes a gap analysis for that slice.
- **Manufacturing employment by county.** Annual private manufacturing employment from the BLS
  Quarterly Census of Employment and Wages (`scripts/pull_qcew.py` → `data/qcew.json`).
- **Timeline.** Two event streams, pulled by `scripts/pull_events.py` into `data/events_auto.json`:
  every SBIR/STTR award to a company on the map (phase, agency, title, amount) and every federal
  contract or grant of $250,000 or more performed in the region (start date, agency, description, amount) from USAspending.
  The panel follows the map filters, has a chip per stream, a year strip to narrow by year, and
  sorts by date or by amount; clicking an event selects the company and flies to it.
- **Sorting.** Every panel with numeric columns sorts by any of them from its header (companies,
  staff, dollars, date), as does the roster (company, sector, employees, federal dollars).
- **Distance rings.** 25, 50 and 100 km from the campus, straight-line distance.
- **Provenance.** Every company carries `source` and `updated`; imported files say which dataset
  they came from. The detail panel shows both.
- **Sharing.** The URL hash holds the filters, layers and selection ("Copy link to this view"), and
  the roster downloads as CSV with every field.
- **Search, groups, rings.** Find a company by name above the map; plants of one company
  collapse under its name in the roster and the detail panel lists its other sites; distance rings
  and the "within" filter center on the selected company, or the campus when none is selected.
- **Sector employment.** The employment chart switches between counties and sectors (3-digit NAICS
  from the QCEW area files, folded into the map's sectors) and between head counts and an index.
- **Humanoid supply chain.** The goal is to make Michiana a hub for manufacturing physical AI,
  from motors and sensors to full humanoids. [`data/humanoid.toml`](data/humanoid.toml) lists the
  20 components of a full-size humanoid, each with a body region, a rough share of its cost and
  rules that match local companies by industry code or product description. The Humanoid supply chain tab
  draws a humanoid with each region shaded by the depth of local supply, counting either
  every company with a related capability (the potential) or what is available now: for
  build-to-print parts (machined, cast, stamped and molded parts, harnesses, board assembly) any
  capable contract shop, for the rest only companies confirmed to make the part. Tiles give the share of a humanoid's cost with two or more local
  suppliers in each view, the number of companies, robotics-related federal and SBIR awards by year,
  and the monthly trend: every build saves the current month's figures to `data/progress.json`.
  Clicking a region or component filters the map and roster. To confirm a supplier, add
  `humanoid = [...]` and `humanoid_evidence = "confirmed"` with a `humanoid_note` to its file.
  Milestones (first local actuator line, first assembled humanoid) go in
  [`data/milestones.toml`](data/milestones.toml) and appear on the timeline.
- **Humanoid deployment benefit.** The Physical AI outlook tab scores, in six pillars, where humanoid
  robots could benefit local manufacturers most. Five of the pillars compare the region with the
  U.S. (= 100); *local supply* has no U.S. benchmark and is scored against a fixed target (half of a
  humanoid's cost available locally = 100). The pillars: *task fit* (local jobs weighted by how much of
  the work is handling parts, repetitive motion, awkward postures and hazards, from O*NET),
  *high-mix potential* (jobs in custom and short-run industries; smaller establishments),
  *labor pressure* (unemployment, workers aged 55+, turnover), *adoption readiness* (mechanics,
  electricians, technicians and engineers per 1,000 jobs), *local supply* (from the humanoid panel)
  and *jobs and pay* (manufacturing job and pay growth over five years, value added per job).
  A pillar's score is the mean of its parts.
  The pillars are not combined into one score, so a gain in one never hides a loss in another
  (a composite index and a comparison with ten similar regions were dropped on 2026-11-15). None of
  them shows that workers gain or keep their jobs; read the jobs-and-pay pillar for that. An occupation table lists local jobs, task fit, the work a humanoid could take on and
  pay. Traits, industry and occupation lists are in
  [`data/opportunity.toml`](data/opportunity.toml); `scripts/pull_workforce.py` pulls O*NET,
  the Census Bureau's Quarterly Workforce Indicators (bulk files, no key) and BEA county GDP; the
  pillars are saved monthly with the humanoid figures in `data/progress.json`.
- **Notre Dame research.** `scripts/pull_nd_research.py` reads every federal grant, cooperative
  agreement and contract to the University of Notre Dame since FY2016, and its subawards on other
  institutions' awards, from USAspending.gov (all agencies), and keeps those about physical AI:
  robots, autonomy and drones, prosthetics and exoskeletons, haptics, legged or humanoid systems,
  robotic manufacturing (in the title, or three times in the description). NSF awards get their
  investigators from the NSF Award Search API. The outlook panel shows totals, active awards,
  agencies, years and a table; the awards also appear on the timeline as "Notre Dame research".
  Industry, foundation and state funding are not in this data.
- **Roster size.** The roster shows the first 20 companies in the current sort, with buttons for
  100 or all.
- **Workforce.** A panel with four views, sortable by any column; the first three are from the
  Bureau of Labor Statistics. *Specialization* lists every 3-digit manufacturing industry for the latest QCEW year
  with jobs, establishments, average pay against the U.S., the region's location quotient (its
  share of private jobs over the U.S. share) and the most concentrated county (`pull_qcew.py`).
  *Occupations* gives jobs, jobs per 1,000 and median pay for production, engineering and
  technician occupations in the four metro areas against the U.S. (OEWS). *Latest month* shows
  monthly manufacturing jobs per metro area (CES) and county unemployment rates (LAUS). The last
  two come from the BLS public API via `scripts/pull_bls.py` → `data/bls.json`; it works without a
  key (25 requests a day; one run uses about ten), and a free key stored as the repository secret
  `BLS_API_KEY` raises the limit. *Counties* shows, per county, manufacturing plants, jobs, value
  of shipments and the largest published industry (Economic Census 2022), residents who work in
  manufacturing and their median earnings (ACS 5-year), plants opened and closed in the latest year
  (Business Dynamics Statistics) and businesses without employees (Nonemployer Statistics), from
  `scripts/pull_census.py` → `data/census.json`. The Census API works without a key at low volume;
  the scripts use the repository secret `CENSUS_API_KEY` in GitHub Actions, or locally the file
  `~/.config/census/api_key`. The key never goes into the repo.
- **Patents.** `scripts/pull_patents.py` reads USPTO PatentsView. It needs a free API key
  (https://patentsview.org/apis/keyrequest) stored as the repository secret `PATENTSVIEW_API_KEY`;
  without it the step is skipped and the site shows no patent figures.
- **SBIR firms.** `scripts/import_sbir_firms.py` adds a company file for every SBIR/STTR firm in the
  region with an award since 2012 that is not on the map yet, placed at its city's center because
  small firms often list a home address; sectors come from the words in the award titles.
- **About the data and sector briefs.** `about.html` lists every source with match method, date and
  known gaps, with live counts; `brief.html` prints a one-page summary per sector (key figures,
  employment trend, largest companies, capability gaps, largest recent awards).
- **Theme.** Dark by default; the page's Light/Dark switch changes the map and panels with it and is
  remembered in the visitor's browser.

## Keeping the data current

[`refresh-data.yml`](.github/workflows/refresh-data.yml) runs on the 2nd of every month (and on
demand from the Actions tab): it imports new HIFLD facilities, re-pulls Indiana WARN notices, USAspending, SBIR.gov, openFDA, the timeline
streams, QCEW and the BLS workforce series, geocodes any file with an address but no coordinates, rebuilds and commits. Each source is
optional, so an outage at one does not block the others. Hand-written files are never touched.
[`sam.yml`](.github/workflows/sam.yml) pulls SAM.gov registrations on the 10th, after SAM publishes its monthly file, through February 2027 (when the API key expires).

## Automated news review

Once a month, after the data pulls, `scripts/review_llm.py` has Claude read the region's news and
apply what it finds, without a person approving each change. It is held to these limits:

- **Trusted sources only.** Claude's web search and page reading are restricted, by the API's own
  domain filter, to the outlets and government sites in [`data/news_sources.toml`](data/news_sources.toml).
- **Rules.** [`CURATION.md`](CURATION.md) is sent as its instructions: what counts as a closure,
  rename, move or new company, how to record humanoid capabilities and milestones, and what never
  goes in.
- **Checked in code.** A finding changes the data only if its source is on a trusted domain and was
  actually retrieved in that run, it is marked high confidence, its date is real and not in the
  future, and it matches exactly one company (or, for a new company, a known city, a valid sector,
  and an address or city that geocodes). Only a fixed set of fields can change, and files are never
  deleted.
- **Budget.** Each run stops starting new tasks before it could pass `LLM_BUDGET_USD` (set to 20 in
  the workflow); a typical month costs a few dollars. It searches last month's news three times
  (closures; new plants, acquisitions and renames; robotics and physical AI) and checks up to 15
  closure candidates from the website scan, in rotation.
- **Logged.** Every applied change, with its source, and each run's cost are in
  `data/news_review.json`; any change can be reverted from the git history.

**Open items and time to live.** Each review also lists the facts that are missing or doubtful in
`data/open_items.json`: a company without a street address, an address the geocoders cannot place, a
website whose domain no longer exists or is parked, and a status note marked unconfirmed or
disputed. It tries to fix each one once per run (a search of the trusted sources for addresses and
status notes, a new website scan, another geocoder try) and counts the attempt. After three
attempts (`ttl` in `data/news_sources.toml`) the doubtful fact is removed: the dead website link or
the unconfirmed note goes, and an address without a street number is dropped so the company stays
at its city's center; a full address that cannot be placed is kept. An item closes as soon as the
fact is fixed; every resolution and expiry is logged in the same file.

**Removing a company.** For entries that should not be on the map at all (duplicates, sites outside
the region, offices that make nothing, businesses that do not exist), run
`python3 scripts/remove_company.py <file or exact name> "<reason>"`. It sets `removed` and
`removed_reason`; the build leaves the entry off and the file stays, so the monthly imports do not
add it again (`--undo` restores it). A company that shut down is marked closed instead. Companies are
never removed automatically.

It needs an Anthropic API key in the repository secret `ANTHROPIC_API_KEY` (best a key from a
Console workspace with its own monthly spend limit); without it the step is skipped. Try it locally
with `python3 scripts/review_llm.py --dry-run`, which shows the plan without calling the API.

## Exploring with an AI agent

The page invites visitors to point their own coding agent at this repository, to explore the data
and to propose corrections as pull requests. [`AGENTS.md`](AGENTS.md) gives an agent its bearings.

## Building locally

```bash
python3 scripts/build.py        # companies/ + data/ + site/ -> docs/
python3 -m http.server -d docs  # then open http://localhost:8000
```

Python 3.11 or newer, no other dependencies. GitHub Pages serves `docs/` on `main`; the
[workflow](.github/workflows/build.yml) rebuilds `docs/` on every push and commits the result,
so commit only your source changes (`companies/`, `data/`, `site/`, `scripts/`) and leave
`docs/` to the workflow; after it runs, `git pull --rebase` picks up its commit.

## Layout

```
companies/      one TOML file per company (edit these)
data/           sectors, places, capabilities (edit these); county boundaries (Census; simplified for the map, detailed for placing plants), ZIP code centers and NAICS titles (Census), shorelines (Natural Earth); pulled datasets (federal, sam, fda, qcew, bls, census, waste, discharge, manifests, withdrawals, sbir, osha, warn); critical_materials.toml, waste_sites.toml and waste_matches.toml (edit these)
site/           the pages: Notre Dame Web Theme chrome (partials/), page.html + app.js (map), about.html, brief.html + brief.js, app.css
scripts/        review_llm.py (monthly news review), build.py, humanoid.py, opportunity.py, geocode.py, import_hifld.py, import_osha.py, import_sbir_firms.py, pull_warn.py, pull_federal.py, pull_sam.py, pull_sbir.py, pull_fda.py, pull_qcew.py, pull_bls.py, pull_census.py, pull_waste.py, pull_discharge.py, pull_manifests.py, pull_withdrawals.py, pull_workforce.py, pull_nd_research.py, pull_events.py, pull_patents.py, check_consistency.py, check_coverage.py, check_sites.py, check_closed.py, apply_checks.py, make_county_detail.py, make_zip_centers.py, make_naics_titles.py, make_naics_concordance.py, common.py
docs/           the built site (generated; do not edit by hand)
```

The page uses the University's web theme (NDT4) for its frame, as the PAIR site does, and
[three.js](https://threejs.org/) for the map.

## Sources and credits

Company descriptions, products and headcounts: the HIFLD General Manufacturing Facilities
dataset (U.S. DHS, public domain) for most entries, OSHA's Form 300A establishment data (U.S.
Department of Labor) for plants with 20 or more employees, and the companies' own websites, public
filings, press and business directories for the rest; headcounts are approximate and dated.
Layoff and closing notices: Indiana Department of Workforce Development (WARN). Federal awards: USAspending.gov. SBIR/STTR: SBIR.gov. Device registrations: openFDA. Employment, pay, occupations and unemployment: BLS (QCEW, OEWS, CES, LAUS). Task traits: O*NET 31.0 (CC BY 4.0). Workforce age and turnover: Census LEHD QWI. Plants, shipments, residents' earnings, openings and closures, nonemployers: Census Bureau Economic Census, ACS, BDS and Nonemployer Statistics. Metal waste and aqueous streams: EPA Toxics Release Inventory and RCRA Biennial Report. Water permits and discharge reports: EPA ECHO. Liquid waste shipments: EPA e-Manifest. Water withdrawals: Indiana DNR. Critical materials: USGS and DOE lists. Value added: BEA. County boundaries: U.S.
Census Bureau cartographic boundary files. Shorelines: Natural Earth. Code: MIT license (see
LICENSE); company data is factual public information.
