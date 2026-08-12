"""Command-line interface for the KRN compiler."""

from __future__ import annotations

import argparse
import hashlib
import html
import itertools
import json
import math
from io import BytesIO
from pathlib import Path
from typing import Any

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A1, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from shapely.geometry import LineString, MultiLineString, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from krn_compiler import __version__

MAP_COLOURS = {
    "mrn": "#005A9C",
    "a-road": "#007A5E",
    "motorway": "#0057B8",
    "b-road-served": "#8C510A",
    "b-road-no-bus": "#8C510A",
    "c-road-served": "#8E2F63",
    "c-road-no-bus": "#8E2F63",
    "unclassified-served": "#6B4FA1",
}

MAP_DASH_ARRAYS = {
    "mrn": None,
    "a-road": None,
    "b-road-served": None,
    "b-road-no-bus": "7 5",
    "c-road-served": None,
    "c-road-no-bus": "7 5",
    "unclassified-served": None,
    "motorway": None,
    "other-excluded": "7 5",
    "evidence-gap": "7 5",
}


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
    classification = properties.get("road_classification")
    if classification == "Motorway":
        return "excluded", "strategic-road-network"
    if classification == "A Road":
        return "included", "eligible-a-road"
    if strategic_road_network is True:
        return "excluded", "strategic-road-network"
    if classification is None:
        return "evidence_gap", "road-classification-unknown"
    if strategic_road_network is None:
        return "evidence_gap", "strategic-road-network-status-unknown"
    if classification in {"B Road", "C Road", "Classified Unnumbered", "Unclassified"}:
        if properties.get("bus_policy_active") is not True:
            if classification == "Unclassified":
                return "excluded", "unclassified-road-out-of-scope"
            return (
                "included",
                "eligible-b-road" if classification == "B Road" else "eligible-c-road",
            )
        bus_status = properties.get("bus_service_status")
        if bus_status == "confirmed":
            return "included", "eligible-current-scheduled-bus-service"
        if bus_status == "indeterminate":
            return "evidence_gap", "scheduled-bus-path-indeterminate"
        return "excluded", "no-confirmed-current-scheduled-bus-service"
    return "excluded", "road-class-out-of-scope"


def _network_tier(properties: dict[str, Any], decision: str) -> str | None:
    if properties.get("road_classification") == "Motorway":
        return "motorway"
    if decision != "included":
        return None
    if properties.get("major_road_network") is True:
        return "mrn"
    return {
        "A Road": "a-road",
        "B Road": "b-road",
        "C Road": "c-road",
        "Classified Unnumbered": "c-road",
        "Unclassified": "unclassified",
    }.get(properties.get("road_classification"))


def _bus_service_status(properties: dict[str, Any]) -> str:
    """Return the governed dated scheduled-bus state for a road section.

    ``current_scheduled_bus_service`` is the public snapshot-builder contract. The
    legacy ``bus_evidence=traversed`` value remains accepted for existing fixtures,
    while all other missing/negative values fail closed as not evidenced.
    """
    if properties.get("current_scheduled_bus_service") is True:
        return "confirmed"
    if properties.get("bus_evidence") in {"traversed", "confirmed"}:
        return "confirmed"
    if properties.get("bus_match_status") in {"indeterminate", "partial"}:
        return "indeterminate"
    return "not_evidenced"


def _bus_layer(properties: dict[str, Any]) -> str | None:
    classification = properties.get("road_classification")
    status = properties.get("bus_service_status", _bus_service_status(properties))
    served = status == "confirmed"
    if classification == "B Road":
        return "b-road-served" if served else "b-road-no-bus"
    if classification in {"C Road", "Classified Unnumbered"}:
        return "c-road-served" if served else "c-road-no-bus"
    if classification == "Unclassified" and served:
        return "unclassified-served"
    return None


def _pdf_category(feature: dict[str, Any]) -> str | None:
    properties = feature["properties"]
    if properties.get("bus_layer") in MAP_COLOURS:
        return properties["bus_layer"]
    if properties.get("network_tier") in MAP_COLOURS:
        return properties["network_tier"]
    return None


def _lines(geometry: dict[str, Any]) -> list[list[list[float]]]:
    if geometry["type"] == "LineString":
        return [geometry["coordinates"]]
    if geometry["type"] == "MultiLineString":
        return geometry["coordinates"]
    return []


def _geodesic_length_km(geometry: dict[str, Any]) -> float:
    """Return a deterministic WGS84 polyline length using the haversine formula."""
    radius_km = 6371.0088
    total = 0.0
    for line in _lines(geometry):
        for (lon1, lat1), (lon2, lat2) in itertools.pairwise(line):
            lat1_r, lat2_r = math.radians(lat1), math.radians(lat2)
            delta_lat = lat2_r - lat1_r
            delta_lon = math.radians(lon2 - lon1)
            haversine = (
                math.sin(delta_lat / 2) ** 2
                + math.cos(lat1_r) * math.cos(lat2_r) * math.sin(delta_lon / 2) ** 2
            )
            total += 2 * radius_km * math.asin(math.sqrt(min(1.0, haversine)))
    return total


def _ascii_hyphens(value: str) -> str:
    return value.replace("—", "-").replace("–", "-").replace("‑", "-")


def _web_mercator_y(latitude: float) -> float:
    if not -85.05112878 <= latitude <= 85.05112878:
        raise ValueError(f"latitude outside Web Mercator bounds: {latitude}")
    return math.log(math.tan(math.pi / 4 + math.radians(latitude) / 2))


