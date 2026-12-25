"""
frost_weather.py - Historical weather observations from Frost (MET Norway).

Upgrade 5: join real weather (temperature, wind, snow) to every sighting
row, using the nearest official weather station for each row's date.

Requires a free Frost API key stored in the local file `.frost_key`
(two lines: client ID, then client secret). That file is gitignored -
it must NEVER be pushed to GitHub.
"""

import base64
import json
import os
import urllib.request

import config
import core

FROST_OBS = "https://frost.met.no/observations/v0.jsonld"
FROST_SRC = "https://frost.met.no/sources/v0.jsonld"
STATION_CACHE = "cache_frost_stations.json"


def _auth_header():
    """Build the Basic auth header from the local key file (never printed)."""
    lines = open(os.path.join(os.path.dirname(__file__), "..", ".frost_key")
                 ).read().split()
    token = base64.b64encode(f"{lines[0]}:{lines[1]}".encode()).decode()
    return {"Authorization": f"Basic {token}",
            "User-Agent": config.USER_AGENT}


def _get(url):
    req = urllib.request.Request(url, headers=_auth_header())
    return json.load(urllib.request.urlopen(req, timeout=30))


def _stations():
    """All Norwegian weather stations, cached once (the list is large)."""
    if os.path.exists(STATION_CACHE):
        return json.load(open(STATION_CACHE))
    data = _get(f"{FROST_SRC}?types=SensorSystem&country=NO")
    stations = []
    for s in data.get("data", []):
        coords = (s.get("geometry") or {}).get("coordinates") or [None, None]
        stations.append({"id": s["id"], "name": s.get("name", ""),
                         "lon": coords[0], "lat": coords[1]})
    json.dump(stations, open(STATION_CACHE, "w"))
    return stations


def _nearest_station(lat, lon, stations):
    best, best_d = None, 1e9
    for s in stations:
        if s["lat"] is None:
            continue
        d = core.haversine_km(lat, lon, s["lat"], s["lon"])
        if d < best_d:
            best, best_d = s, d
    return best


def _day_observations(station_id, date, elements):
    """Mean of each element for one station and one day (one API call)."""
    url = (f"{FROST_OBS}?sources={station_id}"
           f"&referencetime={date}/{date}&elements={elements}")
    out = {"air_temperature": None, "wind_speed": None, "surface_snow_thickness": None}
    try:
        data = _get(url)
    except Exception:
        return out
    sums = {}
    counts = {}
    for series in data.get("data", []):
        for obs in series.get("observations", []):
            el, val = obs.get("elementId"), obs.get("value")
            if el in out and isinstance(val, (int, float)):
                sums[el] = sums.get(el, 0) + val
                counts[el] = counts.get(el, 0) + 1
    # Frost may return several readings per day; store the daily mean.
    for el in out:
        if el in sums:
            out[el] = round(sums[el] / counts[el], 1)
    return out


def join_weather(df, max_calls=40):
    """
    Attach weather columns to rows that have coordinates and a date.
    Returns (df, info). One Frost API call per unique (station, date);
    capped by max_calls so a refresh never spams the API.
    """
    if df.empty or not os.path.exists(os.path.join(
            os.path.dirname(__file__), "..", ".frost_key")):
        return df, {"calls": 0, "note": "no key file or empty table"}
    stations = _stations()
    df = df.copy()
    for col in ("weather_temp_c", "weather_wind_ms", "weather_snow_cm"):
        df[col] = None
    # unique (station, date) tasks
    tasks = {}
    for idx, r in df.iterrows():
        if r["lat"] is None or r["lon"] is None or not r["timestamp"]:
            continue
        st = _nearest_station(float(r["lat"]), float(r["lon"]), stations)
        if not st:
            continue
        date = str(r["timestamp"])[:10]
        tasks.setdefault((st["id"], date), {"station": st, "rows": []})
        tasks[(st["id"], date)]["rows"].append(idx)
    calls, done = 0, 0          # one API call per unique (station, date)
    elements = "air_temperature,wind_speed,surface_snow_thickness"
    for (st_id, date), task in sorted(tasks.items()):
        if calls >= max_calls:
            break
        vals = _day_observations(st_id, date, elements)
        calls += 1
        for idx in task["rows"]:
            df.loc[idx, "weather_temp_c"] = vals["air_temperature"]
            df.loc[idx, "weather_wind_ms"] = vals["wind_speed"]
            df.loc[idx, "weather_snow_cm"] = vals["surface_snow_thickness"]
            done += 1
    return df, {"calls": calls, "rows_joined": done,
                "tasks": len(tasks),
                "nearest_example": tasks and sorted(
                    f"{t['station']['name']} ({core.haversine_km(
                        float(df.loc[t['rows'][0], 'lat']), float(df.loc[
                            t['rows'][0], 'lon']), t['station']['lat'],
                        t['station']['lon']):.0f} km)"
                    for t in list(tasks.values())[:3])}
