# Route 522 (Keynsham–Marksbury) evidence audit

**Retrieved:** 2026-08-12. BODS HTTP `Date: Wed, 12 Aug 2026 15:20:45 GMT`; Travelwest page checked 2026-08-12. **Service date tested:** `2026-08-12` (Wednesday). This is a bounded audit of the dated pipeline, not a claim that BODS covers every bus service.

## Finding

Route 522 is present in the official BODS South West GTFS and is active on the tested date. The primary concrete false negative is matcher tolerance, not source coverage or date filtering: the output marks the C-road **Eckweek Lane** as `not_evidenced`, although active 522 trips call at the official Eckweek Lane stops and their published shape follows the road. The five matcher samples are 29.15, 30.66, 32.22, 33.64 and **35.09 m** from the shape. The implementation requires both endpoints and at least 3/5 samples within **35 m**; the final endpoint misses by 0.09 m, so the road is rejected despite 4/5 hits. This is a threshold/geometry-quality edge, amplified by the local equirectangular projection and GTFS shape generalisation.

The same pipeline confirms other 522 corridor sections (for example B3116/Burnett Hill, B3115/Hayeswood Road, Timsbury Road and Charlton Road). This makes a missing-source or service-date explanation unlikely for Eckweek. A second, lower-confidence risk is that `_matched_road_ids()` matches whole un-clipped source lines before `authority_fragments()` clips them; a section partly outside the authority could fail endpoint tests even when its in-area fragment is served. No route-522 boundary-split B/C false negative was proven in this bounded run.

There is also an endpoint/full-section near miss close to Marksbury: unnamed C-road feature `0F3FDC2A-7745-4D05-8243-466BBF5ACF0E` has shape distances 4.2, 10.3, 22.2, 34.2 and 47.0 m (4/5 hits, endpoint miss). Because the source section is unnamed and no authoritative road identifier was available in this snapshot, this is a diagnostic candidate rather than traversal proof; it shows why section splitting and partial-overlap diagnostics matter.

## Source-to-output chain

