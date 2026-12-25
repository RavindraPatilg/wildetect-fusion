"""
fallvilt.py - Hjorteviltregisteret roadkill records (official registry).

Open REST API, paginated. We sample the newest available pages (FALLVILT_MAX_
PAGES in config.py), keep records inside the study radius and time window,
and convert them to the common row schema.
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
    """Return standard rows for roadkill records near the study centre."""
    rows = []
    page = 1
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)
    # The API supports a date-from filter ("fraDato"); without it, pages
    # start in 1999. We ask only for records inside our time window.
    fra = (datetime.now(timezone.utc) - timedelta(days=days_back)).strftime("%Y-%m-%d")
    while page <= config.FALLVILT_MAX_PAGES:
        url = (f"{config.FALLVILT_API}"
               f"?pageSize={config.FALLVILT_PAGE_SIZE}&page={page}&fraDato={fra}")
        try:
            records = _get(url)
        except Exception:
            break                      # network hiccup: stop, keep what we have
        if not isinstance(records, list) or not records:
            break
        for rec in records:
            lat, lon = rec.get("Latitude"), rec.get("Longitude")
            if lat is None or lon is None:
                continue               # some records have no geometry
            dist = core.haversine_km(centre["lat"], centre["lon"], lat, lon)
            if dist is None or dist > radius_km:
                continue
            ts = rec.get("HendelsesDatoTid")
            if ts:
                try:
                    dt = datetime.fromisoformat(str(ts)[:19]).replace(
                        tzinfo=timezone.utc)
                    if dt < cutoff:
                        continue
                    ts = dt.strftime("%Y-%m-%d")
                except ValueError:
                    pass
            species = rec.get("Art") or ""
            if species and species not in species_selected:
                continue
            rows.append(core.make_row(
                lat=float(lat), lon=float(lon), timestamp=ts,
                species=species, source="Hjorteviltregisteret (fallvilt)",
                media_type="point",
                quality="official", precision="exact", licence="NLOD/open",
                text_excerpt=f"Cause: {rec.get('Arsak') or 'n/a'}",
                detail_url=rec.get("Uri") or ""))
        page += 1
    return rows
