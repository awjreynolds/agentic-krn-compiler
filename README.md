# Agentic KRN Compiler

An experimental, independent Python compiler for producing an inspectable **Reviewable KRN**
from a governed Area Definition and an immutable local Evidence Snapshot. It does not import or
run SATN.

The rule includes every non-Strategic Road Network A-road, B-road and C-road section. For this
POC, OS Open Roads `Classified Unnumbered` is the available C-road proxy; `Unclassified` and
`Not Classified` roads stay out. Bus-route evidence is not required. Missing classification or
governed SRN status is an explicit Evidence Gap—not an assumed exclusion.

## WECA Demonstrator

The checked-in demonstrator covers exactly Bath and North East Somerset (`E06000022`), Bristol
(`E06000023`) and South Gloucestershire (`E06000025`). North Somerset is not included. Open the
[interactive review map](https://awjreynolds.github.io/agentic-krn-compiler/) or browse the
generated files in [`docs/`](docs/).

This demonstrator bootstraps road geometry and classification from the local SATN project's
pinned OS Open Roads extract. SRN exclusion uses the checked-in
[`weca-srn-policy.json`](examples/weca/source/weca-srn-policy.json): every `Motorway` feature plus
A36 and A46. It does not use OSM `highway=trunk` as SRN authority. National Highways identifies
A36/A46 as the existing SRN corridor and parts of A37 as MRN in its
[M4 to Dorset Coast study](https://nationalhighways.co.uk/media/qvqj0eda/m4-to-dorset-coast-strategic-study-v3.pdf);
its [roads-we-manage page](https://nationalhighways.co.uk/roads-and-travel/road-projects/roads-we-manage/)
provides the wider authoritative context.

The map gives included MRN, other A, B and C roads distinct colours and independently selectable
layers. SRN is a fifth default-visible layer labelled **Excluded from KRN**; other exclusions and
Evidence Gaps are optional review layers. Because the cited study says only *parts* of A37 are
MRN, the map's `mrn` tier for every in-area A37 section is explicitly a provisional road-number
proxy, not an authoritative section-level designation.

The demonstrator is not an adopted KRN, definitive SRN/MRN dataset, engineering design, safety
audit, legal finding, service plan, prioritisation exercise, or investment case. OS Open Roads is
generalised centreline data, and the bounded SRN/MRN policy must be reviewed before reuse.

Source acknowledgements: Contains OS data © Crown copyright and database right 2026.
The review map basemap is © OpenStreetMap contributors.

## Install and compile

Python 3.12+ and [uv](https://docs.astral.sh/uv/) are required.

```sh
uv sync --frozen
uv run krn --version
uv run krn compile tests/fixtures/synthetic/area.json --output build/synthetic-krn
```

The output directory always contains:

- `network.geojson`: every candidate KRN Section with its decision, reason and evidence fields;
- `provenance.json`: SHA-256-bound inputs, source attribution, counts and artifact fingerprint;
- `review-report.pdf`: deterministic single-page A1 landscape vector map and five-category legend;
- `review-map/index.html`: deterministic static interactive review map and downloads.

The Area Definition records the expected SHA-256 of `snapshot.json`. Compilation stops if the
snapshot bytes differ.

## Reproduce the checked-in WECA site

The bootstrap command expects the SATN repository beside this repository and uses only its local,
pinned inputs. It does not import SATN code.

```sh
uv run python scripts/build_weca_snapshot.py \
  --open-roads ../banes-satn/data/governed/weca-os-open-roads-2026-04-07.geojson \
  --boundaries ../banes-satn/data/snapshots/weca-osm-current/boundary.geojson \
  --srn-policy examples/weca/source/weca-srn-policy.json \
  --output examples/weca/evidence
uv run krn compile examples/weca/evidence/area.json --output docs
```

Serve it locally (opening the HTML directly also works because the map data is embedded):

```sh
uv run python -m http.server 8000 --directory docs
```

Then visit <http://localhost:8000/>.

## Verify

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv build
```

Planning and delivery decisions are tracked in [Ship the WECA Key Route Network compiler
POC](https://github.com/awjreynolds/agentic-krn-compiler/issues/1).
