import json
import shutil
import subprocess
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic"


def test_compile_classifies_six_case_snapshot(tmp_path: Path) -> None:
    area = tmp_path / "area.json"
    snapshot = tmp_path / "snapshot.json"
    shutil.copyfile(FIXTURE / "area.json", area)
    shutil.copyfile(FIXTURE / "snapshot.json", snapshot)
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
        "section-b-bus": ("included", "scheduled-local-bus-service"),
        "section-b-no-bus": ("excluded", "no-scheduled-bus-service-evidence"),
        "section-c-bus": ("excluded", "road-class-out-of-scope"),
        "section-srn": ("excluded", "strategic-road-network"),
        "section-gap": ("evidence_gap", "road-classification-unknown"),
    }
    assert (output / "provenance.json").is_file()
    assert (output / "review-map" / "index.html").is_file()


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
    assert provenance["inputs"] == {
        "area_definition_sha256": "fb7326e08e9f5300b6a45eb4d24ec7ff3ffaa53b12e0caa0073d16e00248ae21",
        "evidence_snapshot_id": "synthetic-six-case-v1",
        "evidence_snapshot_sha256": "f621869b8eb034e7d79d331473b579b5cd7324cce0ae9e79c034bac115516081",
    }
    assert provenance["result_counts"] == {
        "total": 6,
        "included": 2,
        "excluded": 3,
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
        "2 included",
        "3 excluded",
        "1 evidence gap",
        "Scheduled Local Bus Service",
        "Synthetic road classification fixture",
        "Experimental fixture; not an adopted network.",
        'href="../network.geojson"',
        'href="../provenance.json"',
        "section-b-bus",
    ):
        assert expected in page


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
