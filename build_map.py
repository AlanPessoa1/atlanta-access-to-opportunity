"""Build the web map from tract results and the Census tract shapefile."""

import base64
import gzip
import io
import json
import zipfile
from pathlib import Path

import pandas as pd
import shapefile

TEMPLATE = Path(__file__).with_name("map_template.html")
CHUNK_LENGTH = 160_000


def build_map(results, tract_archive, output):
    values = results.set_index("tract_id")
    tracts = []
    with zipfile.ZipFile(tract_archive) as archive:
        def source(extension):
            return io.BytesIO(archive.read(f"tl_2024_13_tract.{extension}"))

        reader = shapefile.Reader(shp=source("shp"), shx=source("shx"), dbf=source("dbf"))
        boxes = []
        for record in reader.iterShapeRecords():
            tract_id = record.record.GEOID
            if tract_id not in values.index:
                continue
            row = values.loc[tract_id]
            shape = record.shape
            offsets = [*shape.parts, len(shape.points)]
            rings = [
                [[round(lon, 5), round(lat, 5)] for lon, lat in shape.points[start:end]]
                for start, end in zip(offsets, offsets[1:])
            ]
            boxes.append(shape.bbox)
            tracts.append({
                "id": tract_id, "county": row["county"],
                "rent": None if pd.isna(row["rent_burden_pct"]) else float(row["rent_burden_pct"]),
                "am": int(row["direct_jobs_08"]), "pm": int(row["direct_jobs_20"]),
                "gainAM": int(row["jobs_gained_08"]), "gainPM": int(row["jobs_gained_20"]),
                "rings": rings,
            })
    if len(tracts) != len(values):
        raise ValueError("Map geometries did not match every result tract.")
    tracts.sort(key=lambda tract: (tract["county"], tract["id"]))
    west, south, east, north = zip(*boxes)
    payload = {"bounds": [min(west), min(south), max(east), max(north)], "tracts": tracts}
    encoded = base64.b64encode(
        gzip.compress(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    ).decode()

    output.parent.mkdir(parents=True, exist_ok=True)
    script_tags = ['<script>window.atlantaMapParts = [];</script>']
    for index, start in enumerate(range(0, len(encoded), CHUNK_LENGTH)):
        name = f"map-data-{index}.js"
        chunk = encoded[start:start + CHUNK_LENGTH]
        output.with_name(name).write_text(f'window.atlantaMapParts.push("{chunk}");\n', encoding="utf-8")
        script_tags.append(f'<script src="{name}"></script>')
    output.write_text(TEMPLATE.read_text(encoding="utf-8").replace(
        "__MAP_DATA_SCRIPTS__", "\n".join(script_tags)
    ), encoding="utf-8")