def _load_pdf_basemap(area_path: Path, area: dict[str, Any]) -> tuple[dict[str, Any], str, bytes]:
    reference = area["pdf_basemap"]
    config_path = area_path.parent / reference["config_path"]
    config_bytes = config_path.read_bytes()
    actual_config_sha = _sha256(config_bytes)
    expected_config_sha = reference["config_sha256"]
    if actual_config_sha != expected_config_sha:
        raise ValueError(
            f"PDF basemap config SHA-256 mismatch: expected {expected_config_sha}, "
            f"observed {actual_config_sha}"
        )

    config = json.loads(config_bytes)
    if config["projection"] != "EPSG:3857":
        raise ValueError("PDF basemap projection must be EPSG:3857")
    bounds = config["geographic_bounds_wgs84"]
    west, south, east, north = (float(bounds[key]) for key in ("west", "south", "east", "north"))
    if not (-180 <= west < east <= 180 and -85.05112878 <= south < north <= 85.05112878):
        raise ValueError("PDF basemap has invalid WGS84 bounds")

    image_path = config_path.parent / config["image"]["path"]
    image_bytes = image_path.read_bytes()
    actual_image_sha = _sha256(image_bytes)
    expected_image_sha = config["image"]["sha256"]
    if actual_image_sha != expected_image_sha:
        raise ValueError(
            f"PDF basemap image SHA-256 mismatch: expected {expected_image_sha}, "
            f"observed {actual_image_sha}"
        )
    if len(image_bytes) != config["image"]["byte_size"]:
        raise ValueError("PDF basemap image byte size does not match its config")
    observed_dimensions = ImageReader(BytesIO(image_bytes)).getSize()
    expected_dimensions = (config["image"]["width"], config["image"]["height"])
    if observed_dimensions != expected_dimensions:
        raise ValueError(
            f"PDF basemap image dimensions do not match its config: expected "
            f"{expected_dimensions[0]}x{expected_dimensions[1]}, observed "
            f"{observed_dimensions[0]}x{observed_dimensions[1]}"
        )
    geographic_aspect = math.radians(east - west) / (
        _web_mercator_y(north) - _web_mercator_y(south)
    )
    image_aspect = observed_dimensions[0] / observed_dimensions[1]
    if not math.isclose(geographic_aspect, image_aspect, rel_tol=0.002):
        raise ValueError("PDF basemap image aspect ratio does not match its Web Mercator bounds")
    return config, actual_config_sha, image_bytes


def _load_boundary(
    area_path: Path, area: dict[str, Any]
) -> tuple[dict[str, Any], str, dict[str, Any], str, BaseGeometry]:
    reference = area["boundary"]
    config_path = area_path.parent / reference["config_path"]
    config_bytes = config_path.read_bytes()
    actual_config_sha = _sha256(config_bytes)
    expected_config_sha = reference["config_sha256"]
    if actual_config_sha != expected_config_sha:
        raise ValueError(
            f"Area boundary config SHA-256 mismatch: expected {expected_config_sha}, "
            f"observed {actual_config_sha}"
        )
    config = json.loads(config_bytes)
    if config["authorities"] != area["authorities"]:
        raise ValueError("Area boundary authorities do not exactly match the Area Definition")

    geometry_path = config_path.parent / config["geometry_path"]
    geometry_bytes = geometry_path.read_bytes()
    actual_geometry_sha = _sha256(geometry_bytes)
    if actual_geometry_sha != config["geometry_sha256"]:
        raise ValueError(
            f"Area boundary geometry SHA-256 mismatch: expected {config['geometry_sha256']}, "
            f"observed {actual_geometry_sha}"
        )
    if len(geometry_bytes) != config["geometry_byte_size"]:
        raise ValueError("Area boundary geometry byte size does not match its config")
    collection = json.loads(geometry_bytes)
    if collection.get("type") != "FeatureCollection":
        raise ValueError("Area boundary geometry must be a GeoJSON FeatureCollection")
    configured_names = {authority["name"] for authority in config["authorities"]}
    observed_names = {
        feature.get("properties", {}).get("name") for feature in collection["features"]
    }
    if observed_names != configured_names:
        raise ValueError("Area boundary feature names do not exactly match configured authorities")
    polygons = []
    for feature in collection["features"]:
        geometry = shape(feature["geometry"])
        if geometry.geom_type not in {"Polygon", "MultiPolygon"}:
            raise ValueError("Area boundary features must be Polygon or MultiPolygon geometries")
        if geometry.is_empty or not geometry.is_valid:
            raise ValueError("Area boundary contains an empty or invalid geometry")
        polygons.append(geometry)
    governed_union = unary_union(polygons)
    if governed_union.is_empty or governed_union.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("Area boundary union is empty or not polygonal")
    return config, actual_config_sha, collection, actual_geometry_sha, governed_union


def _line_fragments(geometry: BaseGeometry) -> list[LineString]:
    if geometry.is_empty:
        return []
    if isinstance(geometry, LineString):
        return [geometry] if geometry.length > 0 else []
    if isinstance(geometry, MultiLineString) or geometry.geom_type == "GeometryCollection":
        return [fragment for child in geometry.geoms for fragment in _line_fragments(child)]
    return []


def _clipped_features(
    source_feature: dict[str, Any],
    governed_union: BaseGeometry,
    governed_inner: BaseGeometry,
    service_date: str | None,
    bus_policy_active: bool,
) -> list[dict[str, Any]]:
    source_geometry = shape(source_feature["geometry"])
    if source_geometry.geom_type not in {"LineString", "MultiLineString"}:
        raise ValueError(
            f"KRN Section {source_feature['id']} geometry must be LineString or MultiLineString"
        )
    clipped = source_geometry.intersection(governed_union)
    fragments = _line_fragments(clipped)
    if any(not fragment.covered_by(governed_union) for fragment in fragments):
        # GEOS overlay can leave intersection endpoints a few floating-point ulps outside a
        # complex polygon. Retrying only that exceptional case against an imperceptibly inset
        # boundary makes the hard containment invariant exact without perturbing normal clips.
        clipped = source_geometry.intersection(governed_inner)
        fragments = _line_fragments(clipped)
    fragments.sort(key=lambda fragment: tuple(tuple(point) for point in fragment.coords))
    features = []
    for index, fragment in enumerate(fragments, start=1):
        feature_id = source_feature["id"]
        if len(fragments) > 1:
            feature_id = f"{feature_id}--fragment-{index:03d}"
        feature = {
            "type": "Feature",
            "id": feature_id,
            "properties": dict(source_feature["properties"]),
            "geometry": mapping(fragment),
        }
        feature["properties"]["bus_service_status"] = _bus_service_status(feature["properties"])
        feature["properties"]["bus_policy_active"] = bus_policy_active
        feature["properties"]["bus_layer"] = _bus_layer(feature["properties"])
        if service_date is not None:
            feature["properties"]["service_date"] = service_date
        decision, reason = _decision(feature["properties"])
        feature["properties"]["decision"] = decision
        feature["properties"]["reason"] = reason
        feature["properties"]["network_tier"] = _network_tier(feature["properties"], decision)
        features.append(feature)
    return features


