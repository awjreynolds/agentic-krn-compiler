#!/usr/bin/env python3
"""Build the disclosed WECA demonstrator snapshot from pinned local source files."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

AUTHORITY_CODES = {
    "Bath and North East Somerset": "E06000022",
    "Bristol": "E06000023",
    "South Gloucestershire": "E06000025",
}


def load(path: Path) -> Any:
    return json.loads(path.read_text())


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def point_in_ring(point: list[float], ring: list[list[float]]) -> bool:
    x, y = point
    inside = False
    previous = ring[-1]
    for current in ring:
        x1, y1 = previous
        x2, y2 = current
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
        previous = current
    return inside


def inside_geometry(point: list[float], geometry: dict[str, Any]) -> bool:
    polygons = (
        geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    )
    return any(point_in_ring(point, polygon[0]) for polygon in polygons)


def authority_for(
    coordinates: list[list[float]], boundaries: list[dict[str, Any]]
) -> tuple[str, str] | None:
    point = coordinates[len(coordinates) // 2]
    for boundary in boundaries:
        if inside_geometry(point, boundary["geometry"]):
            name = boundary["properties"]["name"]
            return AUTHORITY_CODES[name], name
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--open-roads", type=Path, required=True)
    parser.add_argument("--boundaries", type=Path, required=True)
    parser.add_argument("--srn-policy", type=Path, required=True)
    parser.add_argument("--pdf-basemap-config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    boundaries = [
        feature
        for feature in load(args.boundaries)["features"]
        if feature["properties"]["name"] in AUTHORITY_CODES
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
        coordinates = geometry["coordinates"]
        authority = authority_for(coordinates, boundaries)
        if authority is None:
            continue
        road_number = properties.get("road_classification_number")
        srn_reasons = []
        if classification in excluded_classifications:
            srn_reasons.append(f"road-classification:{classification}")
        if road_number in excluded_road_numbers:
            srn_reasons.append(f"road-number:{road_number}")
        is_mrn_proxy = not srn_reasons and road_number in mrn_proxy_road_numbers
        features.append(
            {
                "type": "Feature",
                "id": properties["id"],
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
                    "major_road_network_evidence": policy["policy_id"] if is_mrn_proxy else None,
                    "authority_code": authority[0],
                    "authority_name": authority[1],
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[round(p[0], 6), round(p[1], 6)] for p in coordinates],
                },
            }
        )
    features.sort(key=lambda feature: feature["id"])
    snapshot = {
        "schema_version": 1,
        "snapshot_id": "weca-poc-2026-08-11-v2",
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
            "candidate_rule": "A Road, B Road, Classified Unnumbered, and Motorway OS Open Roads features inside the governed area",
            "c_road_proxy": "OS Open Roads Classified Unnumbered is treated as C Road; Unclassified and Not Classified features are omitted",
            "srn_policy": policy["policy_id"],
            "mrn_proxy": policy["mrn_proxy_note"],
            "bus_route_evidence": "Not required by this POC rule",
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
    snapshot_path = args.output / "snapshot.json"
    snapshot_path.write_text(json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False) + "\n")
    area = {
        "schema_version": 1,
        "area_id": "west-of-england-combined-authority",
        "name": "WECA Demonstrator — Bath and North East Somerset, Bristol, and South Gloucestershire",
        "authorities": [{"code": code, "name": name} for name, code in AUTHORITY_CODES.items()],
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
