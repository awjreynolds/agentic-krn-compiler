# Agentic KRN Compiler

An experimental, independent Python compiler for producing an inspectable **Reviewable KRN**
from a governed Area Definition and an immutable local Evidence Snapshot. It does not import or
run SATN.

The rule includes non-Strategic Road Network A-road sections and B-road sections with route
geometry evidencing a Scheduled Local Bus Service. It excludes the SRN, C roads and unclassified
roads. Missing classification, trunk status, or required B-road route geometry is an explicit
Evidence Gap—not an assumed exclusion.

## WECA Demonstrator

The checked-in demonstrator covers exactly Bath and North East Somerset (`E06000022`), Bristol
(`E06000023`) and South Gloucestershire (`E06000025`). North Somerset is not included. Open the
[interactive review map](https://awjreynolds.github.io/agentic-krn-compiler/) or browse the
generated files in [`docs/`](docs/).

This first demonstrator bootstraps road geometry/classification from the local SATN project's
pinned OS Open Roads extract. Because that extract has no trunk flag, an OSM motorway/trunk
spatial match is used as a clearly labelled provisional SRN approximation. The pinned OSM bus
relation response contains 289 attributable relation records but **no route-member geometry**;
therefore it cannot evidence traversal and every otherwise eligible B-road section remains an
Evidence Gap. It is not BODS evidence. Replacing that adapter with a pinned BODS TransXChange
Track or GTFS shapes snapshot is the intended reversible next step.

The demonstrator is not an adopted KRN, engineering design, safety audit, legal finding, service
plan, prioritisation exercise, or investment case. OS Open Roads is generalised centreline data;
the 40 m OSM match is an inference, not survey-grade proof.

Source acknowledgements: Contains OS data © Crown copyright and database right 2026.
© OpenStreetMap contributors, data available under the Open Database Licence.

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
  --osm-roads ../banes-satn/data/snapshots/weca-osm-current/network.geojson \
  --osm-bus-relations examples/weca/source/osm-bus-relations-2026-08-11.json \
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
uv build
```

Planning and delivery decisions are tracked in [Ship the WECA Key Route Network compiler
POC](https://github.com/awjreynolds/agentic-krn-compiler/issues/1).