def _load_bus_route_overlay(
    snapshot_path: Path,
    snapshot: dict[str, Any],
    governed_union: BaseGeometry,
    governed_inner: BaseGeometry,
) -> tuple[dict[str, Any], bytes, str] | None:
    """Verify and defensively clip the independent scheduled-bus route sidecar."""
    bus_evidence = snapshot.get("bus_evidence")
    if not isinstance(bus_evidence, dict) or not bus_evidence.get("route_overlay"):
        return None
    reference = bus_evidence["route_overlay"]
    if not isinstance(reference, dict):
        raise ValueError("Bus route overlay reference must be an object")  # noqa: TRY004
    relative_path = Path(str(reference.get("path", "")))
    if not str(relative_path) or relative_path.is_absolute() or ".." in relative_path.parts:
        raise ValueError("Bus route overlay path must be a safe relative path")
    overlay_path = snapshot_path.parent / relative_path
    overlay_bytes = overlay_path.read_bytes()
    observed_sha = _sha256(overlay_bytes)
    if observed_sha != reference.get("sha256"):
        raise ValueError(
            f"Bus route overlay SHA-256 mismatch: expected {reference.get('sha256')}, observed {observed_sha}"
        )
    if len(overlay_bytes) != reference.get("byte_size"):
        raise ValueError("Bus route overlay byte size does not match its evidence reference")
    collection = json.loads(overlay_bytes)
    if collection.get("type") != "FeatureCollection" or not isinstance(
        collection.get("features"), list
    ):
        raise ValueError("Bus route overlay must be a GeoJSON FeatureCollection")
    if len(collection["features"]) != reference.get("feature_count"):
        raise ValueError("Bus route overlay feature count does not match its evidence reference")
    clipped_features: list[dict[str, Any]] = []
    for source_feature in collection["features"]:
        if not isinstance(source_feature, dict) or not source_feature.get("id"):
            raise ValueError("Bus route overlay features must have stable IDs")
        geometry = source_feature.get("geometry")
        if not isinstance(geometry, dict) or geometry.get("type") not in {
            "LineString",
            "MultiLineString",
        }:
            raise ValueError("Bus route overlay features must be LineString or MultiLineString")
        properties = source_feature.get("properties")
        if not isinstance(properties, dict) or not properties.get("shape_id"):
            raise ValueError("Bus route overlay features must retain a shape_id")
        if not properties.get("service_date") or not properties.get("source_id"):
            raise ValueError("Bus route overlay features must retain service_date and source_id")
        routes = properties.get("routes")
        if (
            not isinstance(routes, list)
            or not routes
            or any(
                not isinstance(route, dict)
                or not route.get("route_id")
                or not route.get("route_short_name")
                for route in routes
            )
        ):
            raise ValueError("Bus route overlay features must retain route IDs and names")
        source_geometry = shape(geometry)
        clipped = source_geometry.intersection(governed_union)
        fragments = _line_fragments(clipped)
        if any(not fragment.covered_by(governed_union) for fragment in fragments):
            clipped = source_geometry.intersection(governed_inner)
            fragments = _line_fragments(clipped)
        fragments.sort(key=lambda fragment: tuple(tuple(point) for point in fragment.coords))
        for index, fragment in enumerate(fragments, start=1):
            feature_id = str(source_feature["id"])
            if len(fragments) > 1:
                feature_id = f"{feature_id}--fragment-{index:03d}"
            clipped_features.append(
                {
                    "type": "Feature",
                    "id": feature_id,
                    "properties": dict(properties),
                    "geometry": mapping(fragment),
                }
            )
    clipped_features.sort(key=lambda feature: feature["id"])
    result = {"type": "FeatureCollection", "features": clipped_features}
    return result, _geojson_bytes(result), relative_path.as_posix()


