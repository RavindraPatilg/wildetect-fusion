"""
weather.py - Live weather from MET Norway (locationforecast).

Weather is a context layer, not a point layer: it returns a small forecast
series for the study centre, shown as a chart and joined to new sightings
elsewhere. Cached for one hour (the API asks to be used politely).
"""

import urllib.request
import json
from datetime import datetime, timezone

import config


def fetch_forecast(lat, lon):
    """Return {'current': {...}, 'series': [...] } for the study centre."""
    url = config.MET_API.format(lat=lat, lon=lon)
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    data = json.load(urllib.request.urlopen(req, timeout=30))
    series = []
    current = {}
    for step in data["properties"]["timeseries"]:
        d = step["data"]["instant"]["details"]
        point = {"time": step["time"][:16].replace("T", " "),
                 "air_temperature": d.get("air_temperature"),
                 "wind_speed": d.get("wind_speed")}
        if "next_1_hours" in step["data"] and step["data"]["next_1_hours"]:
            point["precipitation"] = (step["data"]["next_1_hours"]["details"]
                                      .get("precipitation_amount"))
        series.append(point)
    if series:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
        current = next((p for p in series if p["time"].startswith(now)),
                       series[0])
    return {"current": current, "series": series}
