#!/usr/bin/env python3
"""Build the disclosed WECA demonstrator snapshot from pinned local source files."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from collections.abc import Iterable
from itertools import pairwise
from pathlib import Path
from typing import Any

AUTHORITY_CODES = {
    "Bath and North East Somerset": "E06000022",
    "Bristol": "E06000023",
    "South Gloucestershire": "E06000025",
}
CELL = 0.0005
MATCH_TOLERANCE_METRES = 40.0


def load(path: Path) -> Any:
    return json.loads(path.read_text())


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cell(point: list[float]) -> tuple[int, int]:
    return math.floor(point[0] / CELL), math.floor(point[1] / CELL)


def sample_line(coordinates: list[list[float]]) -> Iterable[list[float]]:
    for first, second in pairwise(coordinates):
        yield first
        yield [(first[0] + second[0]) / 2, (first[1] + second[1]) / 2]
    if coordinates:
        yield coordinates[-1]


def distance_metres(left: list[float], right: list[float]) -> float:
    latitude = math.radians((left[1] + right[1]) / 2)
    x = (left[0] - right[0]) * 111_320 * math.cos(latitude)
    y = (left[1] - right[1]) * 111_320
    return math.hypot(x, y)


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


def route_grid(relations: dict[str, Any]) -> dict[tuple[int, int], list[tuple[list[float], str]]]:
    grid: dict[tuple[int, int], list[tuple[list[float], str]]] = defaultdict(list)
    for relation in relations["elements"]:
        service = str(relation.get("tags", {}).get("ref") or f"osm-relation-{relation['id']}")
        for member in relation.get("members", []):
            for point in member.get("geometry", []):
                coordinate = [point["lon"], point["lat"]]
                grid[cell(coordinate)].append((coordinate, service))
    return grid


def trunk_grid(osm_roads: dict[str, Any]) -> dict[tuple[int, int], list[list[float]]]:
    grid: dict[tuple[int, int], list[list[float]]] = defaultdict(list)
    for feature in osm_roads["features"]:
        highway = feature["properties"].get("highway")
        highway_values = set(highway) if isinstance(highway, list) else {highway}
        if highway_values.isdisjoint({"motorway", "motorway_link", "trunk", "trunk_link"}):
            continue
        geometry = feature["geometry"]
        lines = (
            geometry["coordinates"]
            if geometry["type"] == "MultiLineString"
            else [geometry["coordinates"]]
        )
        for line in lines:
            for point in sample_line(line):
                grid[cell(point)].append(point)
    return grid


def nearby(
    coordinates: list[list[float]],
    grid: dict[tuple[int, int], list[Any]],
    with_service: bool = False,
) -> set[str] | bool:
    services: set[str] = set()
    for point in sample_line(coordinates):
        x, y = cell(point)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for candidate in grid.get((x + dx, y + dy), []):
                    candidate_point, service = candidate if with_service else (candidate, "")
                    if distance_metres(point, candidate_point) <= MATCH_TOLERANCE_METRES:
                        if not with_service:
                            return True
                        services.add(service)
    return services if with_service else False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--open-roads", type=Path, required=True)
    parser.add_argument("--boundaries", type=Path, required=True)
    parser.add_argument("--osm-roads", type=Path, required=True)
    parser.add_argument("--osm-bus-relations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    boundaries = [
        feature
        for feature in load(args.boundaries)["features"]
        if feature["properties"]["name"] in AUTHORITY_CODES
    ]
    buses = route_grid(load(args.osm_bus_relations))
    bus_route_point_count = sum(len(points) for points in buses.values())
    trunks = trunk_grid(load(args.osm_roads))
    features = []
    for source in load(args.open_roads)["features"]:
        properties = source["properties"]
        classification = properties.get("road_classification")
        if classification not in {"A Road", "B Road", "Motorway"}:
            continue
        geometry = source["geometry"]
        if geometry["type"] != "LineString":
            continue
        coordinates = geometry["coordinates"]
        authority = authority_for(coordinates, boundaries)
        if authority is None:
            continue
        services = (
            nearby(coordinates, buses, with_service=True) if classification == "B Road" else set()
        )
        is_trunk = classification == "Motorway" or bool(nearby(coordinates, trunks))
        features.append(
            {
                "type": "Feature",
                "id": properties["id"],
                "properties": {
                    "name": properties.get("name_1")
                    or properties.get("road_classification_number")
                    or "Unnamed section",
                    "road_number": properties.get("road_classification_number"),
                    "road_classification": "A Road"
                    if classification == "Motorway"
                    else classification,
                    "trunk_road": is_trunk,
                    "trunk_evidence": "provisional-osm-highway-tag-spatial-adapter",
                    "bus_evidence": "traversed" if services else "unknown",
                    "bus_evidence_basis": "provisional-osm-route-relation-spatial-adapter",
                    "services": sorted(services),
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
        "snapshot_id": "weca-poc-2026-08-11-v1",
        "captured_at": "2026-08-11T00:00:00Z",
        "service_date": "2026-08-11",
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
                "id": "osm-bus-route-relations-2026-08-11",
                "title": "Provisional OpenStreetMap bus relation metadata; pinned file has no route-member geometry and is not governed BODS evidence",
                "licence": "Open Database Licence",
                "url": "https://overpass-api.de/api/interpreter",
                "byte_size": args.osm_bus_relations.stat().st_size,
                "attribution": "© OpenStreetMap contributors, data available under the Open Database Licence.",
                "sha256": digest(args.osm_bus_relations),
            },
            {
                "id": "osm-trunk-road-adapter-2026-07-25",
                "title": "Provisional OpenStreetMap highway tags for SRN approximation",
                "licence": "Open Database Licence",
                "url": "https://www.openstreetmap.org/",
                "byte_size": args.osm_roads.stat().st_size,
                "attribution": "© OpenStreetMap contributors, data available under the Open Database Licence.",
                "sha256": digest(args.osm_roads),
            },
        ],
        "method": {
            "bus_adapter": (
                "OSM route=bus relation geometry within 40 metres of an OS road section"
                if bus_route_point_count
                else "No usable route-member geometry in the pinned OSM relation snapshot; B roads remain Evidence Gaps"
            ),
            "bus_route_geometry_point_count": bus_route_point_count,
            "trunk_adapter": "OSM motorway/trunk geometry within 40 metres of an OS road section",
            "unmatched_b_road_result": "evidence_gap",
            "warning": "The adapters are reversible approximations and are not governed BODS or definitive SRN evidence.",
        },
        "road_sections": {"type": "FeatureCollection", "features": features},
    }
    args.output.mkdir(parents=True, exist_ok=True)
    snapshot_path = args.output / "snapshot.json"
    snapshot_path.write_text(json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False) + "\n")
    area = {
        "schema_version": 1,
        "area_id": "west-of-england-combined-authority",
        "name": "WECA Demonstrator — Bath and North East Somerset, Bristol, and South Gloucestershire",
        "authorities": [{"code": code, "name": name} for name, code in AUTHORITY_CODES.items()],
        "evidence_snapshot": {"path": "snapshot.json", "sha256": digest(snapshot_path)},
        "disclaimer": "Experimental WECA Demonstrator — not an adopted KRN. OSM bus and trunk matching is provisional, incomplete, and is not governed BODS evidence.",
    }
    (args.output / "area.json").write_text(json.dumps(area, indent=2) + "\n")
    print(f"wrote {len(features)} candidate sections to {snapshot_path}")


if __name__ == "__main__":
    main()
