import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from pypdf import PdfReader

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic"
WECA_AREA = Path(__file__).parents[1] / "examples" / "weca" / "evidence" / "area.json"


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
        "section-srn": ("excluded", "strategic-road-network"),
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
        "section-srn": None,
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
        "area_definition_sha256": "5ab2f1dfbfac47afccbfe1c21756937123de2e473b2d7aab72620c0f07a708ee",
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
        "included": 5,
        "excluded": 2,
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
        "SRN - Excluded from KRN",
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
        "5 included",
        "2 excluded",
        "1 evidence gap",
        "Non-SRN A, B and C roads are included",
        "Classified Unnumbered",
        "Unclassified roads are excluded",
        "Bus-route evidence is not required",
        "governed SRN evidence",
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
            "label": layers[key]["label"],
            "decision": layers[key]["decision"],
            "network_tier": layers[key]["network_tier"],
            "default_visible": layers[key]["default_visible"],
        }
        for key in ("mrn", "a-road", "b-road", "c-road", "srn")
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
        "b-road": {
            "label": "B roads",
            "decision": "included",
            "network_tier": "b-road",
            "default_visible": True,
        },
        "c-road": {
            "label": "C roads (Classified Unnumbered proxy)",
            "decision": "included",
            "network_tier": "c-road",
            "default_visible": True,
        },
        "srn": {
            "label": "SRN — Excluded from KRN",
            "decision": "excluded",
            "network_tier": None,
            "default_visible": True,
        },
    }
    assert "feature.properties.network_tier === definition.network_tier" in page
    assert "if (definition.default_visible) layer.addTo(map)" in page
    assert "L.control.layers(null, overlays" in page
    colours = [layer["colour"] for layer in layers.values()]
    assert len(colours) == len(set(colours))
    assert all(_contrast_with_white(colour) >= 4.5 for colour in colours)


def test_compile_checked_in_weca_snapshot_preserves_b_c_a37_and_srn_rules(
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
        "total": 9301,
        "included": 8895,
        "excluded": 406,
        "evidence_gap": 0,
    }
    features = json.loads((output / "network.geojson").read_text())["features"]
    a37 = [feature for feature in features if feature["properties"]["road_number"] == "A37"]
    assert len(a37) == 133
    assert {
        (
            feature["properties"]["decision"],
            feature["properties"]["network_tier"],
            feature["properties"]["major_road_network_basis"],
        )
        for feature in a37
    } == {("included", "mrn", "provisional-road-number-proxy")}
    assert sum(feature["properties"]["network_tier"] == "b-road" for feature in features) == 1813
    assert sum(feature["properties"]["network_tier"] == "c-road" for feature in features) == 3849
    srn = [
        feature
        for feature in features
        if feature["properties"]["reason"] == "strategic-road-network"
    ]
    assert len(srn) == 406
    assert all(feature["properties"]["decision"] == "excluded" for feature in srn)
    assert {
        feature["properties"]["road_number"]
        for feature in srn
        if feature["properties"]["source_road_classification"] == "A Road"
    } == {"A36", "A46"}

    pdf_reader = PdfReader(output / "review-report.pdf")
    assert len(pdf_reader.pages) == 1
    pdf_text = pdf_reader.pages[0].extract_text()
    for expected in ("133", "3,100", "1,813", "3,849", "406"):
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
