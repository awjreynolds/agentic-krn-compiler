import json
import re
import subprocess
from pathlib import Path

WECA_AREA = Path(__file__).parents[1] / "examples" / "weca" / "evidence" / "area.json"


def test_published_layer_semantics_partition_production_features(tmp_path: Path) -> None:
    output = tmp_path / "compiled"
    result = subprocess.run(
        ["krn", "compile", str(WECA_AREA), "--output", str(output)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    page = (output / "review-map" / "index.html").read_text()
    layer_match = re.search(
        r'<script id="layer-definitions" type="application/json">(.*?)</script>', page
    )
    assert layer_match is not None
    layers = json.loads(layer_match.group(1))
    network = json.loads((output / "network.geojson").read_text())

    # Replay the public HTML layer predicate, including JavaScript's null comparisons,
    # rather than testing a private compiler helper.
    def matches(feature: dict, definition: dict) -> bool:
        properties = feature["properties"]
        return (
            properties["decision"] == definition["decision"]
            and (
                definition["network_tier"] is None
                or properties.get("network_tier") == definition["network_tier"]
            )
            and (
                "bus_layer" not in definition
                or (definition["bus_layer"] is None and properties.get("bus_layer") is None)
                or properties.get("bus_layer") == definition["bus_layer"]
            )
            and (definition["reason"] is None or properties["reason"] == definition["reason"])
            and (
                definition["exclude_reason"] is None
                or properties["reason"] != definition["exclude_reason"]
            )
        )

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
    primary = [definition for definition in layers if definition["key"] in primary_keys]
    assert {definition["key"] for definition in primary} == primary_keys
    for feature in network["features"]:
        assert sum(matches(feature, definition) for definition in primary) == 1, feature["id"]

    other_excluded = next(
        definition for definition in layers if definition["key"] == "other-excluded"
    )
    assert not any(
        feature["properties"].get("bus_layer") is not None and matches(feature, other_excluded)
        for feature in network["features"]
    )
