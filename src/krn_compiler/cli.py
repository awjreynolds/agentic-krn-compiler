"""Command-line interface for the KRN compiler."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
from pathlib import Path
from typing import Any

from krn_compiler import __version__


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def _geojson_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, separators=(",", ":"), sort_keys=True, ensure_ascii=False) + "\n"
    ).encode()


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _decision(properties: dict[str, Any]) -> tuple[str, str]:
    strategic_road_network = properties.get("strategic_road_network", properties.get("trunk_road"))
    if strategic_road_network is True:
        return "excluded", "strategic-road-network"
    classification = properties.get("road_classification")
    if classification is None:
        return "evidence_gap", "road-classification-unknown"
    if strategic_road_network is None:
        return "evidence_gap", "strategic-road-network-status-unknown"
    if classification == "A Road":
        return "included", "eligible-a-road"
    if classification == "B Road":
        return "included", "eligible-b-road"
    if classification in {"C Road", "Classified Unnumbered"}:
        return "included", "eligible-c-road"
    if classification == "Unclassified":
        return "excluded", "unclassified-road-out-of-scope"
    return "excluded", "road-class-out-of-scope"


def _network_tier(properties: dict[str, Any], decision: str) -> str | None:
    if decision != "included":
        return None
    if properties.get("major_road_network") is True:
        return "mrn"
    return {
        "A Road": "a-road",
        "B Road": "b-road",
        "C Road": "c-road",
        "Classified Unnumbered": "c-road",
    }.get(properties.get("road_classification"))


def _review_map_html(
    area: dict[str, Any], snapshot: dict[str, Any], network: dict[str, Any]
) -> str:
    counts = {"included": 0, "excluded": 0, "evidence_gap": 0}
    for feature in network["features"]:
        counts[feature["properties"]["decision"]] += 1
    sources = "".join(
        f"<li><strong>{html.escape(source['title'])}</strong> — "
        f"{html.escape(source.get('licence', 'licence not stated'))}; "
        f'<a href="{html.escape(source["url"], quote=True)}">source</a> '
        f"({source['byte_size']} bytes). {html.escape(source['attribution'])}</li>"
        for source in snapshot["sources"]
    )
    layer_definitions = [
        {
            "key": "mrn",
            "label": "Major Road Network (provisional A37 proxy)",
            "decision": "included",
            "network_tier": "mrn",
            "reason": None,
            "exclude_reason": None,
            "colour": "#005A9C",
            "default_visible": True,
        },
        {
            "key": "a-road",
            "label": "Other A roads",
            "decision": "included",
            "network_tier": "a-road",
            "reason": None,
            "exclude_reason": None,
            "colour": "#007A5E",
            "default_visible": True,
        },
        {
            "key": "b-road",
            "label": "B roads",
            "decision": "included",
            "network_tier": "b-road",
            "reason": None,
            "exclude_reason": None,
            "colour": "#9A6700",
            "default_visible": True,
        },
        {
            "key": "c-road",
            "label": "C roads (Classified Unnumbered proxy)",
            "decision": "included",
            "network_tier": "c-road",
            "reason": None,
            "exclude_reason": None,
            "colour": "#A23B72",
            "default_visible": True,
        },
        {
            "key": "srn",
            "label": "SRN — Excluded from KRN",
            "decision": "excluded",
            "network_tier": None,
            "reason": "strategic-road-network",
            "exclude_reason": None,
            "colour": "#C4451C",
            "default_visible": True,
        },
        {
            "key": "other-excluded",
            "label": "Other exclusions (review)",
            "decision": "excluded",
            "network_tier": None,
            "reason": None,
            "exclude_reason": "strategic-road-network",
            "colour": "#5C6370",
            "default_visible": False,
        },
        {
            "key": "evidence-gap",
            "label": "Evidence Gaps (review)",
            "decision": "evidence_gap",
            "network_tier": None,
            "reason": None,
            "exclude_reason": None,
            "colour": "#7A5C00",
            "default_visible": False,
        },
    ]
    layer_data = json.dumps(layer_definitions, separators=(",", ":"), ensure_ascii=False).replace(
        "</", "<\\/"
    )
    legend = "".join(
        f'<p><span style="background:{definition["colour"]}"></span>'
        f"{html.escape(definition['label'])}"
        f"{'' if definition['default_visible'] else ' — optional review layer'}</p>"
        for definition in layer_definitions
    )
    data = json.dumps(network, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    title = html.escape(area["name"])
    disclaimer = html.escape(area["disclaimer"])
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title} — Reviewable KRN</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
        integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="">
  <style>
    :root {{ color-scheme: light; font: 16px/1.5 system-ui, sans-serif; color: #172133; }}
    * {{ box-sizing: border-box; }} html, body {{ height: 100%; }}
    body {{ margin: 0; background: #f4f6f8; display: grid; grid-template-rows: auto minmax(0, 1fr) auto; overflow: hidden; }}
    header {{ padding: 1rem 1.5rem; background: #172133; color: white; }}
    header h1 {{ margin: 0 0 .25rem; font-size: clamp(1.35rem, 3vw, 2rem); }}
    header p {{ margin: 0; max-width: 75rem; }}
    main {{ display: grid; grid-template-columns: minmax(19rem, 25rem) 1fr; min-height: 0; }}
    aside {{ min-height: 0; padding: 1rem 1.25rem; overflow: auto; background: white; border-right: 1px solid #ccd3dc; }}
    #map {{ min-height: 0; height: 100%; }} h2 {{ font-size: 1.05rem; margin: 1.25rem 0 .4rem; }}
    .counts {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: .45rem; }}
    .count {{ padding: .6rem .3rem; border-radius: .4rem; text-align: center; font-weight: 700; }}
    .included {{ background: #d6f5df; color: #12612c; }} .excluded {{ background: #e7eaee; color: #454d58; }}
    .evidence-gap {{ background: #fff0c2; color: #705100; }}
    .legend span {{ display: inline-block; width: 1rem; height: .4rem; margin-right: .4rem; vertical-align: middle; border: 1px solid #172133; }}
    .legend p {{ margin: .35rem 0; }}
    .leaflet-control-layers {{ max-width: min(20rem, calc(100vw - 4rem)); max-height: min(28rem, calc(100vh - 8rem)); overflow: auto; }}
    ul {{ padding-left: 1.2rem; }} .downloads a {{ margin-right: .8rem; }}
    .disclaimer {{ padding: .7rem; border-left: .3rem solid #d29a00; background: #fff8df; }}
    footer {{ padding: .8rem 1.5rem; color: #4a5565; }}
    @media (max-width: 760px) {{
      html, body {{ height: auto; }} body {{ display: block; overflow: auto; }}
      main {{ grid-template-columns: 1fr; }} aside {{ overflow: visible; }} #map {{ min-height: 58vh; height: 58vh; }}
      .leaflet-control-layers {{ max-height: 42vh; font-size: .9rem; }}
    }}
  </style>
</head>
<body>
  <header><h1>{title}: Reviewable KRN</h1><p>Inspectable compilation of road-classification and governed SRN evidence.</p></header>
  <main>
    <aside>
      <div class="counts" aria-label="Compilation result counts">
        <div class="count included">{counts["included"]} included</div>
        <div class="count excluded">{counts["excluded"]} excluded</div>
        <div class="count evidence-gap">{counts["evidence_gap"]} evidence gap</div>
      </div>
      <h2>How the rule works</h2>
      <p>Non-SRN A, B and C roads are included. OS Open Roads
      <strong>Classified Unnumbered</strong> is used as the available C-road proxy.
      Unclassified roads are excluded. Bus-route evidence is not required. Roads identified by
      governed SRN evidence are excluded. Unknown classification or SRN status is an Evidence Gap.</p>
      <h2>Map layers</h2><div class="legend">{legend}</div>
      <h2>Downloads</h2>
      <p class="downloads"><a href="../network.geojson" download>GeoJSON</a>
      <a href="../provenance.json" download>Provenance</a></p>
      <h2>Evidence sources</h2><ul>{sources}</ul>
      <h2>Important limitation</h2><p class="disclaimer">{disclaimer}</p>
    </aside>
    <div id="map" aria-label="Interactive map of compilation results"></div>
  </main>
  <footer>Generated deterministically by agentic-krn-compiler {__version__}.</footer>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
          integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
  <script id="network-data" type="application/json">{data}</script>
  <script id="layer-definitions" type="application/json">{layer_data}</script>
  <script>
    const data = JSON.parse(document.getElementById('network-data').textContent);
    const layerDefinitions = JSON.parse(document.getElementById('layer-definitions').textContent);
    const map = L.map('map');
    L.tileLayer('https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
      maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'
    }}).addTo(map);
    const matches = (feature, definition) =>
      feature.properties.decision === definition.decision &&
      (definition.network_tier === null || feature.properties.network_tier === definition.network_tier) &&
      (definition.reason === null || feature.properties.reason === definition.reason) &&
      (definition.exclude_reason === null || feature.properties.reason !== definition.exclude_reason);
    const tierLabels = {{mrn:'Major Road Network', 'a-road':'Other A road',
                        'b-road':'B road', 'c-road':'C road'}};
    const overlays = {{}};
    for (const definition of layerDefinitions) {{
      const layer = L.geoJSON(data, {{
        filter: feature => matches(feature, definition),
        style: {{color: definition.colour, weight: definition.decision === 'included' ? 5 : 4,
                opacity: definition.key === 'other-excluded' ? .7 : .95,
                dashArray: definition.key === 'evidence-gap' ? '7 5' : null}},
        onEachFeature: (feature, featureLayer) => {{
          const properties = feature.properties;
          const status = properties.decision === 'included' ? 'Included in KRN' :
            properties.reason === 'strategic-road-network' ?
              'Excluded from KRN — Strategic Road Network' :
              properties.decision === 'evidence_gap' ? 'Evidence Gap' : 'Excluded from KRN';
          featureLayer.bindPopup(`<strong>${{properties.name || feature.id}}</strong><br>` +
            `${{feature.id}}<br>${{status}}<br>Network tier: ` +
            `${{tierLabels[properties.network_tier] || 'not in KRN'}}<br>Reason: ${{properties.reason}}`);
        }}
      }});
      overlays[definition.label] = layer;
      if (definition.default_visible) layer.addTo(map);
    }}
    L.control.layers(null, overlays, {{collapsed: true, position: 'topright'}}).addTo(map);
    const bounds = L.geoJSON(data).getBounds();
    if (bounds.isValid()) map.fitBounds(bounds.pad(.08)); else map.setView([51.45,-2.6], 10);
  </script>
</body>
</html>
"""


