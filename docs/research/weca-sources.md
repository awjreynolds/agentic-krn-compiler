# WECA scope and KRN evidence sources

## Recommendation

For this POC, define the West of England Demonstrator Area as the governed union of Bath and North
East Somerset, Bristol, North Somerset, and South Gloucestershire. Inside that hard spatial limit,
include every non-SRN A-road, B-road and C-road section. OS Open Roads
`Classified Unnumbered` is the available C-road proxy. `Unclassified`, `Not Classified`, and
unknown road classes are not silently promoted into the KRN. Bus-route evidence is not part of
this rule.

This is an experimental, reviewable compilation—not an adopted WECA KRN.

## 1. Geographic definition

- Use the four local-authority areas identified by ONS codes `E06000022`, `E06000023`, `E06000024`,
  and `E06000025`. This demonstrator intentionally uses the wider cross-boundary West of England
  geography, including North Somerset; it is not claiming that all four are constituent members of
  the combined authority created by the [West of England Combined Authority Order
  2017](https://www.legislation.gov.uk/uksi/2017/126/pdfs/uksi_20170126_en.pdf).
- Use the pinned OSM Polygon/MultiPolygon features, preserve their byte size and SHA-256, and retain
  © OpenStreetMap contributors / ODbL attribution rather than relying on a hand-drawn viewport.
- Treat their union as the hard spatial limit for every emitted KRN Section.

## 2. Road classification and C-road proxy

The pinned [OS Open Roads](https://www.ordnancesurvey.co.uk/products/os-open-roads) extract supplies
the centreline geometry, road classification, and road number. The compiler admits `A Road`,
`B Road`, and `Classified Unnumbered`; the last value is normalised to the `C Road` network tier.
This is an explicitly disclosed proxy because nationally unnumbered local C-road designations are
not published as a single authoritative national open dataset. `Unclassified` is a different class
and stays out.

Bus-route presence does not affect A/B/C eligibility in this POC. The former OSM bus relation and
40-metre road-match experiment is not used by the current builder or compiler.

## 3. Governed SRN exclusion

The checked-in [`weca-srn-policy.json`](../../examples/weca/source/weca-srn-policy.json) is the
inspectable policy input for the bounded demo. It excludes:

- every OS Open Roads `Motorway` feature; and
- road-number features A36 and A46.

The [National Highways M4 to Dorset Coast strategic
study](https://nationalhighways.co.uk/media/qvqj0eda/m4-to-dorset-coast-strategic-study-v3.pdf)
identifies A36/A46 as the existing SRN corridor. The same passage distinguishes parts of A37 as
MRN, which is why A37 must not be excluded merely because OpenStreetMap applies
`highway=trunk`. The [National Highways roads-we-manage
page](https://nationalhighways.co.uk/roads-and-travel/road-projects/roads-we-manage/) supplies the
wider authoritative network context.

OSM road tags are not SRN authority and are no longer an input to the snapshot builder. The policy
is deliberately bounded and reviewable; it is not a substitute for a definitive national SRN
geometry dataset.

## 4. MRN display tier

Included roads are persisted in `network.geojson` with one of four `network_tier` values: `mrn`,
`a-road`, `b-road`, or `c-road`. MRN has precedence over A-road display, followed by A, B, and C.

The official study says only *parts* of A37 are MRN. Pending governed section-level MRN geometry,
the policy labels every in-area A37 section as a **provisional road-number proxy** for the MRN map
tier. This intentionally broad approximation is carried in snapshot method, feature evidence,
provenance, map labels, and the Area Definition disclaimer. It must not be presented as an
authoritative claim that every A37 section is MRN.

## 5. Reproducibility and limitations

1. Pin and fingerprint OS Open Roads, the four authority boundaries, and the checked-in policy.
2. Intersect A, B, Classified Unnumbered, and Motorway features with each authority polygon, split
   cross-authority sections, deduplicate shared-boundary fragments, and omit unclassified categories.
3. Mark Motorway/A36/A46 sections as SRN and all other retained sections as non-SRN.
4. Compile through `krn compile <area-definition>` and publish deterministic GeoJSON, provenance,
   and review-map artifacts.

The result is not adopted policy, a definitive SRN/MRN dataset, engineering design, legal finding,
or investment case. OS Open Roads is generalised centreline data and its link identifiers are not
persistent across every release. The exceptional 0.000000001-degree inward retry for floating-point
overlay fragments and the road-number-wide A37 MRN proxy are disclosed POC approximations.
Preserve the OS acknowledgement: “Contains OS data © Crown copyright and database right 2026.”
