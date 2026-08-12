#!/usr/bin/env python3
"""Build the disclosed WECA demonstrator snapshot from pinned local source files."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from shapely.geometry import LineString, MultiLineString, mapping, shape
from shapely.geometry.base import BaseGeometry

AUTHORITY_CODES = {
    "Bath and North East Somerset": "E06000022",
    "Bristol": "E06000023",
    "North Somerset": "E06000024",
    "South Gloucestershire": "E06000025",
}


def load(path: Path) -> Any:
    return json.loads(path.read_text())


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def line_fragments(geometry: BaseGeometry) -> list[LineString]:
    if geometry.is_empty:
        return []
    if isinstance(geometry, LineString):
        return [geometry] if geometry.length > 0 else []
    if isinstance(geometry, MultiLineString) or geometry.geom_type == "GeometryCollection":
        return [fragment for child in geometry.geoms for fragment in line_fragments(child)]
    return []


def authority_fragments(
    geometry: dict[str, Any], boundaries: list[tuple[str, str, BaseGeometry, BaseGeometry]]
) -> list[tuple[str, str, LineString]]:
    road = shape(geometry)
    if road.geom_type not in {"LineString", "MultiLineString"}:
        return []
    observed: set[bytes] = set()
    fragments = []
    for code, name, boundary, inner_boundary in boundaries:
        clipped = road.intersection(boundary)
        boundary_fragments = line_fragments(clipped)
        if any(not fragment.covered_by(boundary) for fragment in boundary_fragments):
            clipped = road.intersection(inner_boundary)
            boundary_fragments = line_fragments(clipped)
        for fragment in boundary_fragments:
            canonical = fragment.normalize().wkb
            if canonical in observed:
                continue
            observed.add(canonical)
            fragments.append((code, name, fragment))
    fragments.sort(key=lambda item: (item[0], tuple(tuple(point) for point in item[2].coords)))
    return fragments


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--open-roads", type=Path, required=True)
    parser.add_argument("--boundaries", type=Path, required=True)
    parser.add_argument("--srn-policy", type=Path, required=True)
    parser.add_argument("--pdf-basemap-config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    boundary_features = [
        feature
        for feature in load(args.boundaries)["features"]
        if feature["properties"]["name"] in AUTHORITY_CODES
    ]
    if {feature["properties"]["name"] for feature in boundary_features} != set(AUTHORITY_CODES):
        raise ValueError("boundary source does not contain exactly the four governed authorities")
    boundaries = [
        (
            AUTHORITY_CODES[feature["properties"]["name"]],
            feature["properties"]["name"],
            shape(feature["geometry"]),
            shape(feature["geometry"]).buffer(-1e-9),
        )
        for feature in boundary_features
    ]
    policy = load(args.srn_policy)
    excluded_classifications = set(policy["rules"]["exclude_road_classifications"])
    excluded_road_numbers = set(policy["rules"]["exclude_road_numbers"])
    mrn_proxy_road_numbers = set(policy["rules"]["provisional_mrn_proxy_road_numbers"])
    features = []
    for source in load(args.open_roads)["features"]:
        properties = source["properties"]
        classification = properties.get("road_classification")
        if classification not in {"A Road", "B Road", "Classified Unnumbered", "Motorway"}:
            continue
        geometry = source["geometry"]
        if geometry["type"] != "LineString":
            continue
        fragments = authority_fragments(geometry, boundaries)
        if not fragments:
            continue
        road_number = properties.get("road_classification_number")
        srn_reasons = []
        if classification in excluded_classifications:
            srn_reasons.append(f"road-classification:{classification}")
        if road_number in excluded_road_numbers:
            srn_reasons.append(f"road-number:{road_number}")
        is_mrn_proxy = not srn_reasons and road_number in mrn_proxy_road_numbers
        for fragment_index, (authority_code, authority_name, fragment) in enumerate(
            fragments, start=1
        ):
            feature_id = properties["id"]
            if len(fragments) > 1:
                feature_id = f"{feature_id}--{authority_code}-fragment-{fragment_index:03d}"
            features.append(
                {
                    "type": "Feature",
                    "id": feature_id,
                    "properties": {
                        "name": properties.get("name_1")
                        or properties.get("road_classification_number")
                        or "Unnamed section",
                        "road_number": road_number,
                        "road_classification": "C Road"
                        if classification == "Classified Unnumbered"
                        else classification,
                        "source_road_classification": classification,
                        "strategic_road_network": bool(srn_reasons),
                        "srn_evidence": policy["policy_id"],
                        "srn_policy_reasons": srn_reasons,
                        "major_road_network": is_mrn_proxy,
                        "major_road_network_basis": "provisional-road-number-proxy"
                        if is_mrn_proxy
                        else None,
                        "major_road_network_evidence": policy["policy_id"]
                        if is_mrn_proxy
                        else None,
                        "authority_code": authority_code,
                        "authority_name": authority_name,
                    },
                    "geometry": mapping(fragment),
                }
            )
    features.sort(key=lambda feature: feature["id"])
    snapshot = {
        "schema_version": 1,
        "snapshot_id": "weca-poc-2026-08-12-v3",
        "captured_at": "2026-08-11T00:00:00Z",
        "evidence_date": "2026-08-11",
        "sources": [
            {
                "id": "os-open-roads-2026-04-07",
                "title": "OS Open Roads, 7 April 2026 bootstrap snapshot",
                "licence": "Open Government Licence v3.0",
                "url": "https://www.ordnancesurvey.co.uk/products/os-open-roads",
                "byte_size": args.open_roads.stat().st_size,
                "attribution": "Contains OS data © Crown copyright and database right 2026",
                "sha256": digest(args.open_roads),
            },
            {
                "id": policy["policy_id"],
                "title": policy["title"],
                "licence": "Project policy; authoritative evidence linked in the policy artifact",
                "url": policy["authoritative_sources"][0]["url"],
                "byte_size": args.srn_policy.stat().st_size,
                "attribution": "National Highways evidence interpreted by the disclosed bounded WECA POC policy.",
                "sha256": digest(args.srn_policy),
            },
        ],
        "method": {
            "candidate_rule": "A Road, B Road, Classified Unnumbered, and Motorway OS Open Roads features geometrically clipped to the governed four-authority area",
            "c_road_proxy": "OS Open Roads Classified Unnumbered is treated as C Road; Unclassified and Not Classified features are omitted",
            "srn_policy": policy["policy_id"],
            "mrn_proxy": policy["mrn_proxy_note"],
            "bus_route_evidence": "Not required by this POC rule",
            "boundary_clipping": "Each source LineString is intersected with each authority Polygon/MultiPolygon. If GEOS reports that an intersection fragment is not covered_by its source polygon solely because of floating-point overlay precision, that exceptional source line is re-intersected with a precomputed 0.000000001-degree inward buffer (about 0.1 mm at this latitude) so the hard containment invariant remains exact.",
            "warning": "The SRN exclusions are a bounded, inspectable WECA demonstrator policy, not a definitive national SRN dataset.",
        },
        "road_sections": {"type": "FeatureCollection", "features": features},
    }
    args.output.mkdir(parents=True, exist_ok=True)
    basemap_config = load(args.pdf_basemap_config)
    basemap_image = args.pdf_basemap_config.parent / basemap_config["image"]["path"]
    if digest(basemap_image) != basemap_config["image"]["sha256"]:
        raise ValueError("PDF basemap image does not match the SHA-256 in its config")
    output_basemap_config = args.output / args.pdf_basemap_config.name
    output_basemap_image = args.output / basemap_image.name
    if args.pdf_basemap_config.resolve() != output_basemap_config.resolve():
        shutil.copyfile(args.pdf_basemap_config, output_basemap_config)
    if basemap_image.resolve() != output_basemap_image.resolve():
        shutil.copyfile(basemap_image, output_basemap_image)
    output_boundary = args.output / "boundary.geojson"
    if args.boundaries.resolve() != output_boundary.resolve():
        shutil.copyfile(args.boundaries, output_boundary)
    boundary_config = {
        "schema_version": 1,
        "id": "west-of-england-demonstrator-boundary-2026-07-24",
        "geometry_path": output_boundary.name,
        "geometry_sha256": digest(output_boundary),
        "geometry_byte_size": output_boundary.stat().st_size,
        "source_url": "https://nominatim.openstreetmap.org/search",
        "licence": "Open Database Licence (ODbL) 1.0",
        "licence_url": "https://www.openstreetmap.org/copyright",
        "attribution": "© OpenStreetMap contributors; data available under the Open Database Licence.",
        "authorities": [{"code": code, "name": name} for name, code in AUTHORITY_CODES.items()],
    }
    output_boundary_config = args.output / "boundary.json"
    output_boundary_config.write_text(json.dumps(boundary_config, indent=2, sort_keys=True) + "\n")
    snapshot_path = args.output / "snapshot.json"
    snapshot_path.write_text(json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False) + "\n")
    area = {
        "schema_version": 1,
        "area_id": "west-of-england-combined-authority",
        "name": "West of England Demonstrator — Bath and North East Somerset, Bristol, North Somerset, and South Gloucestershire",
        "authorities": [{"code": code, "name": name} for name, code in AUTHORITY_CODES.items()],
        "boundary": {
            "config_path": output_boundary_config.name,
            "config_sha256": digest(output_boundary_config),
        },
        "evidence_snapshot": {"path": "snapshot.json", "sha256": digest(snapshot_path)},
        "pdf_basemap": {
            "config_path": output_basemap_config.name,
            "config_sha256": digest(output_basemap_config),
        },
        "disclaimer": "Experimental WECA Demonstrator — not an adopted KRN. Classified Unnumbered is a C-road proxy; SRN exclusion follows the disclosed bounded policy; and all A37 sections are shown only as a provisional MRN road-number proxy even though the cited study says parts of A37 are MRN.",
    }
    (args.output / "area.json").write_text(json.dumps(area, indent=2) + "\n")
    print(f"wrote {len(features)} candidate sections to {snapshot_path}")


if __name__ == "__main__":
    main()
