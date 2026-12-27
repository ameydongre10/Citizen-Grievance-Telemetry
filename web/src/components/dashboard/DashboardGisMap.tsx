"use client";

import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Flame, Layers, MapPin } from "lucide-react";
import type { MapIncidentPin, WardGeoJsonCollection } from "@/lib/types";
import { formatCategoryLabel } from "./dashboardHelpers";

export interface MapBounds {
  min_lat: number;
  max_lat: number;
  min_lng: number;
  max_lng: number;
}

export interface DashboardGisMapProps {
  wardsGeoJson: WardGeoJsonCollection | null;
  pins: MapIncidentPin[];
  totalInBounds: number;
  truncated: boolean;
  selectedIncidentId: string | null;
  selectedWardId: string;
  loading: boolean;
  onBoundsChange: (bounds: MapBounds) => void;
  onSelectIncident: (incidentId: string) => void;
}

interface PinCluster {
  key: string;
  lat: number;
  lng: number;
  items: MapIncidentPin[];
}

function readThemeVar(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  const val = getComputedStyle(document.documentElement)
    .getPropertyValue(name)
    .trim();
  return val || fallback;
}

function clusterPinsByGrid(
  pins: MapIncidentPin[],
  zoom: number
): PinCluster[] {
  // At zoom >= 16 show individual pins unless coordinates match closely.
  if (zoom >= 16) {
    return pins.map((pin) => ({
      key: pin.id,
      lat: pin.lat,
      lng: pin.lng,
      items: [pin],
    }));
  }

  const gridSize = 0.04 / Math.pow(2, Math.max(0, zoom - 12));
  const buckets = new Map<string, MapIncidentPin[]>();
  for (const pin of pins) {
    const row = Math.floor(pin.lat / gridSize);
    const col = Math.floor(pin.lng / gridSize);
    const key = `${row}:${col}`;
    const bucket = buckets.get(key);
    if (bucket) {
      bucket.push(pin);
    } else {
      buckets.set(key, [pin]);
    }
  }

  const clusters: PinCluster[] = [];
  for (const [key, items] of buckets.entries()) {
    let sumLat = 0;
    let sumLng = 0;
    for (const item of items) {
      sumLat += item.lat;
      sumLng += item.lng;
    }
    clusters.push({
      key,
      lat: sumLat / items.length,
      lng: sumLng / items.length,
      items,
    });
  }
  return clusters;
}

function bandClasses(pin: MapIncidentPin): string {
  if (pin.is_hotspot || pin.sla_band === "RED") {
    return "bg-status-red border-white text-white";
  }
  if (pin.sla_band === "AMBER") {
    return "bg-status-amber border-white text-white";
  }
  return "bg-status-green border-white text-white";
}

