"""Tests for GeoJSON polygon conversion and ward boundary helpers."""

import pytest

from app.services.wards import geojson_geometry_to_multipolygon_wkt


def test_geojson_polygon_converted_to_multipolygon_wkt() -> None:
    """Polygon GeoJSON geometry converts cleanly to WKT MULTIPOLYGON."""
    wkt = geojson_geometry_to_multipolygon_wkt(
        {
            "type": "Polygon",
            "coordinates": [
                [
                    [80.31, 26.45],
                    [80.33, 26.45],
                    [80.33, 26.47],
                    [80.31, 26.47],
                    [80.31, 26.45],
                ]
            ],
        }
    )
    assert wkt.startswith("MULTIPOLYGON(((")
    assert "80.31 26.45" in wkt


def test_geojson_rejects_non_polygon_geometry() -> None:
    """Non-polygon geometries are rejected explicitly."""
    with pytest.raises(ValueError, match="Unsupported ward geometry type"):
        geojson_geometry_to_multipolygon_wkt({"type": "Point", "coordinates": [80.33, 26.45]})
