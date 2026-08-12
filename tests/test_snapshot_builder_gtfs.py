import csv
import hashlib
import importlib.util
import json
import subprocess
import zipfile
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic"


def _builder_module():
    spec = importlib.util.spec_from_file_location(
        "build_weca_snapshot", Path("scripts/build_weca_snapshot.py")
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _write_gtfs(path: Path) -> None:
    tables = {
        "agency.txt": [
            {
                "agency_id": "A",
                "agency_name": "Test Bus",
                "agency_url": "https://example.test",
                "agency_timezone": "Europe/London",
            }
        ],
        "routes.txt": [
            {"route_id": "R-B", "agency_id": "A", "route_short_name": "B1", "route_type": "3"},
            {"route_id": "R-C", "agency_id": "A", "route_short_name": "C1", "route_type": "3"},
            {"route_id": "R-522", "agency_id": "A", "route_short_name": "522", "route_type": "3"},
        ],
        "calendar.txt": [
            {
                "service_id": "S",
                "monday": "1",
                "tuesday": "1",
                "wednesday": "1",
                "thursday": "1",
                "friday": "1",
                "saturday": "1",
                "sunday": "1",
                "start_date": "20260101",
                "end_date": "20271231",
            }
        ],
        "calendar_dates.txt": [],
        "trips.txt": [
            {"route_id": "R-B", "service_id": "S", "trip_id": "T-B", "shape_id": "SH-B"},
            {"route_id": "R-C", "service_id": "S", "trip_id": "T-C", "shape_id": "SH-C"},
            {"route_id": "R-522", "service_id": "S", "trip_id": "T-522", "shape_id": "SH-522"},
        ],
        "shapes.txt": [
            {
                "shape_id": "SH-B",
                "shape_pt_lat": "51.4500",
                "shape_pt_lon": "-2.6100",
                "shape_pt_sequence": "1",
            },
            {
                "shape_id": "SH-B",
                "shape_pt_lat": "51.4500",
                "shape_pt_lon": "-2.6000",
                "shape_pt_sequence": "2",
            },
            {
                "shape_id": "SH-B",
                "shape_pt_lat": "51.4500",
                "shape_pt_lon": "-2.5900",
                "shape_pt_sequence": "3",
            },
            {
                "shape_id": "SH-C",
                "shape_pt_lat": "51.4510",
                "shape_pt_lon": "-2.6100",
                "shape_pt_sequence": "1",
            },
            {
                "shape_id": "SH-C",
                "shape_pt_lat": "51.4510",
                "shape_pt_lon": "-2.6000",
                "shape_pt_sequence": "2",
            },
            {
                "shape_id": "SH-522",
                "shape_pt_lat": "51.4501",
                "shape_pt_lon": "-2.6100",
                "shape_pt_sequence": "1",
            },
            {
                "shape_id": "SH-522",
                "shape_pt_lat": "51.4501",
                "shape_pt_lon": "-2.6000",
                "shape_pt_sequence": "2",
            },
            {
                "shape_id": "SH-522",
                "shape_pt_lat": "51.4501",
                "shape_pt_lon": "-2.5900",
                "shape_pt_sequence": "3",
            },
        ],
        "stops.txt": [
            {
                "stop_id": "STOP-NEAR",
                "stop_name": "Near quiet road",
                "stop_lat": "51.4520",
                "stop_lon": "-2.6050",
            }
        ],
        "stop_times.txt": [
            {
                "trip_id": "T-B",
                "arrival_time": "08:00:00",
                "departure_time": "08:00:00",
                "stop_id": "STOP-NEAR",
                "stop_sequence": "1",
            },
            {
                "trip_id": "T-C",
                "arrival_time": "09:00:00",
                "departure_time": "09:00:00",
                "stop_id": "STOP-NEAR",
                "stop_sequence": "1",
            },
        ],
        "feed_info.txt": [
            {
                "feed_publisher_name": "BODS",
                "feed_publisher_url": "https://www.bus-data.dft.gov.uk/",
                "feed_version": "test-v1",
                "feed_start_date": "20260101",
                "feed_end_date": "20271231",
            }
        ],
    }
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, rows in tables.items():
            if not rows:
                archive.writestr(name, "")
                continue
            payload = __import__("io").StringIO()
            writer = csv.DictWriter(payload, fieldnames=rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            archive.writestr(name, payload.getvalue())


def test_snapshot_builder_qualifies_only_shape_matched_roads_on_service_date(
    tmp_path: Path,
) -> None:
    roads = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": "b",
                "properties": {
                    "name_1": "B shape road",
                    "id": "b",
                    "road_classification": "B Road",
                },
                "geometry": {"type": "LineString", "coordinates": [[-2.61, 51.45], [-2.60, 51.45]]},
            },
            {
                "type": "Feature",
                "id": "b2",
                "properties": {
                    "name_1": "B shape road continuation",
                    "id": "b2",
                    "road_classification": "B Road",
                },
                "geometry": {"type": "LineString", "coordinates": [[-2.60, 51.45], [-2.59, 51.45]]},
            },
            {
                "type": "Feature",
                "id": "b-unmatched",
                "properties": {
                    "name_1": "B road without confirmed service",
                    "id": "b-unmatched",
                    "road_classification": "B Road",
                },
                "geometry": {"type": "LineString", "coordinates": [[-2.61, 51.47], [-2.60, 51.47]]},
            },
            {
                "type": "Feature",
                "id": "c",
                "properties": {
                    "name_1": "C shape road",
                    "id": "c",
                    "road_classification": "Classified Unnumbered",
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[-2.61, 51.451], [-2.60, 51.451]],
                },
            },
            {
                "type": "Feature",
                "id": "u",
                "properties": {
                    "name_1": "Quiet unclassified",
                    "id": "u",
                    "road_classification": "Unclassified",
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[-2.61, 51.452], [-2.60, 51.452]],
                },
            },
        ],
    }
    open_roads = tmp_path / "roads.geojson"
    open_roads.write_text(json.dumps(roads))
    boundaries = tmp_path / "boundaries.geojson"
    boundary_names = [
        ("Bath and North East Somerset", "E06000022"),
        ("Bristol", "E06000023"),
        ("North Somerset", "E06000024"),
        ("South Gloucestershire", "E06000025"),
    ]
    boundaries.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"name": name, "code": code},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [-2.7, 51.4],
                                    [-2.4, 51.4],
                                    [-2.4, 51.5],
                                    [-2.7, 51.5],
                                    [-2.7, 51.4],
                                ]
                            ],
                        },
                    }
                    for name, code in boundary_names
                ],
            }
        )
    )
    gtfs = tmp_path / "gtfs.zip"
    _write_gtfs(gtfs)
    output = tmp_path / "evidence"
    result = subprocess.run(
        [
            "python",
            "scripts/build_weca_snapshot.py",
            "--open-roads",
            str(open_roads),
            "--boundaries",
            str(boundaries),
            "--srn-policy",
            str(Path("examples/weca/source/weca-srn-policy.json")),
            "--pdf-basemap-config",
            str(FIXTURE / "pdf-basemap.json"),
            "--bods-gtfs",
            str(gtfs),
            "--service-date",
            "2026-08-12",
            "--output",
            str(output),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    snapshot = json.loads((output / "snapshot.json").read_text())
    props = {
        feature["id"]: feature["properties"] for feature in snapshot["road_sections"]["features"]
    }
    assert props["b"]["current_scheduled_bus_service"] is True
    assert props["b2"]["current_scheduled_bus_service"] is True
    assert props["c"]["current_scheduled_bus_service"] is True
    assert props["b"]["scheduled_bus_routes"] == ["522", "B1"]
    assert props["b"]["bus_evidence_matches"] == [
        {
            "route_id": "R-522",
            "route_short_name": "522",
            "shape_id": "SH-522",
            "sample_distances_metres": [11.054, 11.054, 11.054, 11.054, 11.054],
            "max_sample_distance_metres": 11.054,
            "sample_hits": 5,
        },
        {
            "route_id": "R-B",
            "route_short_name": "B1",
            "shape_id": "SH-B",
            "sample_distances_metres": [0.0, 0.0, 0.0, 0.0, 0.0],
            "max_sample_distance_metres": 0.0,
            "sample_hits": 5,
        },
    ]
    assert props["b-unmatched"]["current_scheduled_bus_service"] is False
    assert props["b-unmatched"]["scheduled_bus_routes"] == []
    assert props["b-unmatched"]["bus_evidence_matches"] == []
    assert props["b-unmatched"]["bus_match_status"] == "not_confirmed"
    assert props["b-unmatched"]["bus_match_diagnostic"] == (
        "no active route_type=3 GTFS shape matched on service date"
    )
    assert "u" not in props
    assert snapshot["service_date"] == "2026-08-12"
    assert snapshot["bus_evidence"]["matching"] == {
        "minimum_coverage": 0.6,
        "matched_road_count": 3,
        "sample_count": 5,
        "tolerance_metres": 40.0,
    }
    assert snapshot["bus_evidence"]["feed_sha256"] == hashlib.sha256(gtfs.read_bytes()).hexdigest()
    route_overlay = output / "bus-routes.geojson"
    assert route_overlay.is_file()
    route_geojson = json.loads(route_overlay.read_text())
    assert route_geojson["type"] == "FeatureCollection"
    assert (
        len(route_geojson["features"]) == snapshot["bus_evidence"]["route_overlay"]["feature_count"]
    )
    assert snapshot["bus_evidence"]["route_overlay"] == {
        "path": "bus-routes.geojson",
        "sha256": hashlib.sha256(route_overlay.read_bytes()).hexdigest(),
        "byte_size": route_overlay.stat().st_size,
        "feature_count": 3,
    }
    route_522 = next(feature for feature in route_geojson["features"] if feature["id"] == "SH-522")
    # The scheduled shape remains continuous across the synthetic b -> b2 road split;
    # it is evidence in its own right rather than being inferred from either road match.
    assert route_522["geometry"]["coordinates"] == [
        [-2.61, 51.4501],
        [-2.6, 51.4501],
        [-2.59, 51.4501],
    ]
    route_properties = route_522["properties"]
    assert route_properties["shape_id"] == "SH-522"
    assert route_properties["service_date"] == "2026-08-12"
    assert route_properties["source_id"] == "bods-south-west-gtfs"
    assert route_properties["routes"] == [{"route_id": "R-522", "route_short_name": "522"}]
    assert route_522["geometry"]["type"] == "LineString"


def test_shape_match_keeps_one_lexicographically_first_shape_per_route() -> None:
    builder = _builder_module()
    road = {
        "type": "Feature",
        "id": "road",
        "properties": {"id": "road", "road_classification": "B Road"},
        "geometry": {"type": "LineString", "coordinates": [[-2.61, 51.45], [-2.60, 51.45]]},
    }
    shapes = [
        {
            "shape_id": shape_id,
            "coordinates": [[-2.61, 51.4501], [-2.60, 51.4501]],
            "routes": [{"route_id": "R", "route_short_name": "522"}],
        }
        for shape_id in ("SH-Z", "SH-A")
    ]
    evidence = builder._matched_road_evidence([road], shapes)
    assert [match["shape_id"] for match in evidence["road"]] == ["SH-A"]


def test_shape_match_threshold_accepts_declared_40m_boundary_without_relaxing_coverage() -> None:
    builder = _builder_module()
    road = {
        "type": "Feature",
        "id": "threshold-road",
        "properties": {"id": "threshold-road", "road_classification": "B Road"},
        "geometry": {"type": "LineString", "coordinates": [[-2.61, 51.45], [-2.60, 51.45]]},
    }
    shape = {
        "shape_id": "SH-THRESHOLD",
        "coordinates": [[-2.61, 51.45036], [-2.605, 51.45036], [-2.60, 51.45036]],
        "routes": [{"route_id": "R-THRESHOLD", "route_short_name": "T"}],
    }

    evidence = builder._matched_road_evidence([road], [shape])

    assert evidence["threshold-road"][0]["route_short_name"] == "T"
    assert evidence["threshold-road"][0]["sample_hits"] == 5
    assert evidence["threshold-road"][0]["max_sample_distance_metres"] == 39.794
    just_outside = {
        **shape,
        "shape_id": "SH-OVER",
        "coordinates": [[-2.61, 51.45037], [-2.60, 51.45037]],
    }
    assert builder._matched_road_evidence([road], [just_outside]) == {}