export function DashboardGisMap({
  wardsGeoJson,
  pins,
  totalInBounds,
  truncated,
  selectedIncidentId,
  selectedWardId,
  loading,
  onBoundsChange,
  onSelectIncident,
}: DashboardGisMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const wardsLayerRef = useRef<L.GeoJSON | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);

  const onBoundsChangeRef = useRef(onBoundsChange);
  const onSelectIncidentRef = useRef(onSelectIncident);

  useEffect(() => {
    onBoundsChangeRef.current = onBoundsChange;
  }, [onBoundsChange]);

  useEffect(() => {
    onSelectIncidentRef.current = onSelectIncident;
  }, [onSelectIncident]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [26.45, 80.33],
      zoom: 13,
      zoomControl: true,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(map);

    const markersGroup = L.layerGroup().addTo(map);

    let debounceTimer: ReturnType<typeof setTimeout> | null = null;
    const emitBounds = () => {
      const b = map.getBounds();
      onBoundsChangeRef.current({
        min_lat: Number(b.getSouth().toFixed(5)),
        max_lat: Number(b.getNorth().toFixed(5)),
        min_lng: Number(b.getWest().toFixed(5)),
        max_lng: Number(b.getEast().toFixed(5)),
      });
    };

    const scheduleEmit = () => {
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(emitBounds, 180);
    };

    map.on("moveend", scheduleEmit);
    map.on("zoomend", scheduleEmit);

    mapRef.current = map;
    markersLayerRef.current = markersGroup;

    emitBounds();

    return () => {
      if (debounceTimer) clearTimeout(debounceTimer);
      map.remove();
      mapRef.current = null;
      wardsLayerRef.current = null;
      markersLayerRef.current = null;
    };
  }, []);

  // Render ward GeoJSON boundaries using computed CSS tokens (zero raw hex in TSX).
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    if (wardsLayerRef.current) {
      map.removeLayer(wardsLayerRef.current);
      wardsLayerRef.current = null;
    }

    if (!wardsGeoJson || wardsGeoJson.features.length === 0) return;

    const navy = readThemeVar("--color-navy", "rgb(11, 31, 51)");
    const primary = readThemeVar("--color-primary", "rgb(15, 118, 110)");

    const geoLayer = L.geoJSON(
      wardsGeoJson as unknown as GeoJSON.FeatureCollection,
      {
        style: (feature) => {
          const isSelected =
            selectedWardId &&
            feature?.properties?.id &&
            String(feature.properties.id) === selectedWardId;
          return {
            color: isSelected ? primary : navy,
            weight: isSelected ? 3 : 1.75,
            fillColor: isSelected ? primary : navy,
            fillOpacity: isSelected ? 0.14 : 0.05,
            dashArray: isSelected ? undefined : "4 3",
          };
        },
        onEachFeature: (feature, layer) => {
          const name = String(feature?.properties?.name ?? "Ward");
          const code = String(feature?.properties?.code ?? "");
          const isSample = Boolean(feature?.properties?.is_sample);
          layer.bindTooltip(
            `${name} (${code})${isSample ? " · SAMPLE" : ""}`,
            { sticky: true }
          );
        },
      }
    ).addTo(map);

    wardsLayerRef.current = geoLayer;

    // Fit map neatly to filtered ward when selected
    if (selectedWardId) {
      const b = geoLayer.getBounds();
      if (b.isValid()) {
        map.fitBounds(b, { padding: [24, 24], maxZoom: 15 });
      }
    }
  }, [wardsGeoJson, selectedWardId]);

  // Render clustered or individual incident markers + hotspots.
  useEffect(() => {
    const map = mapRef.current;
    const layer = markersLayerRef.current;
    if (!map || !layer) return;

    layer.clearLayers();
    const zoom = map.getZoom();
    const currentClusters = clusterPinsByGrid(pins, zoom);

    for (const cluster of currentClusters) {
      if (cluster.items.length > 1) {
        const hasHotspotOrRed = cluster.items.some(
          (i) => i.is_hotspot || i.sla_band === "RED"
        );
        const clusterBg = hasHotspotOrRed
          ? "bg-status-red border-white text-white"
          : "bg-navy border-white text-white";

        const icon = L.divIcon({
          className: "",
          iconSize: [38, 38],
          iconAnchor: [19, 19],
          html: `<div class="flex h-9 w-9 items-center justify-center rounded-full border-2 text-xs font-bold shadow-soft ${clusterBg}" title="${cluster.items.length} clustered incidents">${cluster.items.length}</div>`,
        });

        const m = L.marker([cluster.lat, cluster.lng], {
          icon,
          keyboard: true,
          title: `${cluster.items.length} incidents — click to zoom in`,
        });
        m.on("click", () => {
          map.setView([cluster.lat, cluster.lng], Math.min(17, zoom + 2), {
            animate: true,
          });
        });
        m.addTo(layer);
        continue;
      }

      const pin = cluster.items[0];
      const isSelected = pin.id === selectedIncidentId;
      const ringClass = isSelected ? "ring-4 ring-navy" : "";

      if (pin.is_hotspot) {
        const hotspotIcon = L.divIcon({
          className: "",
          iconSize: [44, 44],
          iconAnchor: [22, 22],
          html: `<div class="relative flex h-11 w-11 items-center justify-center">
            <span class="absolute inset-0 rounded-full bg-status-red/25"></span>
            <span class="relative flex h-8 w-8 items-center justify-center rounded-full border-2 border-white bg-status-red text-xs font-bold text-white shadow-soft ${ringClass}">${pin.distinct_citizens}</span>
          </div>`,
        });
        const hm = L.marker([pin.lat, pin.lng], {
          icon: hotspotIcon,
          keyboard: true,
          title: `HOTSPOT (${pin.distinct_citizens} citizens) · ${formatCategoryLabel(pin.category)} · SLA ${pin.sla_percent.toFixed(0)}%`,
        });
        hm.on("click", () => onSelectIncidentRef.current(pin.id));
        hm.addTo(layer);
      } else {
        const pinIcon = L.divIcon({
          className: "",
          iconSize: [28, 28],
          iconAnchor: [14, 14],
          html: `<div class="flex h-7 w-7 items-center justify-center rounded-full border-2 shadow-soft ${bandClasses(pin)} ${ringClass}">
            <span class="text-[11px] font-bold">${pin.distinct_citizens}</span>
          </div>`,
        });
        const pm = L.marker([pin.lat, pin.lng], {
          icon: pinIcon,
          keyboard: true,
          title: `${formatCategoryLabel(pin.category)} · ${pin.status} · SLA ${pin.sla_percent.toFixed(0)}% · ${pin.distinct_citizens} citizen(s)`,
        });
        pm.on("click", () => onSelectIncidentRef.current(pin.id));
        pm.addTo(layer);
      }
    }
  }, [pins, selectedIncidentId]);

  const hasSampleWards = Boolean(
    wardsGeoJson?.features.some((f) => f.properties.is_sample)
  );

  return (
    <div className="space-y-3">
      <div className="relative overflow-hidden rounded-control border border-border bg-background">
        <div
          ref={containerRef}
          role="region"
          aria-label="Kanpur GIS Incident Map"
          className="h-[440px] w-full md:h-[520px] xl:h-[560px]"
        />
        {loading && (
          <div className="pointer-events-none absolute right-3 top-3 z-[400] rounded-control border border-border bg-surface px-3 py-1.5 text-xs font-semibold text-text shadow-soft">
            Loading map bounds...
          </div>
        )}
      </div>

      {/* Legend & map bounds status */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-border bg-background px-3 py-2.5 text-xs text-muted">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5 font-medium text-text">
            <span className="h-3 w-3 rounded-full bg-status-green" aria-hidden="true" />
            On Track (&lt;75%)
          </span>
          <span className="inline-flex items-center gap-1.5 font-medium text-text">
            <span className="h-3 w-3 rounded-full bg-status-amber" aria-hidden="true" />
            At Risk (75–99%)
          </span>
          <span className="inline-flex items-center gap-1.5 font-medium text-text">
            <span className="h-3 w-3 rounded-full bg-status-red" aria-hidden="true" />
            Breached (&gt;=100%)
          </span>
          <span className="inline-flex items-center gap-1.5 font-medium text-text">
            <Flame className="h-3.5 w-3.5 text-status-red" aria-hidden="true" />
            Red Hotspot (&gt;=5 citizens)
          </span>
          <span className="inline-flex items-center gap-1.5 font-medium text-text">
            <Layers className="h-3.5 w-3.5 text-navy" aria-hidden="true" />
            Cluster (click to zoom)
          </span>
          {hasSampleWards && (
            <span className="inline-flex items-center gap-1 rounded-control border border-status-amber bg-surface px-2 py-0.5 font-semibold text-status-amber">
              <MapPin className="h-3 w-3" aria-hidden="true" />
              SAMPLE Ward Polygons
            </span>
          )}
        </div>

        <div className="font-medium tabular-nums text-text">
          {truncated ? (
            <span className="text-status-amber">
              Showing {pins.length} of {totalInBounds} in view (zoom in for all)
            </span>
          ) : (
            <span>
              {totalInBounds} incident{totalInBounds === 1 ? "" : "s"} in view
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
