#!/usr/bin/env python3
"""Build the disclosed WECA demonstrator snapshot from pinned local source files."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import zipfile
from datetime import date
from io import TextIOWrapper
from pathlib import Path
from typing import Any

from shapely.geometry import LineString, MultiLineString, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

AUTHORITY_CODES = {
    "Bath and North East Somerset": "E06000022",
    "Bristol": "E06000023",
    "North Somerset": "E06000024",
    "South Gloucestershire": "E06000025",
}

BUS_MATCH_TOLERANCE_METRES = 40.0
BUS_MIN_COVERAGE = 0.60
BUS_MATCH_SAMPLE_COUNT = 5


def load(path: Path) -> Any:
    return json.loads(path.read_text())


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def geojson_bytes(value: Any) -> bytes:
    """Serialize an emitted GeoJSON artifact deterministically and compactly."""
    return (
        json.dumps(value, separators=(",", ":"), sort_keys=True, ensure_ascii=False) + "\n"
    ).encode()


def _project_point(lon: float, lat: float) -> tuple[float, float]:
    """Project WGS84 to a deterministic local metre grid for WECA matching."""
    # Equirectangular approximation is sufficient for the 35 m POC tolerance and avoids
    # introducing another dependency. The fixed origin/scale are part of the method contract.
    import math

    return (
        lon * 111_320.0 * math.cos(math.radians(51.45)),
        lat * 110_540.0,
    )


def _active_service_ids(archive: zipfile.ZipFile, service_date: str) -> set[str]:
    target = date.fromisoformat(service_date)
    with archive.open("calendar.txt") as raw:
        calendar = list(csv.DictReader(TextIOWrapper(raw, encoding="utf-8-sig", newline="")))
    active = set()
    weekday = target.strftime("%A").lower()
    for row in calendar:
        if not (row["start_date"] <= target.strftime("%Y%m%d") <= row["end_date"]):
            continue
        if row.get(weekday) == "1":
            active.add(row["service_id"])
    try:
        with archive.open("calendar_dates.txt") as raw:
            for row in csv.DictReader(TextIOWrapper(raw, encoding="utf-8-sig", newline="")):
                if row.get("date") != target.strftime("%Y%m%d"):
                    continue
                if row.get("exception_type") == "1":
                    active.add(row["service_id"])
                elif row.get("exception_type") == "2":
                    active.discard(row["service_id"])
    except KeyError:
        pass
    return active


def _load_gtfs_shapes(path: Path, service_date: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load active fixed-route bus shape lines and immutable feed metadata."""
    with zipfile.ZipFile(path) as archive:
        active_services = _active_service_ids(archive, service_date)
        with archive.open("routes.txt") as raw:
            routes = {
                row["route_id"]: row
                for row in csv.DictReader(TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
            }
        with archive.open("trips.txt") as raw:
            trips = list(csv.DictReader(TextIOWrapper(raw, encoding="utf-8-sig", newline="")))
        active_shape_routes: dict[str, set[tuple[str, str]]] = {}
        for row in trips:
            route = routes.get(row.get("route_id"), {})
            if (
                row.get("service_id") in active_services
                and route.get("route_type") == "3"
                and row.get("shape_id")
            ):
                active_shape_routes.setdefault(row["shape_id"], set()).add(
                    (row.get("route_id", ""), route.get("route_short_name", ""))
                )
        active_shapes = set(active_shape_routes)
        points: dict[str, list[tuple[int, float, float]]] = {}
        with archive.open("shapes.txt") as raw:
            for row in csv.DictReader(TextIOWrapper(raw, encoding="utf-8-sig", newline="")):
                if row.get("shape_id") not in active_shapes:
                    continue
                points.setdefault(row["shape_id"], []).append(
                    (
                        int(row["shape_pt_sequence"]),
                        float(row["shape_pt_lon"]),
                        float(row["shape_pt_lat"]),
                    )
                )
        shapes = []
        for shape_id in sorted(active_shapes):
            ordered = sorted(points.get(shape_id, []))
            if len(ordered) < 2:
                continue
            shapes.append(
                {
                    "shape_id": shape_id,
                    "coordinates": [(lon, lat) for _, lon, lat in ordered],
                    "routes": [
                        {"route_id": route_id, "route_short_name": route_short_name}
                        for route_id, route_short_name in sorted(active_shape_routes[shape_id])
                    ],
                }
            )
        version = None
        try:
            with archive.open("feed_info.txt") as raw:
                feed_rows = list(
                    csv.DictReader(TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
                )
                if feed_rows:
                    version = feed_rows[0].get("feed_version")
        except KeyError:
            pass
    return shapes, {
        "service_date": service_date,
        "feed_version": version,
        "feed_sha256": digest(path),
        "byte_size": path.stat().st_size,
        "route_type": 3,
        "active_shape_count": len(shapes),
    }


def _matched_road_evidence(
    road_features: list[dict[str, Any]], shapes: list[dict[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    from shapely.geometry import LineString
    from shapely.strtree import STRtree

    roads = []
    for feature in road_features:
        classification = feature["properties"].get("road_classification")
        if classification not in {"B Road", "Classified Unnumbered", "Unclassified"}:
            continue
        geometry = feature.get("geometry")
        if not geometry or geometry.get("type") != "LineString":
            continue
        projected = LineString([_project_point(lon, lat) for lon, lat in geometry["coordinates"]])
        if projected.length > 0:
            roads.append((feature["properties"]["id"], projected))
    if not roads or not shapes:
        return {}
    shape_records = []
    for route in shapes:
        coordinates = [_project_point(lon, lat) for lon, lat in route["coordinates"]]
        if len(coordinates) >= 2:
            shape_records.append((LineString(coordinates), route))
    shape_geometries = [geometry for geometry, _ in shape_records]
    shape_tree = STRtree(shape_geometries)
    matched: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
    for road_id, road in roads:
        # Query a cheap expanded envelope first; sample distances are evaluated only for
        # for the small candidate set returned by the STRtree.
        candidate_indexes = shape_tree.query(road.envelope.buffer(BUS_MATCH_TOLERANCE_METRES))
        sample_fractions = [
            index / (BUS_MATCH_SAMPLE_COUNT - 1) for index in range(BUS_MATCH_SAMPLE_COUNT)
        ]
        samples = [road.interpolate(road.length * fraction) for fraction in sample_fractions]
        for index in candidate_indexes:
            path, route_record = shape_records[int(index)]
            distances = [sample.distance(path) for sample in samples]
            hits = sum(distance <= BUS_MATCH_TOLERANCE_METRES for distance in distances)
            endpoints = (
                distances[0] <= BUS_MATCH_TOLERANCE_METRES
                and distances[-1] <= BUS_MATCH_TOLERANCE_METRES
            )
            if endpoints and hits / len(samples) >= BUS_MIN_COVERAGE:
                for route in route_record.get("routes", []):
                    key = (route.get("route_short_name", ""), route.get("route_id", ""))
                    evidence = {
                        "route_short_name": key[0],
                        "route_id": key[1],
                        "shape_id": route_record["shape_id"],
                        "sample_distances_metres": [round(distance, 3) for distance in distances],
                        "max_sample_distance_metres": round(max(distances), 3),
                        "sample_hits": hits,
                    }
                    road_matches = matched.setdefault(road_id, {})
                    previous = road_matches.get(key)
                    if previous is None or evidence["shape_id"] < previous["shape_id"]:
                        road_matches[key] = evidence
    return {
        road_id: [matches[key] for key in sorted(matches)]
        for road_id, matches in sorted(matched.items())
    }


def line_fragments(geometry: BaseGeometry) -> list[LineString]:
    if geometry.is_empty:
        return []
    if isinstance(geometry, LineString):
        return [geometry] if geometry.length > 0 else []
    if isinstance(geometry, MultiLineString) or geometry.geom_type == "GeometryCollection":
        return [fragment for child in geometry.geoms for fragment in line_fragments(child)]
    return []


def _bus_route_overlay(
    shapes: list[dict[str, Any]],
    governed_boundary: BaseGeometry,
    service_date: str,
    source_id: str,
) -> dict[str, Any]:
    """Build the independent, clipped overlay of active scheduled bus shapes."""
    features: list[dict[str, Any]] = []
    inner_boundary = governed_boundary.buffer(-1e-9)
    for route_shape in shapes:
        source = LineString(route_shape["coordinates"])
        clipped = source.intersection(governed_boundary)
        fragments = line_fragments(clipped)
        if any(not fragment.covered_by(governed_boundary) for fragment in fragments):
            clipped = source.intersection(inner_boundary)
            fragments = line_fragments(clipped)
        fragments.sort(key=lambda fragment: tuple(tuple(point) for point in fragment.coords))
        for index, fragment in enumerate(fragments, start=1):
            feature_id = route_shape["shape_id"]
            if len(fragments) > 1:
                feature_id = f"{feature_id}--fragment-{index:03d}"
            routes = [
                {
                    "route_id": str(route.get("route_id", "")),
                    "route_short_name": str(route.get("route_short_name", "")),
                }
                for route in route_shape.get("routes", [])
            ]
            routes.sort(key=lambda route: (route["route_short_name"], route["route_id"]))
            features.append(
                {
                    "type": "Feature",
                    "id": feature_id,
                    "properties": {
                        "shape_id": route_shape["shape_id"],
                        "service_date": service_date,
                        "source_id": source_id,
                        "routes": routes,
                        "route_ids": sorted(
                            {route["route_id"] for route in routes if route["route_id"]}
                        ),
                        "route_short_names": sorted(
                            {
                                route["route_short_name"]
                                for route in routes
                                if route["route_short_name"]
                            }
                        ),
                    },
                    "geometry": mapping(fragment),
                }
            )
    features.sort(key=lambda feature: feature["id"])
    return {"type": "FeatureCollection", "features": features}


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
    parser.add_argument(
        "--bods-gtfs",
        type=Path,
        help="local BODS GTFS ZIP; raw bytes are read transiently and never copied to output",
    )
    parser.add_argument("--service-date", default="2026-08-12")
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
    governed_boundary = unary_union([boundary[2] for boundary in boundaries])
    policy = load(args.srn_policy)
    excluded_classifications = set(policy["rules"]["exclude_road_classifications"])
    excluded_road_numbers = set(policy["rules"]["exclude_road_numbers"])
    mrn_proxy_road_numbers = set(policy["rules"]["provisional_mrn_proxy_road_numbers"])
    source_roads = load(args.open_roads)["features"]
    bus_shapes: list[dict[str, Any]] = []
    bus_feed: dict[str, Any] | None = None
    matched_evidence: dict[str, list[dict[str, str]]] = {}
    if args.bods_gtfs:
        if not args.bods_gtfs.is_file():
            raise ValueError(f"BODS GTFS ZIP does not exist: {args.bods_gtfs}")
        bus_shapes, bus_feed = _load_gtfs_shapes(args.bods_gtfs, args.service_date)
        matched_evidence = _matched_road_evidence(source_roads, bus_shapes)

    features = []
    for source in source_roads:
        properties = source["properties"]
        classification = properties.get("road_classification")
        source_id = properties.get("id", source.get("id"))
        if classification not in {
            "A Road",
            "B Road",
            "Classified Unnumbered",
            "Unclassified",
            "Motorway",
        }:
            continue
        # Unclassified sections enter the snapshot only through explicit shape evidence;
        # B/C sections remain visible as negative context when no match is confirmed.
        if classification == "Unclassified" and source_id not in matched_evidence:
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
                        "current_scheduled_bus_service": (
                            source_id in matched_evidence
                            if classification in {"B Road", "Classified Unnumbered", "Unclassified"}
                            else None
                        ),
                        "bus_service_status": (
                            "confirmed" if source_id in matched_evidence else "not_evidenced"
                        )
                        if classification in {"B Road", "Classified Unnumbered", "Unclassified"}
                        else None,
                        "bus_match_status": (
                            "confirmed" if source_id in matched_evidence else "not_confirmed"
                        )
                        if classification in {"B Road", "Classified Unnumbered", "Unclassified"}
                        else None,
                        "bus_match_diagnostic": (
                            "active route_type=3 GTFS shape matched on service date"
                            if source_id in matched_evidence
                            else "no active route_type=3 GTFS shape matched on service date"
                        )
                        if classification in {"B Road", "Classified Unnumbered", "Unclassified"}
                        else None,
                        "scheduled_bus_routes": sorted(
                            {
                                match["route_short_name"]
                                for match in matched_evidence.get(source_id, [])
                                if match.get("route_short_name")
                            }
                        )
                        if classification in {"B Road", "Classified Unnumbered", "Unclassified"}
                        else [],
                        "bus_evidence_matches": matched_evidence.get(source_id, [])
                        if classification in {"B Road", "Classified Unnumbered", "Unclassified"}
                        else [],
                        "bus_match_rule": (
                            "active route_type=3 GTFS shape; local metre grid; 40 m tolerance; both endpoints and >=3/5 evenly spaced road samples"
                            if args.bods_gtfs
                            else None
                        ),
                    },
                    "geometry": mapping(fragment),
                }
            )
    features.sort(key=lambda feature: feature["id"])
    snapshot = {
        "schema_version": 1,
        "snapshot_id": "weca-poc-2026-08-12-v4",
        "captured_at": f"{args.service_date}T00:00:00Z",
        "evidence_date": args.service_date,
        "service_date": args.service_date,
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
            "candidate_rule": "Non-SRN A/MRN sections qualify strategically; B/C/Unclassified sections qualify only when active fixed-route route_type=3 GTFS shape evidence is deterministically matched on the declared service date",
            "c_road_proxy": "OS Open Roads Classified Unnumbered is treated as C Road; Unclassified enters only when shape-matched",
            "srn_policy": policy["policy_id"],
            "mrn_proxy": policy["mrn_proxy_note"],
            "bus_route_evidence": "Frequency is ignored. Stops alone, AVL and demand-responsive services do not qualify. Missing match is no confirmed current scheduled bus service, not proof of no service.",
            "bus_match_rule": "Shapes are projected to a fixed local equirectangular metre grid; for each road section, test five evenly spaced samples including both endpoints against active route shapes. Accept only both endpoints and at least 3/5 samples within 40 m of one shape. Fail closed when no shape candidate is found.",
            "boundary_clipping": "Each source LineString is intersected with each authority Polygon/MultiPolygon. If GEOS reports that an intersection fragment is not covered_by its source polygon solely because of floating-point overlay precision, that exceptional source line is re-intersected with a precomputed 0.000000001-degree inward buffer (about 0.1 mm at this latitude) so the hard containment invariant remains exact.",
            "warning": "The SRN exclusions are a bounded, inspectable WECA demonstrator policy, not a definitive national SRN dataset.",
        },
        "road_sections": {"type": "FeatureCollection", "features": features},
    }
    if bus_feed is not None:
        bus_route_overlay = _bus_route_overlay(
            bus_shapes, governed_boundary, args.service_date, "bods-south-west-gtfs"
        )
        bus_route_bytes = geojson_bytes(bus_route_overlay)
        snapshot["bus_evidence"] = {
            **bus_feed,
            "matching": {
                "tolerance_metres": BUS_MATCH_TOLERANCE_METRES,
                "sample_count": BUS_MATCH_SAMPLE_COUNT,
                "minimum_coverage": BUS_MIN_COVERAGE,
                "matched_road_count": len(matched_evidence),
            },
            "route_overlay": {
                "path": "bus-routes.geojson",
                "sha256": hashlib.sha256(bus_route_bytes).hexdigest(),
                "byte_size": len(bus_route_bytes),
                "feature_count": len(bus_route_overlay["features"]),
            },
        }
        snapshot["sources"].append(
            {
                "id": "bods-south-west-gtfs",
                "title": "DfT Bus Open Data Service South West GTFS snapshot",
                "licence": "Open Government Licence v3.0",
                "url": "https://data.bus-data.dft.gov.uk/timetable/download/gtfs-file/south_west/",
                "byte_size": bus_feed["byte_size"],
                "sha256": bus_feed["feed_sha256"],
                "attribution": "Contains public sector information licensed under the Open Government Licence v3.0.",
            }
        )
    args.output.mkdir(parents=True, exist_ok=True)
    if bus_feed is not None:
        (args.output / "bus-routes.geojson").write_bytes(bus_route_bytes)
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
