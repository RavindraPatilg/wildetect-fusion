"""
core.py - Shared helpers: the common data table, filtering, export.

Every fetcher returns a list of "rows" (plain dicts) with exactly the same
fields (see make_row). Everything downstream (map, filters, export) only
ever works with this one table shape.
"""

from datetime import datetime, timedelta, timezone
import json
import math

import pandas as pd

# Matched headline word -> species label, shared by the news fetchers
# (news.py matches with a regex; gdelt.py and gnrss.py use this map).
SPECIES_WORDS = (("elg", "Elg"), ("moose", "Elg"),
                 ("hjort", "Hjort"), ("deer", "Hjort"), ("rådyr", "Rådyr"))

# The common schema. All fields are always present (empty string / None when
# not applicable), so downstream code never needs per-source special cases.
FIELDS = ["lat", "lon", "timestamp", "species", "source", "media_type",
          "media_url", "text_excerpt", "quality", "precision", "licence",
          "detail_url", "fetched_at", "linked_event"]


def make_row(lat=None, lon=None, timestamp=None, species="", source="",
             media_type="point", media_url="", text_excerpt="",
             quality="unverified", precision="exact", licence="",
             detail_url="", linked_event=""):
    """Build one standard row. Called by every fetcher."""
    return {
        "lat": lat, "lon": lon, "timestamp": timestamp,
        "species": species, "source": source, "media_type": media_type,
        "media_url": media_url, "text_excerpt": text_excerpt,
        "quality": quality, "precision": precision, "licence": licence,
        "detail_url": detail_url,
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "linked_event": linked_event,
    }


def to_dataframe(rows):
    """Rows -> DataFrame in the common schema."""
    return pd.DataFrame(rows, columns=FIELDS)


def haversine_km(lat1, lon1, lat2, lon2):
    """Distance between two points in km (simple and exact enough here)."""
    if lat1 is None or lon1 is None:
        return None
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def apply_filters(df, centre, radius_km, days_back, species_selected):
    """
    Apply the sidebar filters to the combined table:
      - keep only rows inside the radius (rows without coordinates are kept,
        they appear in the text-report table, not on the map);
      - keep only selected species (rows without species pass);
      - keep rows within the last N days (rows without a date pass).
    """
    if df.empty:
        return df
    keep = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)
    for _, r in df.iterrows():
        if r["species"] and r["species"] not in species_selected:
            continue
        # Radius applies to POINT rows only (registry, GBIF, photos).
        # Text rows (news/social) are leads: a geolocated story outside
        # the stretch still belongs in the national text table - it is
        # simply never plotted (the map decides that separately).
        if r["media_type"] != "text":
            dist = haversine_km(centre["lat"], centre["lon"],
                                r["lat"], r["lon"])
            if r["lat"] is not None and dist is not None and dist > radius_km:
                continue
        ts = r["timestamp"]
        if ts:
            try:
                if datetime.fromisoformat(str(ts)[:19]).replace(
                        tzinfo=timezone.utc) < cutoff:
                    continue
            except ValueError:
                pass
        keep.append(r)
    return pd.DataFrame(keep, columns=FIELDS) if keep else df.iloc[0:0]


def to_geojson(df):
    """DataFrame -> GeoJSON FeatureCollection (rows with coordinates only)."""
    features = []
    for _, r in df.iterrows():
        if r["lat"] is None or r["lon"] is None:
            continue
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point",
                         "coordinates": [float(r["lon"]), float(r["lat"])]},
            "properties": {k: r[k] for k in FIELDS if k not in ("lat", "lon")},
        })
    return json.dumps({"type": "FeatureCollection", "features": features},
                      ensure_ascii=False)


def heat_points(df):
    """Points for the heat overlay: exact-GPS rows only, as (lat, lon)."""
    exact = df[(df["precision"] == "exact")
               & df["lat"].notna() & df["lon"].notna()]
    return list(zip(exact["lat"].astype(float), exact["lon"].astype(float)))


def link_duplicates(df, max_km=2.0, max_hours=24):
    """
    Upgrade 3: flag records that are possibly the SAME event reported by
    more than one source. Rule: same species, within max_km and max_hours.
    Nothing is deleted - the flag keeps every record visible and lets the
    modellers decide. Rows without coordinates or a date are never flagged.
    """
    if df.empty:
        return df
    df = df.copy()
    df["linked_event"] = df.get("linked_event", "")
    # Only rows with a location AND a date can be compared for duplicates.
    pts = df[df["lat"].notna() & df["lon"].notna() & df["timestamp"].notna()]
    idx = list(pts.index)
    for i in range(len(idx)):
        for j in range(i + 1, len(idx)):
            a, b = df.loc[idx[i]], df.loc[idx[j]]
            # Rule 1: only the same species can be the same event.
            if a["species"] != b["species"] or not a["species"]:
                continue
            if haversine_km(float(a['lat']), float(a['lon']),
                            float(b['lat']), float(b['lon'])) > max_km:
                continue
            try:
                ta = datetime.fromisoformat(str(a["timestamp"])[:19])
                tb = datetime.fromisoformat(str(b["timestamp"])[:19])
            except ValueError:
                continue
            # Rule 2: the reports must be within the same short time window.
            if abs((ta - tb).total_seconds()) > max_hours * 3600:
                continue
            note = "possible duplicate (same species, <=2 km, <=24 h)"
            df.loc[idx[i], "linked_event"] = note
            df.loc[idx[j], "linked_event"] = note
    return df


def flag_duplicate_coverage(df):
    """
    Extend the duplicate flag to TEXT rows (news), which usually have no
    coordinates: several outlets reporting the same species on the same
    day are probably covering ONE incident, not several animals. Same
    philosophy as link_duplicates - flagged, never removed, so the
    modellers see every source and decide. Rows already flagged by the
    spatial rule keep their stronger note.
    """
    if df.empty:
        return df
    df = df.copy()
    news_sources = ("Google News", "GDELT news", "News (NRK)")
    is_news = df["source"].str.startswith(news_sources)
    for (species, day), group in df[is_news].groupby(
            ["species", "timestamp"]):
        if not species or not day or len(group) < 2:
            continue
        for idx in group.index:
            if not df.loc[idx, "linked_event"]:
                df.loc[idx, "linked_event"] = (
                    "possible duplicate coverage (same species, same day)")
    return df
