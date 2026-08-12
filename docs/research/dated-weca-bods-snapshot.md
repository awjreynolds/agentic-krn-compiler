# Dated West of England BODS snapshot: route-path coverage

**Acquisition/retrieval:** 2026-08-12, 08:58:51 UTC (HTTP response date). **Service Date:** 2026-08-12. This is a bounded measurement of the official BODS regional GTFS feed, not a claim of complete bus-service absence or presence outside published BODS scope.

## Result

The official BODS regional endpoint
[`https://data.bus-data.dft.gov.uk/timetable/download/gtfs-file/south_west/`](https://data.bus-data.dft.gov.uk/timetable/download/gtfs-file/south_west/)
was publicly downloadable without an API key in this run. It returned `application/zip`, filename `itm_south_west_gtfs.zip`, and 207,634,633 bytes. The immutable acquisition hash is:

```text
SHA-256  51122045f8d587d8fa565041d79d0867c38d6eb703e5b04a4633cc5282778df1
```

The ZIP passed `unzip -t` with no errors. It contains nine GTFS Schedule files (`agency.txt`, `stops.txt`, `routes.txt`, `calendar.txt`, `calendar_dates.txt`, `trips.txt`, `shapes.txt`, `feed_info.txt`, `stop_times.txt`); no GTFS-RT or AVL positions are included. ZIP member timestamps were 2026-08-12 03:04 (service-side packaging time). `feed_info.txt` identifies publisher BODS, URL `https://www.bus-data.dft.gov.uk/`, version `20260812_024824`, feed start `20260812`, and feed end `20270802`.

For the four-authority boundary snapshot already checked into this worktree (Bath and North East Somerset, Bristol, North Somerset, South Gloucestershire), the bounded inspection found:

| Measure | Result | Method/qualification |
|---|---:|---|
| Stops inside four polygons | 4,457 | Point-in-polygon against `examples/weca/evidence/boundary.geojson`; simplified 1-in-20 boundary vertices for this measurement, so treat as acquisition-spike counts pending exact production geometry. Counts: Bristol 1,251; North Somerset 916; B&NES 1,045; South Gloucestershire 1,245. |
| Active service IDs on 2026-08-12 | 172 | `calendar.txt` Wednesday rule/date range plus `calendar_dates.txt` exceptions. |
| Active in-area local-bus trips | 7,011 | Trips whose route has `route_type=3` and at least one in-boundary stop. |
| Active bus routes / agencies | 161 / 14 | Route and agency IDs joined from `routes.txt`/`agency.txt`. |
| Active trips with `shape_id` | 6,987 (99.658%) | 24 active trips had no shape ID. |
| Distinct active shape IDs | 537 | All 537 had rows in `shapes.txt`; no referenced active shape ID was missing. |
| Shape rows for active shape IDs | 807,442 | Ordered latitude/longitude shape points; this is path geometry availability, not OS road traversal proof. |

The 14 active operators include First Bristol, Bath & the West (`OP736`), Stagecoach West (`OP735`), Stagecoach South West (`OP730`), Faresaver (`OP743`), FromeBus (`OP746`), ABUS (`OP744`), Libra Travel (`OP754`), Eurocoaches (`OP822`), Coachstyle (`OP812`), CT Coaches (`OP742`), Newport Bus (`NWPT`), Stagecoach South Wales (`OP17`) and The Big Lemon (`OP9406`). This list is feed coverage only; it is not an independent registration/completeness audit.

## Exact commands and artefacts

The acquisition was performed in `/tmp/krn-dated-bus-research`:

```sh
curl -L --fail --max-time 180 -A 'Mozilla/5.0' \
  -D south-west.headers \
  -o south_west_gtfs.zip \
  https://data.bus-data.dft.gov.uk/timetable/download/gtfs-file/south_west/
wc -c south_west_gtfs.zip
sha256sum south_west_gtfs.zip
unzip -t south_west_gtfs.zip
unzip -l south_west_gtfs.zip
```

Inspection joined GTFS `calendar`/`calendar_dates` to `trips`, filtered `routes.route_type=3`, and required an in-boundary `stop_times.stop_id`. Shape coverage counted active trip `shape_id` values and matching `shapes.txt` rows. No source bytes are committed in this repository; only the hash, endpoint, retrieval timestamp and measured results are recorded here.

## What this proves—and what it does not

GTFS defines `trips.txt` as trips for routes, `stop_times.txt` as scheduled arrival/departure times, `calendar.txt`/`calendar_dates.txt` as service dates, and `shapes.txt` as optional rules for mapping vehicle travel paths. Therefore the 99.658% figure is **scheduled record + shape-file availability**, not traversal-grade road evidence. [GTFS Schedule Reference](https://gtfs.org/documentation/schedule/reference/)

For the compiler’s agreed rule, a shape must still be deterministically map-matched to the clipped OS Open Roads section. Shape points can be generalised, stale, malformed, off-road, or use a different path than the classified road centreline. A nearby stop, an AVL point, a route number, or a shape-less trip does not prove traversal. A missing shape is `Evidence Gap`, not “no service”. Demand-responsive/flexible journeys and live AVL observations remain out of the fixed-route scheduled traversal state. [GTFS shapes field](https://gtfs.org/documentation/schedule/reference/#shapestxt) [BODS user guidance](https://www.gov.uk/guidance/find-and-use-bus-open-data)

The feed includes ferries and other non-bus routes in `routes.txt`; the measurement deliberately restricted to GTFS `route_type=3` local bus trips. The endpoint is a South West regional feed, not a four-authority extract; the spatial filter was applied locally against the governed four-authority polygons. Cross-boundary services are retained when they have an in-area stop, so the result is suitable for candidate discovery but must be clipped/matched spatially before section inclusion.

## Licensing, freshness and coverage limits

The BODS feed identifies its publisher and official URL in `feed_info.txt`. DfT’s catalogue describes all-timetable downloads as England-wide, daily-updated, XML (TransXChange) and GTFS, under the UK Open Government Licence. DfT guidance requires consumer attribution and says it cannot warrant accuracy or quality. Publication exclusions include Section 19/22 community operators, coaches, tours, and unregistered or voluntarily registered dedicated-school services. Consequently, this snapshot’s “no active trip/no shape” result is not evidence that no public bus service exists. [DfT timetable catalogue](https://findtransportdata.dft.gov.uk/dataset/bus-open-data---download-all-timetable-data--18335fb19c4) [DfT implementation guide](https://www.gov.uk/government/publications/bus-open-data-implementation-guide/bus-open-data-implementation-guide) [Publish bus open data](https://www.gov.uk/guidance/publish-bus-open-data)

The declared Service Date is 2026-08-12 and the feed version is `20260812_024824`; future dates in the feed run to 2027-08-02. Reproducible evidence must bind both the service date and downloaded bytes. Do not mix this snapshot with a later daily refresh or with a different regional/national feed without recording a new snapshot identity.

## Access blocker and endpoint discovery

The BODS HTML landing/download pages returned CloudFront HTTP 403 in this environment, but the direct regional ZIP endpoint succeeded. A direct probe of the plausible `west_of_england` key returned HTTP 200 with a JSON body `{"errors":["Invalid region name"]}` despite `application/zip`; the valid endpoint was `south_west`. This is why the note records the exact working URL rather than inferring a WECA-named feed. The national `.../gtfs-file/all/` endpoint also returned HTTP 200 but was too large for this bounded spike (the transfer exceeded 236 MB before timeout); it was not used for measurements.

## Follow-up for path-to-road evidence

1. Retain this BODS ZIP hash and `feed_info` as an immutable `Evidence Snapshot`.
2. Use exact (non-simplified) authority geometry in production, then map-match active `shapes.txt` polylines to clipped OS Open Roads links with an explicit tolerance and deterministic tie-break.
3. Store per-link evidence: feed hash/version, Service Date, agency/NOC, route/trip/shape IDs, shape-point count, match distance/coverage and ambiguity reason.
4. Keep `Scheduled Bus Traversal = confirmed` separate from road classification/MRN/SRN policy. Only an unambiguous matched shape can qualify a non-SRN B/C/Unclassified candidate under the agreed rule; `no shape`, failed match and source exclusions are explicit evidence gaps.
5. Compare Travelwest/SWPTI or Traveline TNDS only after obtaining an official dated export/API sample and its access/licence terms; no such secondary regional payload was required for this measurement. Travelwest’s official page confirms the four-authority registration remit and TransXChange/map/timetable submission process. [Travelwest registrations](https://travelwest.info/bus/registrations/)

## Primary sources

- [Official BODS South West GTFS endpoint](https://data.bus-data.dft.gov.uk/timetable/download/gtfs-file/south_west/)
- [DfT: Find and use bus open data](https://www.gov.uk/guidance/find-and-use-bus-open-data)
- [DfT: Publish bus open data](https://www.gov.uk/guidance/publish-bus-open-data)
- [DfT: Bus Open Data implementation guide](https://www.gov.uk/government/publications/bus-open-data-implementation-guide/bus-open-data-implementation-guide)
- [DfT timetable download catalogue](https://findtransportdata.dft.gov.uk/dataset/bus-open-data---download-all-timetable-data--18335fb19c4)
- [GTFS Schedule Reference](https://gtfs.org/documentation/schedule/reference/)
- [Travelwest bus registration authority](https://travelwest.info/bus/registrations/)