1. **Official current service evidence.** WEST Journey Planner identifies “Service 522”, operator “First in Bristol Bath & the West”, with Bath–Bristol directions and Keynsham stops; its timetable describes the route via Paulton, Midsomer Norton and Radstock ([route/timetable](https://journeyplanner.travelwest.info/service/40-522-_-y10-%25/direction/outbound/timetable)). The page supports dated timetable selection, but its public map is presentation evidence, not a road centreline.
2. **Pinned BODS artifact.** Downloaded `https://data.bus-data.dft.gov.uk/timetable/download/gtfs-file/south_west/` as `/tmp/krn-route-522/south_west_gtfs.zip`; `207,634,633` bytes; SHA-256 `51122045f8d587d8fa565041d79d0867c38d6eb703e5b04a4633cc5282778df1`; `unzip -t` passed. `feed_info.txt`: publisher BODS, feed version `20260812_024824`, feed start `20260812`, end `20270802`.
3. **Route/trips/shapes.** `routes.txt`: `route_id=120829`, `agency_id=OP736`, `route_short_name=522`, `route_type=3`. On 2026-08-12, `service_id=105` yields 29 active trips: 14 Bath-bound and 15 Bristol-bound. Shape IDs are `67e61d0c-f723-412e-b53d-269b2d7a5644` (13 trips), `23e3e168-8fae-46c7-b73d-06b636b7ace8` (10), `023506b1-be13-43c8-b3a2-acdd0fdbd98d` (4), `74354006-41bd-4daf-bf29-af3d7e659402` (1), and `f97c93a8-6c22-464a-858d-b099c1cd6e7c` (1). Every active 522 trip has a shape.
4. **Stop/path corroboration.** Example active trip `VJ0616e10f4ec024cee1c233b2089743b1ca162256` (service `105`, shape `23e3e168-8fae-46c7-b73d-06b636b7ace8`, Bristol-bound) records Marksbury Church (NaPTAN `0180BAC31008`, 51.35917, -2.48057), Burnett Village (`0180BAC30733`), Hurn Lane (`0180BAC30737`) and Keynsham Church (`0180BAC30698`). The Eckweek Lane road segment is `9E7E8E28-BB6F-4A30-ACC7-5950404336A5` (coordinates 51.32005, -2.41880 to 51.32006, -2.41869); the published 522 shapes have nearby points around sequence 840 at (-2.41916, 51.32019). Stops alone are not used as traversal proof; the shape is.
5. **Matcher/output.** [`scripts/build_weca_snapshot.py`](../../scripts/build_weca_snapshot.py) loads active `route_type=3` shapes, projects WGS84 to a local metre grid, and accepts a road only when both endpoints and ≥3/5 quarter samples are ≤35 m. [`docs/network.geojson`](../../docs/network.geojson) output for Eckweek Lane (`id=9E7E8E28-BB6F-4A30-ACC7-5950404336A5`) says `road_classification=C Road`, `service_date=2026-08-12`, `bus_service_status=not_evidenced`, `decision=excluded`; this is the observed false negative.

## Root-cause assessment

| Candidate | Verdict | Evidence |
|---|---|---|
| Source coverage | Not causal for 522/Eckweek | Official BODS has route 120829, 29 active trips, and five referenced shape IDs; all are present in `shapes.txt`. |
| Service-date filtering | Not causal | `service_id=105` is active on 2026-08-12; trips include Eckweek and both directions. |
| Route geometry quality | Contributing | Shape-to-road distance at the last sample is 35.09 m; shape is dense but not guaranteed to equal an OS centreline. |
| Matcher threshold | **Primary cause** | 35 m endpoint requirement rejects a 4/5-hit road solely because one endpoint is 0.09 m over tolerance. |
| Road classification/clipping | Not proven for this case; audit risk | Matcher runs on un-clipped source geometries, then output clips. Add a regression test for boundary-crossing B/C lines. |

## WECA/Travelwest update and feedback facilities

WEST says operators send stops, routes and timetables to each local authority; local teams manually sort and quality-check them, upload to Traveline Southwest/SWPTI, and WEST receives a developer-friendly source ([Journey Planner FAQ](https://travelwest.info/help-centre/journey-planner-faqs/), especially “Where does the Journey Planner data come from?”). WEST’s registration authority page states that WEBRA covers services wholly within Bath & North East Somerset, Bristol, North Somerset and South Gloucestershire, requires a TransXChange XML with all stops plus map, timetable and route description, and lists active registrations/data and application notices ([registrations](https://travelwest.info/bus/registrations/)). Changes are generally twice yearly: 2026 effective dates are 5 April and 30 August, with 70-day local consultation and 42-day WEBRA deadlines. The route page offers a “Get travel updates for this service” email subscription and the help centre asks users to report odd planner results; these are feedback/alert channels, not immutable geometry exports.

## Remediation and audit design

- Keep BODS bytes, feed version, service date, route/trip/shape IDs and hash in the evidence record (already pinned above).
- Match clipped authority fragments, not only whole source links; record candidate distances, coverage, endpoint status and reason for rejection.
- Replace a single hard 35 m endpoint gate with a declared tolerance band (for example 35/40 m sensitivity) and an `indeterminate/near_miss` diagnostic. Do not silently promote near misses to confirmed KRN service.
- Add a route-522 regression fixture asserting Eckweek Lane’s active shape evidence and preserving the current fail-closed result until policy approves a tolerance change. Compare exact projected CRS/OS centreline geometry before changing the threshold.
- Use Travelwest/SWPTI or WEBRA registration data as an independent dated comparator when an export/API and licence are obtained; do not treat the journey-planner map or stops as traversal evidence.

## Reproduction commands

```sh
curl -L --fail --max-time 240 -A 'Mozilla/5.0' \
  -D /tmp/krn-route-522/south-west.headers \
  -o /tmp/krn-route-522/south_west_gtfs.zip \
  https://data.bus-data.dft.gov.uk/timetable/download/gtfs-file/south_west/
shasum -a 256 /tmp/krn-route-522/south_west_gtfs.zip
unzip -t /tmp/krn-route-522/south_west_gtfs.zip
```

GTFS field semantics are defined by the [official GTFS Schedule Reference](https://gtfs.org/documentation/schedule/reference/); BODS publication scope and caveats are documented by [DfT](https://www.gov.uk/guidance/find-and-use-bus-open-data).
