import json
import shutil
import subprocess
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic"


def test_compile_emits_dated_bus_layers_and_classification_neutral_qualification(
    tmp_path: Path,
) -> None:
    fixture = tmp_path / "fixture"
    shutil.copytree(FIXTURE, fixture)
    snapshot_path = fixture / "snapshot.json"
    snapshot = json.loads(snapshot_path.read_text())
    snapshot["service_date"] = "2026-08-12"
    snapshot["bus_evidence"] = {
        "source_id": "bods-south-west-20260812",
        "feed_version": "20260812_024824",
        "matching": {"tolerance_metres": 35, "minimum_coverage": 0.6},
    }
    for feature in snapshot["road_sections"]["features"]:
        props = feature["properties"]
        if props.get("road_classification") == "B Road":
            props["current_scheduled_bus_service"] = props.get("bus_evidence") == "traversed"
        if props.get("road_classification") == "Classified Unnumbered":
            props["current_scheduled_bus_service"] = True
        if props.get("road_classification") == "Unclassified":
            props["current_scheduled_bus_service"] = True
    snapshot_path.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
    area = json.loads((fixture / "area.json").read_text())
    area["evidence_snapshot"]["sha256"] = (
        __import__("hashlib").sha256(snapshot_path.read_bytes()).hexdigest()
    )
    (fixture / "area.json").write_text(json.dumps(area, indent=2, sort_keys=True) + "\n")

    output = tmp_path / "output"
    result = subprocess.run(
        ["krn", "compile", str(fixture / "area.json"), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    network = json.loads((output / "network.geojson").read_text())
    by_id = {feature["id"]: feature["properties"] for feature in network["features"]}
    assert by_id["section-b-bus"]["decision"] == "included"
    assert by_id["section-b-no-bus"]["decision"] == "excluded"
    assert by_id["section-unclassified"]["decision"] == "included"
    assert by_id["section-b-bus"]["service_date"] == "2026-08-12"
    page = (output / "review-map" / "index.html").read_text()
    assert "B roads — current scheduled bus service" in page
    assert "B roads — no confirmed current scheduled bus service" in page
    assert "C roads — current scheduled bus service" in page
    assert "C roads — no confirmed current scheduled bus service" in page
    assert "Bus-qualified Unclassified" in page
    assert '"key":"b-road"' not in page
    assert '"key":"c-road"' not in page
    assert "Bus-route evidence is not required" not in page
    provenance = json.loads((output / "provenance.json").read_text())
    assert provenance["evidence"]["service_date"] == "2026-08-12"
    assert provenance["evidence"]["bus_evidence"]["feed_version"] == "20260812_024824"
