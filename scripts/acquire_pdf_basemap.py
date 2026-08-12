"""Acquire one pinned Wikimedia Maps image for an offline PDF basemap.

This script is intentionally not part of compilation. It performs one bounded HTTP
request, writes the returned PNG, and records the exact geographic extent and source
governance needed to embed that immutable image later without network access.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import urllib.request
from io import BytesIO
from pathlib import Path

from PIL import Image

USER_AGENT = "agentic-krn-compiler/0.1 (+https://github.com/awjreynolds/agentic-krn-compiler)"


def _latitude_from_pixel(pixel_y: float, world_size: float) -> float:
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * pixel_y / world_size))))


def _bounds(
    *, latitude: float, longitude: float, zoom: int, width: int, height: int
) -> dict[str, float]:
    world_size = 256 * 2**zoom
    centre_x = (longitude + 180) / 360 * world_size
    sine = math.sin(math.radians(latitude))
    centre_y = (0.5 - math.log((1 + sine) / (1 - sine)) / (4 * math.pi)) * world_size
    left = centre_x - width / 2
    right = centre_x + width / 2
    top = centre_y - height / 2
    bottom = centre_y + height / 2
    return {
        "west": left / world_size * 360 - 180,
        "south": _latitude_from_pixel(bottom, world_size),
        "east": right / world_size * 360 - 180,
        "north": _latitude_from_pixel(top, world_size),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--latitude", type=float, required=True)
    parser.add_argument("--longitude", type=float, required=True)
    parser.add_argument("--zoom", type=int, required=True)
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--scale", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--captured-at", required=True)
    args = parser.parse_args()

    if args.output.exists() or args.metadata.exists():
        raise SystemExit("refusing to replace a pinned basemap asset or metadata file")

    source_url = (
        "https://maps.wikimedia.org/img/"
        f"osm-intl,{args.zoom},{args.latitude},{args.longitude},"
        f"{args.width}x{args.height}@{args.scale}x.png?lang=en"
    )
    request = urllib.request.Request(source_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        image_bytes = response.read()

    with Image.open(BytesIO(image_bytes)) as image:
        dimensions = list(image.size)
        if dimensions != [args.width * args.scale, args.height * args.scale]:
            raise ValueError(
                f"unexpected image dimensions: expected "
                f"{args.width * args.scale}x{args.height * args.scale}, "
                f"observed {dimensions[0]}x{dimensions[1]}"
            )
        if image.mode != "RGB":
            image = image.convert("RGB")
            converted = BytesIO()
            image.save(converted, format="PNG", optimize=False, compress_level=9)
            image_bytes = converted.getvalue()

    metadata = {
        "schema_version": 1,
        "id": "wikimedia-osm-intl-west-of-england-2026-08-12",
        "provider": "Wikimedia Maps",
        "style": "osm-intl",
        "projection": "EPSG:3857",
        "captured_at": args.captured_at,
        "source_url": source_url,
        "source_request_count": 1,
        "source_zoom": args.zoom,
        "geographic_bounds_wgs84": _bounds(
            latitude=args.latitude,
            longitude=args.longitude,
            zoom=args.zoom,
            width=args.width,
            height=args.height,
        ),
        "image": {
            "path": args.output.name,
            "width": dimensions[0],
            "height": dimensions[1],
            "byte_size": len(image_bytes),
            "sha256": hashlib.sha256(image_bytes).hexdigest(),
        },
        "attribution": (
            "Wikimedia maps, CC BY-SA 4.0; map data © OpenStreetMap contributors, ODbL."
        ),
        "licence": "CC BY-SA 4.0 static map image; OpenStreetMap data under ODbL 1.0",
        "licence_url": (
            "https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use_for_Wikimedia_Maps/en"
        ),
        "openstreetmap_copyright_url": "https://www.openstreetmap.org/copyright",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(image_bytes)
    args.metadata.write_text(
        json.dumps(metadata, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    main()
