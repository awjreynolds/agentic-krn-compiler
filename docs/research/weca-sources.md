# WECA scope and KRN evidence sources

## Recommendation

For the POC, define WECA as the union of **Bath and North East Somerset, Bristol, and South Gloucestershire**. Compile a pinned OS Open Roads snapshot inside that boundary: include every `A Road` link and every `B Road` link that has governed route-geometry evidence for a scheduled local bus service, while excluding `trunk_road = true`. Publish missing or ambiguous classifications, trunk flags, bus geometry, and map matches as evidence gaps rather than exclusions.

This is an experimental rule, not an adopted WECA KRN.

## 1. Geographic definition

- Use the three constituent-authority areas, identified by ONS codes `E06000022`, `E06000023`, and `E06000025`. The [West of England Combined Authority Order 2017](https://www.legislation.gov.uk/uksi/2017/126/pdfs/uksi_20170126_en.pdf) establishes the authority across Bath and North East Somerset, Bristol City, and South Gloucestershire; the [ONS unitary-authority list](https://www.ons.gov.uk/aboutus/transparencyandgovernance/freedomofinformationfoi/alistofunitaryauthoritiesinenglandwithageographicalmap) supplies those codes.
- Do not include North Somerset. The [2017 WECA KRN terms of reference](https://www.westofengland-ca.gov.uk/wp-content/uploads/2017/06/Item-13-ToR-for-Development-of-a-Bus-Strategy-and-Key-Route-Network.pdf) applies KRN funding to the Combined Authority administrative area; North Somerset belongs to the wider cross-boundary West of England geography, not that governed area.
- Obtain the polygons from an OGL-licensed ONS local-authority boundary release or [OS Boundary-Line](https://www.ordnancesurvey.co.uk/products/boundary-line), retain the three source features, and derive their union. Pin the product vintage rather than relying on a hand-drawn outline.

## 2. Reproducible evidence sources

### Road class and SRN exclusion

Use [OS Open Roads](https://www.ordnancesurvey.co.uk/products/os-open-roads), downloaded as GeoPackage from the [OS Data Hub](https://osdatahub.os.uk/downloads/open/OpenRoads). Its `road_link` layer provides `road_classification` and `trunk_road`; the official [RoadLink specification](https://docs.os.uk/os-downloads/products/transport-network-portfolio/os-open-roads/os-open-roads-technical-specification/feature-types/roadlink) defines the latter as membership of the trunk-road network, and the [classification code list](https://docs.os.uk/os-downloads/products/transport-network-portfolio/os-open-roads/os-open-roads-technical-specification/code-lists-and-enumerations/roadclassificationvalue) defines the exact values `A Road` and `B Road`. DfT guidance identifies the SRN as roads for which the Secretary of State is highway authority and says an SRN road is a trunk road, so `trunk_road = true` is the direct exclusion field ([DfT road-classification guidance](https://www.gov.uk/government/publications/guidance-on-road-classification-and-the-primary-route-network/guidance-on-road-classification-and-the-primary-route-network)). A second National Highways geometry source is unnecessary for this POC.

### Scheduled local bus routes

Use a pinned timetable snapshot from DfT's [Bus Open Data Service](https://www.gov.uk/guidance/find-and-use-bus-open-data). BODS is the statutory publication service for local bus timetables in England; operator data is published in TransXChange, and DfT also produces national and regional GTFS schedule downloads through its Integrated Transit Model ([BODS implementation guide](https://www.gov.uk/government/publications/bus-open-data-implementation-guide/bus-open-data-implementation-guide)). The [DfT dataset catalogue](https://findtransportdata.dft.gov.uk/dataset/bus-open-data---published-bus-timetables-1833b69a181) records daily update frequency and OGL licensing.

For road-coverage evidence, require a route path, not merely a pair of stops. Prefer TransXChange `RouteLink` `Track` geometry or an OS TOID mapping where supplied; the official [TransXChange linear example](https://www.transxchange.org.uk/schema/2.4/examples/linear/index.htm) explains those ordered polylines and mappings. The faster GTFS import may use active trips and `shapes.txt`, but the [GTFS reference](https://gtfs.org/documentation/schedule/reference/) makes shapes optional. If no usable path exists, record an evidence gap; stop proximity alone does not prove that a B-road section is traversed.

## 3. Fast implementation path

1. Download GeoPackage snapshots of Boundary-Line and OS Open Roads, plus a BODS regional GTFS snapshot covering WECA (or the national GTFS snapshot if no suitable regional download is available). Record each source URL, retrieval time, declared release/version, licence, byte size, and SHA-256 before transformation.
2. Union the three authority polygons; reproject all geometries to British National Grid; clip/split OS links at that boundary.
3. Retain links with `road_classification IN ('A Road', 'B Road')`; reject `trunk_road = true`; treat null/unknown values as gaps.
4. Set and publish one `service_date`. Resolve active GTFS trips using `calendar.txt` and `calendar_dates.txt`, then map-match their shapes deterministically to candidate B-road links. Keep the tolerance and tie-break rule in configuration. Accept only unambiguous matches; emit ambiguous or shape-less services for review. Use TransXChange Track/TOID evidence only as the targeted fallback.
5. Include all eligible A-road links and only bus-evidenced B-road links. Fingerprint both raw inputs and the compiled artefacts, and retain counts/reasons for included, excluded, and indeterminate links.

This avoids a second road conflation and a full TransXChange parser on the first pass without silently turning incomplete bus geometry into a negative result.

## 4. Publication limitations

- **Not adopted policy:** the 2017 paper commissioned criteria and an indicative network. The [2018 initial proposed KRN](https://westofengland-ca.moderngov.co.uk/documents/g129/Public%20reports%20pack%2030th-Nov-2018%2010.30%20West%20of%20England%20Combined%20Authority%20Committee.pdf) included the SRN, MRN, and other critical routes; it does not support this POC's SRN-excluding rule. Label the result an experimental demonstrator, not “the WECA KRN”.
- **Geometry and identity:** OS Open Roads is a generalised, approximate centreline product at about 1:25,000 scale, updated every six months, and its link IDs are not persistent across releases ([OS overview](https://www.ordnancesurvey.co.uk/documents/product-support/user-guide/os-open-roads-overview.pdf), [RoadLink specification](https://docs.os.uk/os-downloads/products/transport-network-portfolio/os-open-roads/os-open-roads-technical-specification/feature-types/roadlink)). A bus-shape overlay is therefore an inference with a disclosed tolerance, not survey-grade proof.
- **Bus completeness:** publication requirements exclude some section 19/22 community services, coaches, tours, and unregistered or voluntarily registered dedicated-school services ([DfT publisher guidance](https://www.gov.uk/guidance/publish-bus-open-data)). Operator submissions can also be missing, stale, or lack optional path geometry. Show those as coverage limitations and bind all claims to the published `service_date` and snapshot.
- **Licence and warranty:** Boundary-Line, OS Open Roads, and the DfT timetable catalogue are OGL data. Publish the required OS acknowledgement (`Contains OS data © Crown copyright and database right <year>`) and BODS/operator attribution. OGL data is supplied “as is”, without a guarantee of accuracy or continued supply ([OGL v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)).