def _compile(area_path: Path, output: Path) -> None:
    area_bytes = area_path.read_bytes()
    area = json.loads(area_bytes)
    snapshot_path = area_path.parent / area["evidence_snapshot"]["path"]
    snapshot_bytes = snapshot_path.read_bytes()
    actual_snapshot_sha = _sha256(snapshot_bytes)
    expected_snapshot_sha = area["evidence_snapshot"]["sha256"]
    if actual_snapshot_sha != expected_snapshot_sha:
        raise ValueError(
            f"Evidence Snapshot SHA-256 mismatch: expected {expected_snapshot_sha}, "
            f"observed {actual_snapshot_sha}"
        )
    snapshot = json.loads(snapshot_bytes)
    features = []
    for source_feature in snapshot["road_sections"]["features"]:
        feature = {
            "type": "Feature",
            "id": source_feature["id"],
            "properties": dict(source_feature["properties"]),
            "geometry": source_feature["geometry"],
        }
        decision, reason = _decision(feature["properties"])
        feature["properties"]["decision"] = decision
        feature["properties"]["reason"] = reason
        feature["properties"]["network_tier"] = _network_tier(feature["properties"], decision)
        features.append(feature)
    network = {
        "type": "FeatureCollection",
        "name": "Reviewable KRN",
        "features": features,
    }
    output.mkdir(parents=True, exist_ok=True)
    review_map = output / "review-map"
    review_map.mkdir(exist_ok=True)
    network_bytes = _geojson_bytes(network)
    (output / "network.geojson").write_bytes(network_bytes)
    index = _review_map_html(area, snapshot, network)
    (review_map / "index.html").write_text(index)
    provenance = {
        "schema_version": 1,
        "compiler": {"name": "agentic-krn-compiler", "version": __version__},
        "area": {
            "id": area["area_id"],
            "name": area["name"],
            "authorities": area["authorities"],
        },
        "evidence": {
            "captured_at": snapshot["captured_at"],
            "evidence_date": snapshot.get("evidence_date", snapshot.get("service_date")),
            "sources": snapshot["sources"],
            "method": snapshot.get("method"),
        },
        "inputs": {
            "area_definition_sha256": _sha256(area_bytes),
            "evidence_snapshot_sha256": actual_snapshot_sha,
            "evidence_snapshot_id": snapshot["snapshot_id"],
        },
        "result_counts": {
            "total": len(features),
            "included": sum(f["properties"]["decision"] == "included" for f in features),
            "excluded": sum(f["properties"]["decision"] == "excluded" for f in features),
            "evidence_gap": sum(f["properties"]["decision"] == "evidence_gap" for f in features),
        },
        "artifacts": {"network.geojson": _sha256(network_bytes)},
    }
    (output / "provenance.json").write_bytes(_json_bytes(provenance))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="krn")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    compile_parser = commands.add_parser("compile", help="compile a Reviewable KRN")
    compile_parser.add_argument("area_definition", type=Path)
    compile_parser.add_argument("--output", type=Path, default=Path("reviewable-krn"))
    return parser


def main() -> None:
    args = _parser().parse_args()
    try:
        if args.command == "compile":
            _compile(args.area_definition, args.output)
    except (OSError, KeyError, ValueError, json.JSONDecodeError) as error:
        raise SystemExit(f"krn: error: {error}") from error


if __name__ == "__main__":
    main()