def _review_report_pdf(
    area: dict[str, Any],
    snapshot: dict[str, Any],
    network: dict[str, Any],
    boundary: dict[str, Any],
    boundary_collection: dict[str, Any],
    basemap: dict[str, Any],
    basemap_image_bytes: bytes,
) -> bytes:
    page_width, page_height = landscape(A1)
    buffer = BytesIO()
    canvas = Canvas(
        buffer,
        pagesize=(page_width, page_height),
        pageCompression=1,
        invariant=1,
    )
    canvas.setTitle(_ascii_hyphens(f"{area['name']} - Reviewable KRN map"))
    canvas.setAuthor("agentic-krn-compiler")
    canvas.setSubject("Deterministic A1 landscape map with pinned raster basemap")

    margin = 34.0
    available_width = page_width - 2 * margin
    available_height = page_height - 2 * margin
    image_width = basemap["image"]["width"]
    image_height = basemap["image"]["height"]
    map_aspect = image_width / image_height
    if available_width / available_height > map_aspect:
        map_height = available_height
        map_width = map_height * map_aspect
    else:
        map_width = available_width
        map_height = map_width / map_aspect
    map_left = (page_width - map_width) / 2
    map_bottom = (page_height - map_height) / 2
    canvas.setFillColor(HexColor("#F4F6F8"))
    canvas.rect(0, 0, page_width, page_height, fill=1, stroke=0)
    canvas.drawImage(
        ImageReader(BytesIO(basemap_image_bytes)),
        map_left,
        map_bottom,
        width=map_width,
        height=map_height,
        preserveAspectRatio=False,
        mask=None,
    )

    lines_by_category: dict[str, list[list[list[float]]]] = {
        category: [] for category in MAP_COLOURS
    }
    category_feature_counts = {category: 0 for category in MAP_COLOURS}
    all_points = []
    for feature in network["features"]:
        category = _pdf_category(feature)
        if category not in lines_by_category:
            continue
        category_feature_counts[category] += 1
        feature_lines = _lines(feature["geometry"])
        lines_by_category[category].extend(feature_lines)
        all_points.extend(point for line in feature_lines for point in line)

    bounds = basemap["geographic_bounds_wgs84"]
    west, south, east, north = (float(bounds[key]) for key in ("west", "south", "east", "north"))
    south_y = _web_mercator_y(south)
    north_y = _web_mercator_y(north)

    canvas.saveState()
    clipping_path = canvas.beginPath()
    clipping_path.rect(map_left, map_bottom, map_width, map_height)
    canvas.clipPath(clipping_path, stroke=0, fill=0)
    boundary_path = canvas.beginPath()
    for feature in boundary_collection["features"]:
        geometry = feature["geometry"]
        polygons = (
            geometry["coordinates"]
            if geometry["type"] == "MultiPolygon"
            else [geometry["coordinates"]]
        )
        for polygon in polygons:
            for ring in polygon:
                first_x = map_left + (ring[0][0] - west) / (east - west) * map_width
                first_y = map_bottom + (
                    (_web_mercator_y(ring[0][1]) - south_y) / (north_y - south_y) * map_height
                )
                boundary_path.moveTo(first_x, first_y)
                for longitude, latitude in ring[1:]:
                    x = map_left + (longitude - west) / (east - west) * map_width
                    y = map_bottom + (
                        (_web_mercator_y(latitude) - south_y) / (north_y - south_y) * map_height
                    )
                    boundary_path.lineTo(x, y)
                boundary_path.close()
    canvas.setStrokeColor(HexColor("#46566B"))
    canvas.setLineWidth(0.8)
    canvas.setDash(5, 3)
    canvas.drawPath(boundary_path, fill=0, stroke=1)
    canvas.restoreState()

    if all_points:
        outside = [
            point
            for point in all_points
            if not west <= point[0] <= east or not south <= point[1] <= north
        ]
        if outside:
            raise ValueError(f"PDF basemap bounds do not cover {len(outside)} network coordinates")

        canvas.saveState()
        clipping_path = canvas.beginPath()
        clipping_path.rect(map_left, map_bottom, map_width, map_height)
        canvas.clipPath(clipping_path, stroke=0, fill=0)
        line_widths = {
            "c-road-served": 1.3,
            "c-road-no-bus": 1.1,
            "b-road-served": 1.7,
            "b-road-no-bus": 1.4,
            "unclassified-served": 1.3,
            "a-road": 2.1,
            "mrn": 2.8,
            "motorway": 3.4,
        }
        for category in (
            "c-road-no-bus",
            "c-road-served",
            "b-road-no-bus",
            "b-road-served",
            "unclassified-served",
            "a-road",
            "mrn",
            "motorway",
        ):
            path = canvas.beginPath()
            for line in lines_by_category[category]:
                if len(line) < 2:
                    continue
                first_x = map_left + (line[0][0] - west) / (east - west) * map_width
                first_y = (
                    map_bottom
                    + (_web_mercator_y(line[0][1]) - south_y) / (north_y - south_y) * map_height
                )
                path.moveTo(first_x, first_y)
                for longitude, latitude in line[1:]:
                    x = map_left + (longitude - west) / (east - west) * map_width
                    y = (
                        map_bottom
                        + (_web_mercator_y(latitude) - south_y) / (north_y - south_y) * map_height
                    )
                    path.lineTo(x, y)
            canvas.setStrokeColor(HexColor(MAP_COLOURS[category]))
            canvas.setLineWidth(line_widths[category])
            canvas.setLineCap(1)
            canvas.setLineJoin(1)
            dash_array = MAP_DASH_ARRAYS[category]
            if dash_array is None:
                canvas.setDash()
            else:
                canvas.setDash(*(float(value) for value in dash_array.split()))
            canvas.drawPath(path, fill=0, stroke=1)
        canvas.setDash()
        canvas.restoreState()

    canvas.setStrokeColor(HexColor("#172133"))
    canvas.setFillColor(HexColor("#172133"))
    north_x = map_left + 32
    north_y = page_height - map_bottom - 42
    canvas.setFont("Helvetica-Bold", 16)
    canvas.drawCentredString(north_x, north_y + 30, "N")
    canvas.setLineWidth(2)
    canvas.line(north_x, north_y - 18, north_x, north_y + 20)
    arrow = canvas.beginPath()
    arrow.moveTo(north_x, north_y + 22)
    arrow.lineTo(north_x - 7, north_y + 9)
    arrow.lineTo(north_x + 7, north_y + 9)
    arrow.close()
    canvas.drawPath(arrow, fill=1, stroke=0)

    legend_width = 650.0
    legend_height = 450.0
    legend_left = page_width - margin - legend_width
    legend_bottom = page_height - margin - legend_height
    canvas.setFillColor(HexColor("#FFFFFF"))
    canvas.setStrokeColor(HexColor("#172133"))
    canvas.setLineWidth(1.4)
    canvas.roundRect(legend_left, legend_bottom, legend_width, legend_height, 12, fill=1, stroke=1)

    title = _ascii_hyphens(area["name"].split(" — ", 1)[0])
    canvas.setFillColor(HexColor("#172133"))
    canvas.setFont("Helvetica-Bold", 21)
    canvas.drawString(
        legend_left + 24, legend_bottom + legend_height - 36, f"{title} - Reviewable KRN"
    )
    canvas.setFont("Helvetica", 11)
    canvas.drawString(
        legend_left + 24,
        legend_bottom + legend_height - 54,
        _ascii_hyphens(
            f"Scheduled bus evidence service date: {snapshot.get('service_date', snapshot.get('evidence_date', 'not declared'))}"
        ),
    )

    category_labels = {
        "mrn": "MRN",
        "a-road": "Other A roads",
        "b-road-served": "B roads - current scheduled bus service",
        "b-road-no-bus": "B roads - no confirmed current scheduled bus service",
        "c-road-served": "C roads - current scheduled bus service",
        "c-road-no-bus": "C roads - no confirmed current scheduled bus service",
        "unclassified-served": "Bus-qualified Unclassified roads",
        "motorway": "Motorways - Excluded from KRN",
    }
    row_y = legend_bottom + legend_height - 88
    for category in (
        "mrn",
        "a-road",
        "b-road-served",
        "b-road-no-bus",
        "c-road-served",
        "c-road-no-bus",
        "unclassified-served",
        "motorway",
    ):
        canvas.setStrokeColor(HexColor(MAP_COLOURS[category]))
        canvas.setLineWidth(5)
        canvas.setLineCap(1)
        dash_array = MAP_DASH_ARRAYS[category]
        if dash_array is None:
            canvas.setDash()
        else:
            canvas.setDash(*(float(value) for value in dash_array.split()))
        canvas.line(legend_left + 24, row_y - 2, legend_left + 62, row_y - 2)
        canvas.setDash()
        canvas.setFillColor(HexColor("#172133"))
        canvas.setFont("Helvetica", 13)
        canvas.drawString(legend_left + 76, row_y - 7, category_labels[category])
        canvas.setFont("Helvetica-Bold", 13)
        canvas.drawRightString(
            legend_left + legend_width - 24,
            row_y - 7,
            f"{category_feature_counts[category]:,}",
        )
        row_y -= 31

    canvas.setStrokeColor(HexColor("#CCD3DC"))
    canvas.line(legend_left + 24, row_y + 6, legend_left + legend_width - 24, row_y + 6)
    canvas.setFillColor(HexColor("#303846"))
    canvas.setFont("Helvetica", 10)
    canvas.drawString(
        legend_left + 24,
        row_y - 14,
        "A37 is a provisional MRN road-number proxy; the cited study says only parts are MRN.",
    )
    canvas.drawString(
        legend_left + 24, row_y - 31, "Experimental demonstrator - not an adopted KRN."
    )
    os_attribution = next(
        (
            source["attribution"]
            for source in snapshot["sources"]
            if "OS data" in source.get("attribution", "")
        ),
        "Source attribution: see provenance.json",
    )
    canvas.setFont("Helvetica", 8.5)
    canvas.drawString(legend_left + 24, row_y - 52, _ascii_hyphens(os_attribution))
    canvas.drawString(
        legend_left + 24,
        row_y - 69,
        _ascii_hyphens(basemap["attribution"]),
    )
    canvas.drawString(
        legend_left + 24,
        row_y - 86,
        f"Basemap terms: {basemap['openstreetmap_copyright_url']}",
    )
    canvas.drawString(
        legend_left + 24,
        row_y - 103,
        _ascii_hyphens(f"Governed boundary: {boundary['attribution']}"),
    )

    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def _review_map_html(
    area: dict[str, Any],
    snapshot: dict[str, Any],
    network: dict[str, Any],
    boundary: dict[str, Any],
    boundary_collection: dict[str, Any],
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
    sources += (
        f"<li><strong>Governed area boundary</strong> — {html.escape(boundary['licence'])}; "
        f'<a href="{html.escape(boundary["source_url"], quote=True)}">source</a> '
        f"({boundary['geometry_byte_size']} bytes). {html.escape(boundary['attribution'])}</li>"
    )
    layer_definitions = [
        {
            "key": "mrn",
            "label": "Major Road Network (provisional A37 proxy)",
            "decision": "included",
            "network_tier": "mrn",
            "bus_layer": None,
            "reason": None,
            "exclude_reason": None,
            "colour": MAP_COLOURS["mrn"],
            "dash_array": MAP_DASH_ARRAYS["mrn"],
            "default_visible": True,
        },
        {
            "key": "a-road",
            "label": "Other A roads",
            "decision": "included",
            "network_tier": "a-road",
            "bus_layer": None,
            "reason": None,
            "exclude_reason": None,
            "colour": MAP_COLOURS["a-road"],
            "dash_array": MAP_DASH_ARRAYS["a-road"],
            "default_visible": True,
        },
        {
            "key": "b-road-served",
            "label": "B roads — current scheduled bus service",
            "decision": "included",
            "network_tier": "b-road",
            "bus_layer": "b-road-served",
            "reason": None,
            "exclude_reason": None,
            "colour": MAP_COLOURS["b-road-served"],
            "dash_array": MAP_DASH_ARRAYS["b-road-served"],
            "default_visible": True,
        },
        {
            "key": "b-road-no-bus",
            "label": "B roads — no confirmed current scheduled bus service",
            "decision": "excluded",
            "network_tier": None,
            "bus_layer": "b-road-no-bus",
            "reason": "no-confirmed-current-scheduled-bus-service",
            "exclude_reason": None,
            "colour": MAP_COLOURS["b-road-no-bus"],
            "dash_array": MAP_DASH_ARRAYS["b-road-no-bus"],
            "default_visible": True,
        },
        {
            "key": "c-road-served",
            "label": "C roads — current scheduled bus service",
            "decision": "included",
            "network_tier": "c-road",
            "bus_layer": "c-road-served",
            "reason": None,
            "exclude_reason": None,
            "colour": MAP_COLOURS["c-road-served"],
            "dash_array": MAP_DASH_ARRAYS["c-road-served"],
            "default_visible": True,
        },
        {
            "key": "c-road-no-bus",
            "label": "C roads — no confirmed current scheduled bus service",
            "decision": "excluded",
            "network_tier": None,
            "bus_layer": "c-road-no-bus",
            "reason": "no-confirmed-current-scheduled-bus-service",
            "exclude_reason": None,
            "colour": MAP_COLOURS["c-road-no-bus"],
            "dash_array": MAP_DASH_ARRAYS["c-road-no-bus"],
            "default_visible": True,
        },
        {
            "key": "unclassified-served",
            "label": "Bus-qualified Unclassified roads",
            "decision": "included",
            "network_tier": "unclassified",
            "bus_layer": "unclassified-served",
            "reason": None,
            "exclude_reason": None,
            "colour": MAP_COLOURS["unclassified-served"],
            "dash_array": MAP_DASH_ARRAYS["unclassified-served"],
            "default_visible": True,
        },
        {
            "key": "motorway",
            "label": "Motorways — excluded from KRN",
            "decision": "excluded",
            "network_tier": "motorway",
            "bus_layer": None,
            "reason": "strategic-road-network",
            "exclude_reason": None,
            "colour": MAP_COLOURS["motorway"],
            "dash_array": MAP_DASH_ARRAYS["motorway"],
            "default_visible": True,
        },
        {
            "key": "other-excluded",
            "label": "Other exclusions (review)",
            "decision": "excluded",
            "network_tier": None,
            "bus_layer": None,
            "reason": None,
            "exclude_reason": "strategic-road-network",
            "colour": "#5C6370",
            "dash_array": MAP_DASH_ARRAYS["other-excluded"],
            "default_visible": False,
        },
        {
            "key": "evidence-gap",
            "label": "Evidence Gaps (review)",
            "decision": "evidence_gap",
            "network_tier": None,
            "bus_layer": None,
            "reason": None,
            "exclude_reason": None,
            "colour": "#7A5C00",
            "dash_array": MAP_DASH_ARRAYS["evidence-gap"],
            "default_visible": False,
        },
    ]

    def matches(feature: dict[str, Any], definition: dict[str, Any]) -> bool:
        properties = feature["properties"]
        if properties["decision"] != definition["decision"]:
            return False
        network_tier = definition["network_tier"]
        if network_tier is not None and properties.get("network_tier") != network_tier:
            return False
        if "bus_layer" in definition:
            bus_layer = definition["bus_layer"]
            observed_bus_layer = properties.get("bus_layer")
            if bus_layer is None:
                if observed_bus_layer is not None:
                    return False
            elif observed_bus_layer != bus_layer:
                return False
        reason = definition["reason"]
        if reason is not None and properties["reason"] != reason:
            return False
        exclude_reason = definition["exclude_reason"]
        return exclude_reason is None or properties["reason"] != exclude_reason

    for definition in layer_definitions:
        if definition.get("data_source") == "bus-routes":
            continue
        clipped_length_km = sum(
            _geodesic_length_km(feature["geometry"])
            for feature in network["features"]
            if matches(feature, definition)
        )
        definition["label"] = f"{definition['label']} ({clipped_length_km:.1f} km)"

    route_overlay = (snapshot.get("bus_evidence") or {}).get("route_overlay")
    if route_overlay:
        service_date = snapshot.get("service_date", snapshot.get("evidence_date", "not declared"))
        layer_definitions.append(
            {
                "key": "scheduled-bus-routes",
                "label": f"Scheduled bus routes — {service_date}",
                "data_source": "bus-routes",
                "path": f"../{Path(str(route_overlay['path'])).as_posix()}",
                "decision": None,
                "network_tier": None,
                "bus_layer": None,
                "reason": None,
                "exclude_reason": None,
                "colour": "#D12C75",
                "dash_array": None,
                "default_visible": False,
            }
        )
    layer_data = json.dumps(layer_definitions, separators=(",", ":"), ensure_ascii=False).replace(
        "</", "<\\/"
    )
    data = json.dumps(network, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    boundary_data = json.dumps(
        boundary_collection, separators=(",", ":"), ensure_ascii=False
    ).replace("</", "<\\/")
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
    .layer-selector {{ display: grid; gap: .15rem; }}
    .layer-option {{ display: grid; grid-template-columns: auto 1.5rem minmax(0, 1fr); align-items: center; gap: .45rem; padding: .25rem 0; cursor: pointer; }}
    .layer-option input {{ width: 1rem; height: 1rem; margin: 0; }}
    .layer-option span:last-child {{ overflow-wrap: anywhere; }}
    .layer-swatch {{ display: inline-block; width: 1.5rem; height: 0; border-radius: .1rem; }}
    .layer-error {{ min-height: 1.5rem; color: #a61b1b; font-weight: 600; }}
    ul {{ padding-left: 1.2rem; }} .downloads a {{ margin-right: .8rem; }}
    .disclaimer {{ padding: .7rem; border-left: .3rem solid #d29a00; background: #fff8df; }}
    footer {{ padding: .8rem 1.5rem; color: #4a5565; }}
    @media (max-width: 760px) {{
      html, body {{ height: auto; }} body {{ display: block; overflow: auto; }}
      main {{ grid-template-columns: 1fr; }} aside {{ overflow: visible; }} #map {{ min-height: 58vh; height: 58vh; }}
    }}
  </style>
</head>
<body>
  <header><h1>{title}: Reviewable KRN</h1><p>Inspectable compilation of road classification and dated scheduled-bus evidence (service date {html.escape(str(snapshot.get("service_date", snapshot.get("evidence_date", "not declared"))))}).</p></header>
  <main>
    <aside>
      <div class="counts" aria-label="Compilation result counts">
        <div class="count included">{counts["included"]} included</div>
        <div class="count excluded">{counts["excluded"]} excluded</div>
        <div class="count evidence-gap">{counts["evidence_gap"]} evidence gap</div>
      </div>
      <h2>Rule</h2>
      <p class="rule-summary">MRN and all A roads qualify; motorways are shown separately and
      excluded. B, C and Unclassified roads qualify only where a fixed-route scheduled bus shape is
      confirmed on <strong>{html.escape(str(snapshot.get("service_date", snapshot.get("evidence_date", "not declared"))))}</strong>.
      Solid B/C lines are confirmed; dashed lines mean no confirmed service.</p>
      <h2>Layers</h2>
      <div id="layer-selector" class="layer-selector" role="group" aria-label="Map layers"></div>
      <p id="layer-error" class="layer-error" role="status" aria-live="polite"></p>
      <h2>Downloads</h2>
      <p class="downloads"><a href="../network.geojson" download>GeoJSON</a>
      <a href="../provenance.json" download>Provenance</a>
      <a href="../review-report.pdf" download>PDF map</a></p>
      <h2>Evidence sources</h2><ul>{sources}</ul>
      <h2>Important limitation</h2><p class="disclaimer">{disclaimer}</p>
    </aside>
    <div id="map" aria-label="Interactive map of compilation results"></div>
  </main>
  <footer>Generated deterministically by agentic-krn-compiler {__version__}.</footer>
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
          integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
  <script id="network-data" type="application/json">{data}</script>
  <script id="boundary-data" type="application/json">{boundary_data}</script>
  <script id="layer-definitions" type="application/json">{layer_data}</script>
  <script>
    const data = JSON.parse(document.getElementById('network-data').textContent);
    const governedBoundary = JSON.parse(document.getElementById('boundary-data').textContent);
    const layerDefinitions = JSON.parse(document.getElementById('layer-definitions').textContent);
    const map = L.map('map');
    L.tileLayer('https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
      maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'
    }}).addTo(map);
    const boundaryLayer = L.geoJSON(governedBoundary, {{
      style: {{color: '#46566B', weight: 2, opacity: .8, fill: false, dashArray: '6 4'}},
      interactive: false
    }}).addTo(map);
    const matches = (feature, definition) =>
      feature.properties.decision === definition.decision &&
      (definition.network_tier === null || feature.properties.network_tier === definition.network_tier) &&
      (definition.bus_layer === undefined ||
        (definition.bus_layer === null
          ? feature.properties.bus_layer === null || feature.properties.bus_layer === undefined
          : feature.properties.bus_layer === definition.bus_layer)) &&
      (definition.reason === null || feature.properties.reason === definition.reason) &&
      (definition.exclude_reason === null || feature.properties.reason !== definition.exclude_reason);
    const tierLabels = {{mrn:'Major Road Network', 'a-road':'Other A road', motorway:'Motorway',
                        'b-road':'B road', 'c-road':'C road', 'unclassified':'Unclassified'}};
    const selector = document.getElementById('layer-selector');
    const layerError = document.getElementById('layer-error');
    const escapeHtml = value => String(value).replace(/[&<>\"']/g, character =>
      ({{'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',"'":'&#39;'}}[character]));
    for (const definition of layerDefinitions) {{
      if (definition.data_source === 'bus-routes') {{
        let routeLayer = null;
        let routeDataPromise = null;
        const option = document.createElement('label');
        option.className = 'layer-option';
        const input = document.createElement('input');
        input.type = 'checkbox';
        input.checked = false;
        input.dataset.layerKey = definition.key;
        const swatch = document.createElement('span');
        swatch.className = 'layer-swatch';
        swatch.setAttribute('aria-hidden', 'true');
        swatch.style.borderTop = `.25rem solid ${{definition.colour}}`;
        const label = document.createElement('span');
        label.textContent = definition.label;
        option.append(input, swatch, label);
        selector.append(option);
        input.addEventListener('change', async () => {{
          layerError.textContent = '';
          if (!input.checked) {{
            if (routeLayer) map.removeLayer(routeLayer);
            return;
          }}
          try {{
            if (routeLayer) {{
              routeLayer.addTo(map);
              return;
            }}
            routeDataPromise ||= fetch(definition.path).then(response => {{
              if (!response.ok) throw new Error(`HTTP ${{response.status}}`);
              return response.json();
            }});
            const routeData = await routeDataPromise;
            if (!input.checked) return;
            routeLayer = L.geoJSON(routeData, {{
              style: {{color: definition.colour, weight: 4, opacity: .9}},
              onEachFeature: (feature, featureLayer) => {{
                const properties = feature.properties || {{}};
                const names = (properties.route_short_names || []).map(escapeHtml).join(', ') || 'not recorded';
                const ids = (properties.route_ids || []).map(escapeHtml).join(', ') || 'not recorded';
                featureLayer.bindPopup(`<strong>Scheduled bus route</strong><br>` +
                  `Route names: ${{names}}<br>Route IDs: ${{ids}}<br>` +
                  `Shape: ${{escapeHtml(properties.shape_id || feature.id)}}<br>` +
                  `Service date: ${{escapeHtml(properties.service_date || 'not declared')}}<br>` +
                  `Source: ${{escapeHtml(properties.source_id || 'not recorded')}}`);
              }}
            }});
            routeLayer.addTo(map);
          }} catch (error) {{
            input.checked = false;
            layerError.textContent = `Scheduled bus route overlay unavailable: ${{error.message}}`;
          }}
        }});
        continue;
      }}
      const layer = L.geoJSON(data, {{
        filter: feature => matches(feature, definition),
        style: {{color: definition.colour, weight: definition.decision === 'included' ? 5 : 4,
                opacity: definition.key === 'other-excluded' ? .7 : .95,
                dashArray: definition.dash_array}},
        onEachFeature: (feature, featureLayer) => {{
          const properties = feature.properties;
          const status = properties.decision === 'included' ? 'Included in KRN' :
            properties.reason === 'strategic-road-network' ?
              'Excluded from KRN — Strategic Road Network' :
              properties.decision === 'evidence_gap' ? 'Evidence Gap' : 'Excluded from KRN';
          const scheduledRoutes = Array.isArray(properties.scheduled_bus_routes) &&
            properties.scheduled_bus_routes.length ? properties.scheduled_bus_routes.join(', ') :
            'none confirmed';
          const evidenceMatches = Array.isArray(properties.bus_evidence_matches) ?
            properties.bus_evidence_matches.map(match => [
              match.route_short_name,
              match.route_id,
              `shape ${{match.shape_id}}`
            ].filter(Boolean).join(' / ')).join('; ') : '';
          featureLayer.bindPopup(`<strong>${{properties.name || feature.id}}</strong><br>` +
            `${{feature.id}}<br>${{status}}<br>Network tier: ` +
            `${{tierLabels[properties.network_tier] || 'not in KRN'}}<br>` +
            `Bus service: ${{properties.bus_service_status}}<br>` +
            `Service date: ${{properties.service_date || 'not declared'}}<br>` +
            `Scheduled bus routes: ${{scheduledRoutes}}<br>` +
            `Bus evidence matches: ${{evidenceMatches || 'none confirmed'}}<br>` +
            `Bus match diagnostic: ${{properties.bus_match_diagnostic || 'not recorded'}}<br>` +
            `Reason: ${{properties.reason}}`);
        }}
      }});
      const option = document.createElement('label');
      option.className = 'layer-option';
      const input = document.createElement('input');
      input.type = 'checkbox';
      input.checked = definition.default_visible;
      input.dataset.layerKey = definition.key;
      input.addEventListener('change', () => {{
        if (input.checked) layer.addTo(map); else map.removeLayer(layer);
      }});
      const swatch = document.createElement('span');
      swatch.className = 'layer-swatch';
      swatch.setAttribute('aria-hidden', 'true');
      swatch.style.borderTop = `.25rem ${{definition.dash_array ? 'dashed' : 'solid'}} ${{definition.colour}}`;
      const label = document.createElement('span');
      label.textContent = definition.label;
      option.append(input, swatch, label);
      selector.append(option);
      if (definition.default_visible) layer.addTo(map);
    }}
    const bounds = boundaryLayer.getBounds();
    if (bounds.isValid()) map.fitBounds(bounds.pad(.08)); else map.setView([51.45,-2.6], 10);
  </script>
</body>
</html>
"""


def _compile(area_path: Path, output: Path) -> None:
    area_bytes = area_path.read_bytes()
    area = json.loads(area_bytes)
    boundary, boundary_config_sha, boundary_collection, boundary_geometry_sha, governed_union = (
        _load_boundary(area_path, area)
    )
    basemap, basemap_config_sha, basemap_image_bytes = _load_pdf_basemap(area_path, area)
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
    governed_inner = governed_union.buffer(-1e-9)
    bus_route_overlay = _load_bus_route_overlay(
        snapshot_path, snapshot, governed_union, governed_inner
    )
    features = []
    service_date = snapshot.get("service_date", snapshot.get("evidence_date"))
    for source_feature in snapshot["road_sections"]["features"]:
        features.extend(
            _clipped_features(
                source_feature,
                governed_union,
                governed_inner,
                service_date,
                "service_date" in snapshot or "bus_evidence" in snapshot,
            )
        )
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
    bus_route_bytes = None
    bus_route_relative_path = None
    if bus_route_overlay is not None:
        _, bus_route_bytes, bus_route_relative_path = bus_route_overlay
        bus_route_output = output / bus_route_relative_path
        bus_route_output.parent.mkdir(parents=True, exist_ok=True)
        bus_route_output.write_bytes(bus_route_bytes)
    pdf_bytes = _review_report_pdf(
        area,
        snapshot,
        network,
        boundary,
        boundary_collection,
        basemap,
        basemap_image_bytes,
    )
    (output / "review-report.pdf").write_bytes(pdf_bytes)
    index = _review_map_html(area, snapshot, network, boundary, boundary_collection)
    (review_map / "index.html").write_text(index)
    provenance = {
        "schema_version": 1,
        "compiler": {"name": "agentic-krn-compiler", "version": __version__},
        "area": {
            "id": area["area_id"],
            "name": area["name"],
            "authorities": area["authorities"],
            "boundary": {
                **boundary,
                "config_sha256": boundary_config_sha,
                "geometry_sha256": boundary_geometry_sha,
            },
        },
        "evidence": {
            "captured_at": snapshot["captured_at"],
            "evidence_date": snapshot.get("evidence_date", snapshot.get("service_date")),
            "service_date": snapshot.get("service_date", snapshot.get("evidence_date")),
            "bus_evidence": snapshot.get("bus_evidence"),
            "sources": snapshot["sources"],
            "method": snapshot.get("method"),
        },
        "pdf_basemap": {
            **basemap,
            "config_sha256": basemap_config_sha,
        },
        "inputs": {
            "area_definition_sha256": _sha256(area_bytes),
            "evidence_snapshot_sha256": actual_snapshot_sha,
            "evidence_snapshot_id": snapshot["snapshot_id"],
            "pdf_basemap_config_sha256": basemap_config_sha,
            "area_boundary_config_sha256": boundary_config_sha,
            "area_boundary_geometry_sha256": boundary_geometry_sha,
        },
        "result_counts": {
            "total": len(features),
            "included": sum(f["properties"]["decision"] == "included" for f in features),
            "excluded": sum(f["properties"]["decision"] == "excluded" for f in features),
            "evidence_gap": sum(f["properties"]["decision"] == "evidence_gap" for f in features),
        },
        "artifacts": {
            "network.geojson": _sha256(network_bytes),
            "review-report.pdf": _sha256(pdf_bytes),
        },
    }
    if bus_route_bytes is not None and bus_route_relative_path is not None:
        provenance["artifacts"][bus_route_relative_path] = _sha256(bus_route_bytes)
        provenance["evidence"]["bus_evidence"] = {
            **(provenance["evidence"].get("bus_evidence") or {}),
            "compiled_route_overlay": {
                "path": bus_route_relative_path,
                "sha256": _sha256(bus_route_bytes),
                "byte_size": len(bus_route_bytes),
                "feature_count": len(bus_route_overlay[0]["features"]),
            },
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
