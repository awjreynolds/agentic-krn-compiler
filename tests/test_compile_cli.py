import hashlib
import itertools
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from pypdf import PdfReader
from shapely.geometry import shape

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic"
WECA_AREA = Path(__file__).parents[1] / "examples" / "weca" / "evidence" / "area.json"


def _write_json(path: Path, value: object) -> str:
    content = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    path.write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def _independent_haversine_length_km(geometry: dict) -> float:
    radius_km = 6371.0088
    total = 0.0
    lines = (
        [geometry["coordinates"]] if geometry["type"] == "LineString" else geometry["coordinates"]
    )
    for line in lines:
        for first, second in itertools.pairwise(line):
            lon1, lat1 = first
            lon2, lat2 = second
            lat1_r, lat2_r = math.radians(lat1), math.radians(lat2)
            delta_lat = lat2_r - lat1_r
            delta_lon = math.radians(lon2 - lon1)
            haversine = (
                math.sin(delta_lat / 2) ** 2
                + math.cos(lat1_r) * math.cos(lat2_r) * math.sin(delta_lon / 2) ** 2
            )
            total += 2 * radius_km * math.asin(math.sqrt(haversine))
    return total


def test_compile_hard_clips_every_section_to_the_governed_boundary(tmp_path: Path) -> None:
    boundary = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "Test Authority", "code": "TEST001"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [-2.62, 51.44],
                            [-2.54, 51.44],
                            [-2.54, 51.46],
                            [-2.62, 51.46],
                            [-2.62, 51.44],
                        ],
                        [
                            [-2.59, 51.447],
                            [-2.57, 51.447],
                            [-2.57, 51.453],
                            [-2.59, 51.453],
                            [-2.59, 51.447],
                        ],
                    ],
                },
            }
        ],
    }
    boundary_sha = _write_json(tmp_path / "boundary.geojson", boundary)
    boundary_config = {
        "schema_version": 1,
        "id": "synthetic-governed-boundary",
        "geometry_path": "boundary.geojson",
        "geometry_sha256": boundary_sha,
        "geometry_byte_size": (tmp_path / "boundary.geojson").stat().st_size,
        "source_url": "https://example.test/boundary",
        "licence": "Test fixture",
        "attribution": "Synthetic governed boundary fixture.",
        "authorities": [{"code": "TEST001", "name": "Test Authority"}],
    }
    boundary_config_sha = _write_json(tmp_path / "boundary.json", boundary_config)
    snapshot = {
        "schema_version": 1,
        "snapshot_id": "hard-boundary-cases-v1",
        "captured_at": "2026-08-12T00:00:00Z",
        "evidence_date": "2026-08-12",
        "sources": [],
        "road_sections": {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "id": "inside",
                    "properties": {
                        "road_classification": "A Road",
                        "strategic_road_network": False,
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[-2.61, 51.445], [-2.60, 51.445]],
                    },
                },
                {
                    "type": "Feature",
                    "id": "outside",
                    "properties": {
                        "road_classification": "B Road",
                        "strategic_road_network": False,
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[-2.70, 51.445], [-2.69, 51.445]],
                    },
                },
                {
                    "type": "Feature",
                    "id": "crossing",
                    "properties": {
                        "road_classification": "B Road",
                        "strategic_road_network": False,
                        "evidence": "retained",
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[-2.63, 51.445], [-2.61, 51.445]],
                    },
                },
                {
                    "type": "Feature",
                    "id": "multiple",
                    "properties": {
                        "road_classification": "C Road",
                        "strategic_road_network": False,
                    },
                    "geometry": {
                        "type": "MultiLineString",
                        "coordinates": [
                            [[-2.61, 51.45], [-2.55, 51.45]],
                            [[-2.60, 51.455], [-2.56, 51.455]],
                        ],
                    },
                },
            ],
        },
    }
    snapshot_sha = _write_json(tmp_path / "snapshot.json", snapshot)
    shutil.copyfile(FIXTURE / "pdf-basemap.json", tmp_path / "pdf-basemap.json")
    shutil.copyfile(FIXTURE / "pdf-basemap.png", tmp_path / "pdf-basemap.png")
    area = {
        "schema_version": 1,
        "area_id": "synthetic-area",
        "name": "Synthetic governed area",
        "authorities": [{"code": "TEST001", "name": "Test Authority"}],
        "boundary": {"config_path": "boundary.json", "config_sha256": boundary_config_sha},
        "evidence_snapshot": {"path": "snapshot.json", "sha256": snapshot_sha},
        "pdf_basemap": {
            "config_path": "pdf-basemap.json",
            "config_sha256": hashlib.sha256(
                (FIXTURE / "pdf-basemap.json").read_bytes()
            ).hexdigest(),
        },
        "disclaimer": "Synthetic fixture.",
    }
    _write_json(tmp_path / "area.json", area)
    output = tmp_path / "output"

    result = subprocess.run(
        ["krn", "compile", str(tmp_path / "area.json"), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    network = json.loads((output / "network.geojson").read_text())
    features = {feature["id"]: feature for feature in network["features"]}
    assert set(features) == {
        "inside",
        "crossing",
        "multiple--fragment-001",
        "multiple--fragment-002",
        "multiple--fragment-003",
    }
    assert features["crossing"]["geometry"]["coordinates"] == [[-2.62, 51.445], [-2.61, 51.445]]
    assert features["crossing"]["properties"]["evidence"] == "retained"
    governed = shape(boundary["features"][0]["geometry"])
    assert all(governed.covers(shape(feature["geometry"])) for feature in features.values())
    assert (
        sum(shape(feature["geometry"]).difference(governed).length for feature in features.values())
        == 0.0
    )


def _contrast_with_white(colour: str) -> float:
    channels = [int(colour[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    luminance = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    return 1.05 / (luminance + 0.05)


def test_compile_classifies_eight_case_snapshot(tmp_path: Path) -> None:
    area = tmp_path / "area.json"
    snapshot = tmp_path / "snapshot.json"
    shutil.copyfile(FIXTURE / "area.json", area)
    shutil.copyfile(FIXTURE / "snapshot.json", snapshot)
    shutil.copyfile(FIXTURE / "pdf-basemap.json", tmp_path / "pdf-basemap.json")
    shutil.copyfile(FIXTURE / "pdf-basemap.png", tmp_path / "pdf-basemap.png")
    shutil.copyfile(FIXTURE / "boundary.json", tmp_path / "boundary.json")
    shutil.copyfile(FIXTURE / "boundary.geojson", tmp_path / "boundary.geojson")
    output = tmp_path / "reviewable-krn"

    result = subprocess.run(
        ["krn", "compile", str(area), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    network = json.loads((output / "network.geojson").read_text())
    observed = {
        feature["id"]: (
            feature["properties"]["decision"],
            feature["properties"]["reason"],
        )
        for feature in network["features"]
    }
    assert observed == {
        "section-a": ("included", "eligible-a-road"),
        "section-b-bus": ("included", "eligible-b-road"),
        "section-b-no-bus": ("included", "eligible-b-road"),
        "section-c-bus": ("included", "eligible-c-road"),
        "section-srn": ("included", "eligible-a-road"),
        "section-a37-osm-trunk": ("included", "eligible-a-road"),
        "section-unclassified": ("excluded", "unclassified-road-out-of-scope"),
        "section-gap": ("evidence_gap", "road-classification-unknown"),
    }
    tiers = {
        feature["id"]: feature["properties"].get("network_tier") for feature in network["features"]
    }
    assert tiers == {
        "section-a": "a-road",
        "section-b-bus": "b-road",
        "section-b-no-bus": "b-road",
        "section-c-bus": "c-road",
        "section-srn": "a-road",
        "section-a37-osm-trunk": "mrn",
        "section-unclassified": None,
        "section-gap": None,
    }
    assert (output / "provenance.json").is_file()
    assert (output / "review-map" / "index.html").is_file()
    assert (output / "review-report.pdf").is_file()


def test_compile_binds_inputs_and_records_literal_result_counts(tmp_path: Path) -> None:
    first_output = tmp_path / "first"
    second_output = tmp_path / "second"
    for output in (first_output, second_output):
        result = subprocess.run(
            ["krn", "compile", str(FIXTURE / "area.json"), "--output", str(output)],
            text=True,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    provenance = json.loads((first_output / "provenance.json").read_text())
    assert provenance["evidence"]["evidence_date"] == "2026-08-11"
    assert provenance["inputs"] == {
        "area_definition_sha256": "e37b74f72127ce7dfb95740ccfb1b72f4a1f568071799bc6c8db97d9610bbcd7",
        "area_boundary_config_sha256": (
            "a5135c2ac23f65b553ad434dae2a7965cbe5e7fb86418f511c79778965c4a742"
        ),
        "area_boundary_geometry_sha256": (
            "70e1b4a3c4864d27f1b743b2c1d2259ffb8dc0e49d0169a22c61e9fd47c00d80"
        ),
        "evidence_snapshot_id": "synthetic-eight-case-v3",
        "evidence_snapshot_sha256": "4730e8be973facb5a4d44aa910af52cb06dd090a62c714c9644761303e110270",
        "pdf_basemap_config_sha256": (
            "dd88bc1644535faa10a46b82d1c05dac3aced825f344f63332cde484ec7b5a0b"
        ),
    }
    assert provenance["pdf_basemap"]["image"] == {
        "byte_size": 11028,
        "height": 446,
        "path": "pdf-basemap.png",
        "sha256": "915999a4662860a1123f3a306decc66548fe1d2a2ea6691420123e45d16fbaa1",
        "width": 640,
    }
    assert provenance["result_counts"] == {
        "total": 8,
        "included": 6,
        "excluded": 1,
        "evidence_gap": 1,
    }
    assert (first_output / "network.geojson").read_bytes() == (
        second_output / "network.geojson"
    ).read_bytes()
    assert (first_output / "provenance.json").read_bytes() == (
        second_output / "provenance.json"
    ).read_bytes()
    assert (first_output / "review-map" / "index.html").read_bytes() == (
        second_output / "review-map" / "index.html"
    ).read_bytes()
    first_pdf = (first_output / "review-report.pdf").read_bytes()
    assert first_pdf.startswith(b"%PDF")
    assert first_pdf == (second_output / "review-report.pdf").read_bytes()
    assert provenance["artifacts"]["review-report.pdf"] == hashlib.sha256(first_pdf).hexdigest()

    reader = PdfReader(first_output / "review-report.pdf")
    assert len(reader.pages) == 1
    page = reader.pages[0]
    assert len(page.images) == 1
    assert page.images[0].image.size == (640, 446)
    width_mm = float(page.mediabox.width) / 72 * 25.4
    height_mm = float(page.mediabox.height) / 72 * 25.4
    assert width_mm == pytest.approx(841, abs=1)
    assert height_mm == pytest.approx(594, abs=1)
    text = page.extract_text()
    assert not any(mark in text for mark in ("—", "–", "‑"))
    for expected in (
        "Reviewable KRN",
        "MRN",
        "Other A roads",
        "B roads",
        "C roads",
        "Motorways - Excluded from KRN",
        "A37 is a provisional MRN road-number proxy",
        "Experimental demonstrator - not an adopted KRN.",
        "Contains OS data © Crown copyright and database right 2026",
        "Synthetic fixture basemap - generated for compiler tests.",
        "https://www.openstreetmap.org/copyright",
    ):
        assert expected in text


def test_compile_fails_closed_when_pdf_basemap_bytes_do_not_match_sha256(
    tmp_path: Path,
) -> None:
    fixture = tmp_path / "synthetic"
    shutil.copytree(FIXTURE, fixture)
    basemap = fixture / "pdf-basemap.png"
    basemap.write_bytes(basemap.read_bytes() + b"tampered")
    output = tmp_path / "reviewable-krn"

    result = subprocess.run(
        ["krn", "compile", str(fixture / "area.json"), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1
    assert result.stderr == (
        "krn: error: PDF basemap image SHA-256 mismatch: expected "
        "915999a4662860a1123f3a306decc66548fe1d2a2ea6691420123e45d16fbaa1, "
        "observed caf9c0d6460fec13598883949a3347db469bc318f77fce60a300043e477ef0f2\n"
    )
    assert not output.exists()


def test_compile_fails_closed_when_boundary_bytes_do_not_match_sha256(tmp_path: Path) -> None:
    fixture = tmp_path / "synthetic"
    shutil.copytree(FIXTURE, fixture)
    boundary = fixture / "boundary.geojson"
    boundary.write_bytes(boundary.read_bytes() + b"tampered")
    output = tmp_path / "reviewable-krn"

    result = subprocess.run(
        ["krn", "compile", str(fixture / "area.json"), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1
    assert result.stderr.startswith("krn: error: Area boundary geometry SHA-256 mismatch:")
    assert not output.exists()


def test_compile_fails_closed_when_boundary_authorities_do_not_match_area(
    tmp_path: Path,
) -> None:
    fixture = tmp_path / "synthetic"
    shutil.copytree(FIXTURE, fixture)
    area_path = fixture / "area.json"
    area = json.loads(area_path.read_text())
    area["authorities"] = [{"code": "OTHER", "name": "Other Authority"}]
    _write_json(area_path, area)
    output = tmp_path / "reviewable-krn"

    result = subprocess.run(
        ["krn", "compile", str(area_path), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1
    assert result.stderr == (
        "krn: error: Area boundary authorities do not exactly match the Area Definition\n"
    )
    assert not output.exists()


def test_review_map_explains_results_sources_and_downloads(tmp_path: Path) -> None:
    output = tmp_path / "reviewable-krn"
    result = subprocess.run(
        ["krn", "compile", str(FIXTURE / "area.json"), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    page = (output / "review-map" / "index.html").read_text()
    for expected in (
        "6 included",
        "1 excluded",
        "1 evidence gap",
        "MRN and all A roads qualify",
        "B, C and Unclassified roads qualify",
        "fixed-route scheduled bus shape",
        "Synthetic road classification fixture",
        "Experimental fixture; not an adopted network.",
        'href="../network.geojson"',
        'href="../provenance.json"',
        'href="../review-report.pdf"',
        "section-b-bus",
        "Excluded from KRN",
        "Network tier",
    ):
        assert expected in page

    match = re.search(
        r'<script id="layer-definitions" type="application/json">(.*?)</script>', page
    )
    assert match is not None
    layers = {layer["key"]: layer for layer in json.loads(match.group(1))}
    assert {
        key: {
            "label": layers[key]["label"].rsplit(" (", 1)[0],
            "decision": layers[key]["decision"],
            "network_tier": layers[key]["network_tier"],
            "default_visible": layers[key]["default_visible"],
        }
        for key in (
            "mrn",
            "a-road",
            "b-road-served",
            "b-road-no-bus",
            "c-road-served",
            "c-road-no-bus",
            "unclassified-served",
            "motorway",
        )
    } == {
        "mrn": {
            "label": "Major Road Network (provisional A37 proxy)",
            "decision": "included",
            "network_tier": "mrn",
            "default_visible": True,
        },
        "a-road": {
            "label": "Other A roads",
            "decision": "included",
            "network_tier": "a-road",
            "default_visible": True,
        },
        "b-road-served": {
            "label": "B roads — current scheduled bus service",
            "decision": "included",
            "network_tier": "b-road",
            "default_visible": True,
        },
        "b-road-no-bus": {
            "label": "B roads — no confirmed current scheduled bus service",
            "decision": "excluded",
            "network_tier": None,
            "default_visible": True,
        },
        "c-road-served": {
            "label": "C roads — current scheduled bus service",
            "decision": "included",
            "network_tier": "c-road",
            "default_visible": True,
        },
        "c-road-no-bus": {
            "label": "C roads — no confirmed current scheduled bus service",
            "decision": "excluded",
            "network_tier": None,
            "default_visible": True,
        },
        "unclassified-served": {
            "label": "Bus-qualified Unclassified roads",
            "decision": "included",
            "network_tier": "unclassified",
            "default_visible": True,
        },
        "motorway": {
            "label": "Motorways — excluded from KRN",
            "decision": "excluded",
            "network_tier": "motorway",
            "default_visible": True,
        },
    }
    assert "feature.properties.network_tier === definition.network_tier" in page
    assert "if (definition.default_visible) layer.addTo(map)" in page
    assert 'id="layer-selector"' in page
    colours = [layer["colour"] for layer in layers.values()]
    assert all(_contrast_with_white(colour) >= 4.5 for colour in colours)
    assert layers["b-road-served"]["colour"] == layers["b-road-no-bus"]["colour"]
    assert layers["c-road-served"]["colour"] == layers["c-road-no-bus"]["colour"]
    assert layers["b-road-served"]["colour"] != layers["c-road-served"]["colour"]
    assert layers["b-road-served"]["dash_array"] is None
    assert layers["b-road-no-bus"]["dash_array"] == "7 5"
    assert layers["c-road-served"]["dash_array"] is None
    assert layers["c-road-no-bus"]["dash_array"] == "7 5"


def test_review_map_popup_exposes_scheduled_bus_route_evidence(tmp_path: Path) -> None:
    fixture = tmp_path / "synthetic"
    shutil.copytree(FIXTURE, fixture)
    snapshot_path = fixture / "snapshot.json"
    snapshot = json.loads(snapshot_path.read_text())
    bus_feature = next(
        feature
        for feature in snapshot["road_sections"]["features"]
        if feature["id"] == "section-b-bus"
    )
    bus_feature["properties"].update(
        {
            "scheduled_bus_routes": ["522"],
            "bus_evidence_matches": [
                {"route_short_name": "522", "route_id": "R-522", "shape_id": "SH-522"}
            ],
            "bus_match_status": "confirmed",
            "bus_match_diagnostic": "active route_type=3 GTFS shape matched on service date",
        }
    )
    snapshot_sha = _write_json(snapshot_path, snapshot)
    area_path = fixture / "area.json"
    area = json.loads(area_path.read_text())
    area["evidence_snapshot"]["sha256"] = snapshot_sha
    _write_json(area_path, area)
    output = tmp_path / "reviewable-krn"

    result = subprocess.run(
        ["krn", "compile", str(area_path), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    page = (output / "review-map" / "index.html").read_text()
    assert "Scheduled bus routes" in page
    assert "Bus evidence matches" in page
    assert "522" in page
    assert "R-522" in page
    assert "SH-522" in page


def test_review_map_sidebar_layer_selector_is_colour_coded(tmp_path: Path) -> None:
    output = tmp_path / "reviewable-krn"
    result = subprocess.run(
        ["krn", "compile", str(FIXTURE / "area.json"), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    page = (output / "review-map" / "index.html").read_text()
    assert 'id="layer-selector"' in page
    assert "L.control.layers" not in page
    assert ".leaflet-control-layers" not in page
    assert "layer-swatch" in page
    assert (
        "swatch.style.borderTop = `.25rem ${definition.dash_array ? 'dashed' : 'solid'} ${definition.colour}`"
        in page
    )
    assert "input.addEventListener('change'" in page
    assert "map.removeLayer(layer)" in page
    assert "dashArray: definition.dash_array" in page
    assert '"key":"b-road-served"' in page
    assert '"key":"c-road-served"' in page
    layers = {
        layer["key"]: layer
        for layer in json.loads(
            re.search(
                r'<script id="layer-definitions" type="application/json">(.*?)</script>',
                page,
            ).group(1)
        )
    }
    assert layers["b-road-served"]["colour"] == "#8C510A"
    assert layers["b-road-no-bus"]["colour"] == "#8C510A"
    assert layers["c-road-served"]["colour"] == "#8E2F63"
    assert layers["c-road-no-bus"]["colour"] == "#8E2F63"
    assert layers["b-road-served"]["dash_array"] is None
    assert layers["c-road-served"]["dash_array"] is None
    assert layers["b-road-no-bus"]["dash_array"] == "7 5"
    assert layers["c-road-no-bus"]["dash_array"] == "7 5"
    primary_keys = {
        "mrn",
        "a-road",
        "b-road-served",
        "b-road-no-bus",
        "c-road-served",
        "c-road-no-bus",
        "unclassified-served",
        "motorway",
    }
    assert all(layers[key]["default_visible"] for key in primary_keys)
    assert not layers["other-excluded"]["default_visible"]
    assert not layers["evidence-gap"]["default_visible"]


def test_review_map_classifies_motorways_and_labels_clipped_lengths(tmp_path: Path) -> None:
    fixture = tmp_path / "fixture"
    shutil.copytree(FIXTURE, fixture)
    snapshot_path = fixture / "snapshot.json"
    snapshot = json.loads(snapshot_path.read_text())
    snapshot["service_date"] = "2026-08-12"
    snapshot["bus_evidence"] = {"source_id": "synthetic-bus-source"}
    for feature in snapshot["road_sections"]["features"]:
        if feature["properties"].get("road_classification") in {"B Road", "Classified Unnumbered"}:
            feature["properties"]["current_scheduled_bus_service"] = (
                feature["properties"].get("bus_evidence") == "traversed"
            )
    snapshot["road_sections"]["features"].append(
        {
            "type": "Feature",
            "id": "section-motorway",
            "properties": {
                "name": "Synthetic Motorway",
                "road_classification": "Motorway",
                "strategic_road_network": True,
            },
            "geometry": {
                "type": "LineString",
                "coordinates": [[-2.55, 51.453], [-2.54, 51.453]],
            },
        }
    )
    snapshot["road_sections"]["features"].append(
        {
            "type": "Feature",
            "id": "section-c-no-bus",
            "properties": {
                "name": "Synthetic C Road",
                "road_classification": "C Road",
                "strategic_road_network": False,
                "current_scheduled_bus_service": False,
            },
            "geometry": {
                "type": "LineString",
                "coordinates": [[-2.60, 51.453], [-2.59, 51.453]],
            },
        }
    )
    snapshot_sha = _write_json(snapshot_path, snapshot)
    area_path = fixture / "area.json"
    area = json.loads(area_path.read_text())
    area["evidence_snapshot"]["sha256"] = snapshot_sha
    _write_json(area_path, area)

    output = tmp_path / "reviewable-krn"
    result = subprocess.run(
        ["krn", "compile", str(area_path), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    page = (output / "review-map" / "index.html").read_text()
    layers = {
        layer["key"]: layer
        for layer in json.loads(
            re.search(
                r'<script id="layer-definitions" type="application/json">(.*?)</script>',
                page,
            ).group(1)
        )
    }
    assert "srn" not in layers
    assert "SRN - Excluded from KRN" not in page
    assert {"mrn", "a-road", "motorway"}.issubset(layers)
    for key, expected_km in {
        "mrn": "0.7",
        "a-road": "1.4",
        "motorway": "0.7",
        "b-road-served": "0.7",
        "b-road-no-bus": "0.7",
        "c-road-served": "0.7",
        "c-road-no-bus": "0.7",
        "other-excluded": "0.7",
        "evidence-gap": "0.7",
    }.items():
        assert layers[key]["label"].endswith(f"({expected_km} km)"), (key, layers[key])

    network = json.loads((output / "network.geojson").read_text())
    properties = {feature["id"]: feature["properties"] for feature in network["features"]}
    assert properties["section-srn"]["decision"] == "included"
    assert properties["section-srn"]["network_tier"] == "a-road"
    assert properties["section-motorway"]["decision"] == "excluded"
    assert properties["section-motorway"]["network_tier"] == "motorway"

    def matches(feature: dict, definition: dict) -> bool:
        props = feature["properties"]
        if props["decision"] != definition["decision"]:
            return False
        if (
            definition["network_tier"] is not None
            and props.get("network_tier") != definition["network_tier"]
        ):
            return False
        bus_layer = definition.get("bus_layer")
        if bus_layer is None and props.get("bus_layer") is not None:
            return False
        if bus_layer is not None and props.get("bus_layer") != bus_layer:
            return False
        if definition["reason"] is not None and props["reason"] != definition["reason"]:
            return False
        return (
            definition["exclude_reason"] is None or props["reason"] != definition["exclude_reason"]
        )

    for definition in layers.values():
        if definition.get("data_source") == "bus-routes":
            continue
        expected_length = sum(
            _independent_haversine_length_km(feature["geometry"])
            for feature in network["features"]
            if matches(feature, definition)
        )
        assert definition["label"].endswith(f"({expected_length:.1f} km)"), definition


def test_compile_emits_bound_clipped_bus_route_overlay_separately(tmp_path: Path) -> None:
    fixture = tmp_path / "synthetic"
    shutil.copytree(FIXTURE, fixture)
    route_overlay = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": "SH-GAP",
                "properties": {
                    "shape_id": "SH-GAP",
                    "service_date": "2026-08-12",
                    "source_id": "bods-south-west-gtfs",
                    "routes": [{"route_id": "R-GAP", "route_short_name": "Gap 1"}],
                    "route_ids": ["R-GAP"],
                    "route_short_names": ["Gap 1"],
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[-2.70, 51.45], [-2.60, 51.45], [-2.50, 51.45]],
                },
            }
        ],
    }
    route_bytes = (json.dumps(route_overlay, separators=(",", ":"), sort_keys=True) + "\n").encode()
    route_path = fixture / "bus-routes.geojson"
    route_path.write_bytes(route_bytes)
    snapshot_path = fixture / "snapshot.json"
    snapshot = json.loads(snapshot_path.read_text())
    snapshot["service_date"] = "2026-08-12"
    snapshot["bus_evidence"] = {
        "route_overlay": {
            "path": "bus-routes.geojson",
            "sha256": hashlib.sha256(route_bytes).hexdigest(),
            "byte_size": len(route_bytes),
            "feature_count": 1,
        }
    }
    snapshot_sha = _write_json(snapshot_path, snapshot)
    area_path = fixture / "area.json"
    area = json.loads(area_path.read_text())
    area["evidence_snapshot"]["sha256"] = snapshot_sha
    _write_json(area_path, area)
    output = tmp_path / "reviewable-krn"

    result = subprocess.run(
        ["krn", "compile", str(area_path), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    emitted = json.loads((output / "bus-routes.geojson").read_text())
    assert emitted["type"] == "FeatureCollection"
    assert len(emitted["features"]) == 1
    clipped = emitted["features"][0]
    assert clipped["properties"]["route_ids"] == ["R-GAP"]
    assert clipped["properties"]["route_short_names"] == ["Gap 1"]
    governed = shape(
        json.loads((fixture / "boundary.geojson").read_text())["features"][0]["geometry"]
    )
    assert shape(clipped["geometry"]).covered_by(governed)
    provenance = json.loads((output / "provenance.json").read_text())
    assert (
        provenance["artifacts"]["bus-routes.geojson"]
        == hashlib.sha256((output / "bus-routes.geojson").read_bytes()).hexdigest()
    )
    page = (output / "review-map" / "index.html").read_text()
    assert "Scheduled bus routes — 2026-08-12" in page
    assert 'default_visible":false' in page
    assert "../bus-routes.geojson" in page
    assert "route_short_names" in page
    assert 'role="status"' in page
    assert "fetch(definition.path)" in page
    assert "Route names:" in page
    assert "Route IDs:" in page


def test_compile_fails_closed_when_bus_route_overlay_is_tampered(tmp_path: Path) -> None:
    fixture = tmp_path / "synthetic"
    shutil.copytree(FIXTURE, fixture)
    route_bytes = b'{"type":"FeatureCollection","features":[]}\n'
    (fixture / "bus-routes.geojson").write_bytes(route_bytes)
    snapshot_path = fixture / "snapshot.json"
    snapshot = json.loads(snapshot_path.read_text())
    snapshot["bus_evidence"] = {
        "route_overlay": {
            "path": "bus-routes.geojson",
            "sha256": hashlib.sha256(route_bytes).hexdigest(),
            "byte_size": len(route_bytes),
            "feature_count": 0,
        }
    }
    snapshot_sha = _write_json(snapshot_path, snapshot)
    area_path = fixture / "area.json"
    area = json.loads(area_path.read_text())
    area["evidence_snapshot"]["sha256"] = snapshot_sha
    _write_json(area_path, area)
    (fixture / "bus-routes.geojson").write_bytes(route_bytes + b"tampered")

    result = subprocess.run(
        ["krn", "compile", str(area_path), "--output", str(tmp_path / "output")],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1
    assert "Bus route overlay SHA-256 mismatch" in result.stderr


def test_review_map_places_single_layer_selector_in_sidebar(tmp_path: Path) -> None:
    output = tmp_path / "reviewable-krn"
    result = subprocess.run(
        ["krn", "compile", str(FIXTURE / "area.json"), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    page = (output / "review-map" / "index.html").read_text()
    aside = re.search(r"<aside>(.*?)</aside>", page, re.DOTALL)
    assert aside is not None
    assert (
        '<div id="layer-selector" class="layer-selector" role="group" aria-label="Map layers">'
    ) in aside.group(1)
    assert 'class="rule-summary"' in aside.group(1)
    assert "How the rule works" not in page
    assert 'class="legend"' not in page
    assert "L.control.layers" not in page
    assert "legacy-policy-note" not in page
    assert "selector.append(option)" in page
    assert "map.removeLayer(layer)" in page
    assert "input.checked = definition.default_visible" in page
    assert (
        "swatch.style.borderTop = `.25rem ${definition.dash_array ? 'dashed' : 'solid'} ${definition.colour}`"
        in page
    )


def test_compile_checked_in_weca_snapshot_preserves_b_c_a37_and_motorway_rules(
    tmp_path: Path,
) -> None:
    output = tmp_path / "weca"
    result = subprocess.run(
        ["krn", "compile", str(WECA_AREA), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    provenance = json.loads((output / "provenance.json").read_text())
    assert provenance["result_counts"] == {
        "total": 16887,
        "included": 13184,
        "excluded": 3703,
        "evidence_gap": 0,
    }
    features = json.loads((output / "network.geojson").read_text())["features"]
    boundary_features = json.loads((WECA_AREA.parent / "boundary.geojson").read_text())["features"]
    governed = shape(boundary_features[0]["geometry"])
    for boundary_feature in boundary_features[1:]:
        governed = governed.union(shape(boundary_feature["geometry"]))
    output_geometries = [shape(feature["geometry"]) for feature in features]
    assert all(geometry.covered_by(governed) for geometry in output_geometries)
    assert sum(geometry.difference(governed).length for geometry in output_geometries) == 0.0
    assert (
        sum(feature["properties"]["authority_code"] == "E06000024" for feature in features) == 3611
    )
    a37 = [feature for feature in features if feature["properties"]["road_number"] == "A37"]
    assert len(a37) == 135
    assert {
        (
            feature["properties"]["decision"],
            feature["properties"]["network_tier"],
            feature["properties"]["major_road_network_basis"],
        )
        for feature in a37
    } == {("included", "mrn", "provisional-road-number-proxy")}
    assert sum(feature["properties"]["network_tier"] == "b-road" for feature in features) == 1866
    assert sum(feature["properties"]["network_tier"] == "c-road" for feature in features) == 2497
    assert (
        sum(feature["properties"]["network_tier"] == "unclassified" for feature in features) == 4654
    )
    motorways = [
        feature for feature in features if feature["properties"]["network_tier"] == "motorway"
    ]
    assert len(motorways) == 218
    assert all(feature["properties"]["decision"] == "excluded" for feature in motorways)
    assert {
        feature["properties"]["road_number"]
        for feature in features
        if feature["properties"]["source_road_classification"] == "A Road"
        and feature["properties"]["network_tier"] == "a-road"
        and feature["properties"]["strategic_road_network"] is True
    } == {"A36", "A46"}

    pdf_reader = PdfReader(output / "review-report.pdf")
    assert len(pdf_reader.pages) == 1
    pdf_text = pdf_reader.pages[0].extract_text()
    for expected in ("135", "4,032", "1,866", "2,497", "4,654", "218"):
        assert expected in pdf_text


def test_compile_retains_publishable_source_attribution(tmp_path: Path) -> None:
    output = tmp_path / "reviewable-krn"
    result = subprocess.run(
        ["krn", "compile", str(FIXTURE / "area.json"), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    page = (output / "review-map" / "index.html").read_text()
    for expected in (
        "Contains OS data © Crown copyright and database right 2026",
        "© OpenStreetMap contributors, data available under the Open Database Licence.",
        'href="https://example.test/synthetic-roads.geojson"',
        "123 bytes",
    ):
        assert expected in page

    sources = json.loads((output / "provenance.json").read_text())["evidence"]["sources"]
    assert sources[0]["attribution"] == (
        "Contains OS data © Crown copyright and database right 2026"
    )
    assert sources[0]["url"] == "https://example.test/synthetic-roads.geojson"
    assert sources[0]["byte_size"] == 123
