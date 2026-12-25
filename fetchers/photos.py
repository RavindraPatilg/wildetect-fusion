"""
photos.py - Photo-backed wildlife observations from iNaturalist.

Citizen observers upload photos with a marked location. Each observation
comes with coordinates, date, a CC licence and a community quality grade
("research" = confirmed, "casual" = unconfirmed). Photos are stored locally
under their licence (see core note in app.py).
"""

import urllib.request
import json
from datetime import datetime, timedelta, timezone

import config
import core


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    return json.load(urllib.request.urlopen(req, timeout=30))


def fetch(centre, radius_km, days_back, species_selected):
    """Return standard rows for photo-backed observations near the centre."""
    rows = []
    d1 = (datetime.now(timezone.utc) - timedelta(days=days_back)).date()
    for name in species_selected:
        info = config.SPECIES.get(name)
        if not info:
            continue
        url = (f"{config.INATURALIST_API}?taxon_name={info['scientific'].replace(' ', '%20')}"
               f"&lat={centre['lat']}&lng={centre['lon']}&radius={min(radius_km, 200)}"
               f"&photos=true&d1={d1}&per_page={config.INATURALIST_LIMIT}"
               f"&order_by=observed_on&order=desc")
        try:
            result = _get(url)
        except Exception:
            continue
        for obs in result.get("results", []):
            coords = obs.get("geojson", {}).get("coordinates") or [None, None]
            lon, lat = coords[0], coords[1]
            if lat is None or lon is None:
                continue
            photos = obs.get("photos") or []
            img = photos[0].get("url", "") if photos else ""
            quality_grade = obs.get("quality_grade", "casual")
            rows.append(core.make_row(
                lat=lat, lon=lon,
                timestamp=(obs.get("observed_on") or "")[:10] or None,
                species=name, source="iNaturalist (photo observation)",
                media_type="photo", media_url=img,
                quality=("community-verified" if quality_grade == "research"
                         else "casual"),
                precision="exact", licence=obs.get("license_code") or "unknown",
                detail_url=f"https://www.inaturalist.org/observations/{obs.get('id')}"))
    return rows
