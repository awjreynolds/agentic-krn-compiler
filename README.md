# Agentic KRN Compiler

An experimental, independent Python compiler for producing an inspectable **Reviewable KRN**
from a governed Area Definition and an immutable local Evidence Snapshot. It does not import or
run SATN.

The rule includes every MRN and A-road section strategically. Motorways remain visible but are
excluded from the KRN. B, C and Unclassified sections qualify only where an active fixed-route
`route_type=3` GTFS trip shape is matched to that road on the declared service date. Frequency is
ignored; stops alone, AVL and demand-responsive services do not qualify. A negative layer says
**no confirmed current scheduled bus service**, not “no service”. Road classification remains
descriptive and does not determine bus qualification.

## WECA Demonstrator

The checked-in demonstrator covers the governed union of Bath and North East Somerset
(`E06000022`), Bristol (`E06000023`), North Somerset (`E06000024`) and South Gloucestershire
(`E06000025`). That boundary is the hard spatial limit for every emitted KRN Section. Open the
[interactive review map](https://awjreynolds.github.io/agentic-krn-compiler/) or browse the
generated files in [`docs/`](docs/).

This demonstrator bootstraps road geometry and classification from the local SATN project's
pinned OS Open Roads extract. The checked-in
[`weca-srn-policy.json`](examples/weca/source/weca-srn-policy.json) retains the governed SRN
evidence: every `Motorway` feature plus A36 and A46. Motorways are excluded from the KRN; A36 and
A46 are classified and displayed as A roads while retaining their SRN evidence in the emitted
features and provenance. It does not use OSM `highway=trunk` as SRN authority. National Highways
identifies A36/A46 as the existing SRN corridor and parts of A37 as MRN in its
[M4 to Dorset Coast study](https://nationalhighways.co.uk/media/qvqj0eda/m4-to-dorset-coast-strategic-study-v3.pdf);
its [roads-we-manage page](https://nationalhighways.co.uk/roads-and-travel/road-projects/roads-we-manage/)
provides the wider authoritative context.

The map gives MRN, other A, Motorways, B-served, B-no-confirmed-service, C-served,
C-no-confirmed-service and bus-qualified Unclassified roads distinct colours and independently
selectable default-visible layers. Every road-layer selector includes its clipped total length in
kilometres; optional Other Exclusions and Evidence Gaps remain available for review. Because the
cited study says only *parts* of A37 are MRN, the map's `mrn` tier for every in-area A37 section is
explicitly a provisional road-number proxy, not an authoritative section-level designation.

The map also has a separate, default-off **Scheduled bus routes — 2026-08-12** overlay. It is
built from active fixed-route GTFS shapes rather than stop proximity, and its clipped GeoJSON is
published as [`docs/bus-routes.geojson`](docs/bus-routes.geojson). Toggle it to audit route
continuity and inspect route names, IDs, shape IDs, source and service date independently of the
road-matching decision.

The demonstrator is not an adopted KRN, definitive SRN/MRN dataset, engineering design, safety
audit, legal finding, service plan, prioritisation exercise, or investment case. OS Open Roads is
generalised centreline data, and the bounded SRN/MRN policy must be reviewed before reuse.

Source acknowledgements: Contains OS data © Crown copyright and database right 2026.
The PDF uses a pinned [Wikimedia Maps/OSM basemap](examples/weca/evidence/pdf-basemap.json),
licensed as a static map image under CC BY-SA 4.0, with map data © OpenStreetMap contributors
under ODbL. The interactive review map uses live OpenStreetMap tiles when online.
The Area Definition SHA-binds a checked-in four-authority OSM boundary snapshot (© OpenStreetMap
contributors, ODbL). Every road is geometrically intersected with its authority boundary by the
snapshot builder and defensively intersected with the governed union again by the compiler.
Ordinary intersections retain the literal governed boundary endpoint. In the exceptional case
where GEOS floating-point overlay produces a fragment that is not `covered_by` its source polygon,
that source line alone is retried against a 0.000000001-degree inward buffer (about 0.1 mm here).

## Install and compile

Python 3.12+ and [uv](https://docs.astral.sh/uv/) are required.

```sh
uv sync --frozen
uv run krn --version
uv run krn compile tests/fixtures/synthetic/area.json --output build/synthetic-krn
```

The output directory always contains:

- `network.geojson`: every candidate KRN Section with its decision, reason and evidence fields;
- `bus-routes.geojson`: the separately clipped scheduled-bus shape overlay when bus-route
  evidence is present (bound to the snapshot by SHA-256, byte size and feature count);
- `provenance.json`: SHA-256-bound inputs, source attribution, counts and artifact fingerprint;
- `review-report.pdf`: deterministic single-page A1 landscape map with a SHA-256-verified local
  raster basemap, colour-coded vector road overlays and a legend;
- `review-map/index.html`: deterministic static interactive review map and downloads.

The WECA evidence snapshot records scheduled-bus evidence for service date **2026-08-12** from
the DfT BODS South West GTFS feed (`feed_version=20260812_024824`, 207,634,633 bytes,
SHA-256 `51122045f8d587d8fa565041d79d0867c38d6eb703e5b04a4633cc5282778df1`). The raw ZIP is
never copied into this repository. Matching uses a fixed local metre grid, STRtree candidate
lookup, and five evenly spaced road samples (including both endpoints): both endpoints and at
least 3/5 samples must fall within 40 m of one active route shape. Each confirmed route retains
one deterministic lexicographically first proving shape, with its route short name, route ID,
exact shape ID, sample distances and maximum sample distance; the snapshot records the tolerance,
sample count and coverage rule. Ambiguous or unmatched roads fail closed and explicitly report no
confirmed current scheduled bus service.

The Area Definition records expected SHA-256 values for `snapshot.json`, the boundary config and
the PDF basemap config. The boundary config binds the boundary GeoJSON bytes, exact authority
codes/names, source URL, licence and attribution. The basemap config records the PNG hash, bounds,
dimensions, projection, source URL, licence and attribution. Compilation stops if any governed bytes differ. It never fetches a
basemap at compile time, so repeated PDF compilation is deterministic and works offline.

## Reproduce the checked-in WECA site

The bootstrap command expects the SATN repository beside this repository and uses only its local,
pinned inputs. It does not import SATN code.

```sh
uv run python scripts/build_weca_snapshot.py \
  --open-roads ../banes-satn/data/governed/weca-os-open-roads-2026-04-07.geojson \
  --boundaries ../banes-satn/data/snapshots/weca-osm-current/boundary.geojson \
  --srn-policy examples/weca/source/weca-srn-policy.json \
  --bods-gtfs /path/to/itm_south_west_gtfs.zip \
  --service-date 2026-08-12 \
  --pdf-basemap-config examples/weca/evidence/pdf-basemap.json \
  --output examples/weca/evidence
uv run krn compile examples/weca/evidence/area.json --output docs
```

The checked-in basemap was acquired once from the Wikimedia Maps static-image endpoint with
[`scripts/acquire_pdf_basemap.py`](scripts/acquire_pdf_basemap.py). That acquisition path is
separate from compilation and refuses to overwrite an existing pinned asset. Its inspectable
metadata records the single request, exact source URL, capture time, Web Mercator bounds,
2996 x 2088 pixel size, byte size and SHA-256.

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
