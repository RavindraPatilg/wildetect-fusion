"""
species_obs.py - Species observations via GBIF (Artsobservasjoner and others).

One API call per selected species, limited to a bounding box around the
study centre and the selected time window. Rows carry exact coordinates.
"""

import math
import urllib.request
import json
from datetime import datetime, timedelta, timezone

import config
import core


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    return json.load(urllib.request.urlopen(req, timeout=30))


def fetch(centre, radius_km, days_back, species_selected):
    """Return standard rows for species observations near the study centre."""
    rows = []
    d1 = (datetime.now(timezone.utc) - timedelta(days=days_back)).date()
    d2 = datetime.now(timezone.utc).date()
    # Bounding box around the centre (a circle would need server-side
    # distance filtering; the box is a good, simple approximation and we
    # filter precisely afterwards).
    dlat = radius_km / 111.0
    dlon = radius_km / (111.0 * max(math.cos(math.radians(centre["lat"])), 0.1))
    bbox = (f"decimalLatitude={centre['lat']-dlat:.4f},{centre['lat']+dlat:.4f}"
            f"&decimalLongitude={centre['lon']-dlon:.4f},{centre['lon']+dlon:.4f}")
    for name in species_selected:
        info = config.SPECIES.get(name)
        if not info:
            continue
        url = (f"{config.GBIF_API}?taxonKey={info['gbif_key']}&country=NO"
               f"&{bbox}&eventDate={d1},{d2}&limit={config.GBIF_LIMIT}")
        try:
            result = _get(url)
        except Exception:
            continue
        for occ in result.get("results", []):
            lat, lon = occ.get("decimalLatitude"), occ.get("decimalLongitude")
            if lat is None or lon is None:
                continue
            dist = core.haversine_km(centre["lat"], centre["lon"], lat, lon)
            if dist is not None and dist > radius_km:
                continue
            rows.append(core.make_row(
                lat=lat, lon=lon,
                timestamp=(occ.get("eventDate") or "")[:10] or None,
                species=name, source=f"Species obs (GBIF: {info['scientific']})",
                media_type="point", quality="community-verified",
                precision="exact", licence="CC-BY 4.0 (via GBIF)",
                detail_url=(occ.get("references")
                            or f"https://www.gbif.org/occurrence/{occ.get('key')}")))
    return rows
