"""Ward lookup and GeoJSON boundary import service."""

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


def _ring_to_wkt(ring: list[list[float]]) -> str:
    if len(ring) < 4:
        raise ValueError("Polygon ring must have at least 4 coordinates")
    coords = list(ring)
    if coords[0] != coords[-1]:
        coords.append(coords[0])
    return "(" + ", ".join(f"{float(pt[0])} {float(pt[1])}" for pt in coords) + ")"


def _polygon_coords_to_wkt(rings: list[list[list[float]]]) -> str:
    if not rings:
        raise ValueError("Polygon must have at least one outer ring")
    return "(" + ", ".join(_ring_to_wkt(ring) for ring in rings) + ")"


def geojson_geometry_to_multipolygon_wkt(geometry: dict[str, Any]) -> str:
    """Convert a GeoJSON Polygon or MultiPolygon geometry dict to WKT MULTIPOLYGON."""
    geom_type = geometry.get("type")
    coords = geometry.get("coordinates")
    if geom_type == "Polygon":
        if not isinstance(coords, list):
            raise ValueError("Invalid Polygon coordinates")
        return f"MULTIPOLYGON({_polygon_coords_to_wkt(coords)})"
    if geom_type == "MultiPolygon":
        if not isinstance(coords, list) or not coords:
            raise ValueError("Invalid MultiPolygon coordinates")
        polys = ", ".join(_polygon_coords_to_wkt(poly) for poly in coords)
        return f"MULTIPOLYGON({polys})"
    raise ValueError(f"Unsupported ward geometry type: {geom_type!r}")


def assign_ward_id_for_point(
    session: Session, *, lat: float, lon: float
) -> uuid.UUID | None:
    """Return the deterministic ward UUID containing or covering (lat, lon), or None.

    - Points outside every ward return None (never guessed).
    - Points on a shared boundary use ST_Covers and order deterministically by (code, id).
    """
    row = session.execute(
        text(
            """
            SELECT id
            FROM wards
            WHERE ST_Covers(boundary, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))
            ORDER BY code ASC, id ASC
            LIMIT 1
            """
        ),
        {"lat": lat, "lon": lon},
    ).first()
    return row[0] if row is not None else None


def import_wards_from_geojson(
    session: Session,
    geojson_path: str | Path,
    *,
    replace_existing: bool = True,
    is_sample: bool = False,
    code_property: str = "code",
    name_property: str = "name",
) -> int:
    """Import ward polygons from a GeoJSON FeatureCollection into the wards table.

    When replace_existing=True, detaches ward_id references on users/incidents,
    replaces all ward rows, and inserts the imported boundaries inside the session.
    """
    raw = json.loads(Path(geojson_path).read_text(encoding="utf-8"))
    if raw.get("type") != "FeatureCollection":
        raise ValueError("GeoJSON root must be a FeatureCollection")
    features = raw.get("features")
    if not isinstance(features, list) or not features:
        raise ValueError("GeoJSON FeatureCollection contains no features")

    parsed_rows: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    for idx, feature in enumerate(features, start=1):
        props = feature.get("properties") or {}
        geom = feature.get("geometry")
        if not isinstance(geom, dict):
            raise ValueError(f"Feature {idx} is missing geometry")

        code = str(
            props.get(code_property)
            or props.get("ward_code")
            or props.get("id")
            or f"WARD-{idx:03d}"
        ).strip()
        name = str(
            props.get(name_property) or props.get("ward_name") or code
        ).strip()
        if code in seen_codes:
            raise ValueError(f"Duplicate ward code in GeoJSON: {code}")
        seen_codes.add(code)

        wkt = geojson_geometry_to_multipolygon_wkt(geom)
        parsed_rows.append({"code": code, "name": name, "wkt": wkt})

    now = datetime.now(UTC)
    if replace_existing:
        session.execute(text("UPDATE users SET ward_id = NULL WHERE ward_id IS NOT NULL"))
        session.execute(text("UPDATE incidents SET ward_id = NULL WHERE ward_id IS NOT NULL"))
        session.execute(text("DELETE FROM wards"))

    for item in parsed_rows:
        session.execute(
            text(
                """
                INSERT INTO wards (id, code, name, is_sample, boundary, created_at, updated_at)
                VALUES (
                    :id,
                    :code,
                    :name,
                    :is_sample,
                    ST_GeomFromText(:wkt, 4326),
                    :now,
                    :now
                )
                ON CONFLICT (code) DO UPDATE SET
                    name = EXCLUDED.name,
                    is_sample = EXCLUDED.is_sample,
                    boundary = EXCLUDED.boundary,
                    updated_at = EXCLUDED.updated_at
                """
            ),
            {
                "id": uuid.uuid4(),
                "code": item["code"],
                "name": item["name"],
                "is_sample": is_sample,
                "wkt": item["wkt"],
                "now": now,
            },
        )

    return len(parsed_rows)


def main() -> None:
    """CLI entrypoint: python -m app.services.wards <geojson_path>."""
    import sys

    from app.db import get_engine

    if len(sys.argv) < 2:
        raise SystemExit("Usage: python -m app.services.wards <path-to-wards.geojson>")

    engine = get_engine()
    if engine is None:
        raise SystemExit("DATABASE_URL is not configured")

    with Session(engine) as session:
        with session.begin():
            count = import_wards_from_geojson(session, sys.argv[1], replace_existing=True)
    print(f"Imported {count} wards from {sys.argv[1]}")


if __name__ == "__main__":
    main()
