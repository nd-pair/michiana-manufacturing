# For AI agents working in this repository

This repository holds the data and code behind the Michiana Manufacturing map
(https://nd-pair.github.io/michiana-manufacturing). People are invited to point their own coding
agents at it, to explore the data and to propose corrections as pull requests. This file gives an
agent its bearings. The rules every change follows are in [CURATION.md](CURATION.md); read it
before editing anything.

## Where things are

- `companies/` — one TOML file per site (name, city, address, sector, products, headcount, status).
  The file name is the company's id. Read them all with `scripts/common.py`:
  `from common import companies; cs = companies()` (run from `scripts/`).
- `data/` — everything pulled from public sources, as JSON or TOML: federal awards (`federal.json`),
  SAM.gov registrations (`sam.json`), EPA waste and shipments (`waste.json`), water permits
  (`discharge.json`), employment (`qcew.json`, `bls.json`, `census.json`), FDA registrations, WARN
  notices, patents, and hand-written lists such as `critical_materials.toml`,
  `rare_earth_magnets.toml` and `nd_relationships.toml`. The header of each `scripts/pull_*.py`
  says what its file holds and where it comes from.
- `audits/` — review lists and check results (CSV and Markdown), and `loop-log.md`, a log of past fixes.
- `site/` — the page's HTML, CSS and JavaScript; `scripts/build.py` turns `companies/` + `data/` +
  `site/` into `docs/`, which GitHub Pages serves.
- [README.md](README.md) documents every field, source and script.

## Exploring

Answer questions from the files, not from memory: load the company files and the JSON in `data/`
and compute. Most datasets carry a `company` field with the id of the matching company file, so they
join on it. Headcounts are approximate and dated; awards and waste figures are as reported to
the agency.

## Proposing a change

1. Make one focused change on a branch: a correction, a closure, a new company, a fix to a script.
2. Follow CURATION.md: public information only; a dated source (URL) for every fact you add or
   change; name companies, not people; no phone numbers or personal contact details; never delete a
   company file (mark it `closed`, `presumed_closed` or `removed` with a reason).
3. Check it:
   ```bash
   scripts/fetch_theme.sh            # once: the site's shared page chrome
   python3 scripts/build.py          # must finish without an error
   python3 scripts/check_consistency.py
   ```
4. Commit only source files (`companies/`, `data/`, `site/`, `scripts/`, Markdown). Leave `docs/`
   alone: the build workflow rebuilds it after the merge.
5. Open a pull request that says what changed and cites the sources. A maintainer reviews every
   pull request before it is merged.
